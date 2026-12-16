"""Travel Buddy MVP - State Machine

The core orchestration engine: maintains the active itinerary, processes
interruptions, and intelligently replaces activities.

Flow (non-cached):
  classify_intent -> check_cache -> venue_search -> apply_structural (with
  circuit breaker) -> generate_response

Lever 3 (Circuit Breaker): for structural edits, each candidate venue is
applied then re-scheduled+validated; if it makes a locked reservation
unreachable, the next candidate is tried, up to max_loop_depth attempts, after
which we fall back deterministically and leave the itinerary unchanged.
"""

from datetime import datetime, timezone
from typing import Dict, List, Optional

from config.settings import settings
from models.schemas import (
    TripState,
    TripNode,
    NodeStatus,
    RoutingTier,
    EventType,
    VenueSearchResult,
)
from services.db_provider import db_service
from services.cache_service import cache_service
from pydantic import ValidationError
from services.ask_service import _CATALOG_VERSION
from services.ask_service import (
    AskService,
    AskIntent,
    AskPath,
    AskResponse,
    TrustTier,
    WhatNowRequest,
    fetch_booking_return_reachability,
    fetch_what_now_reachability,
    handle_ask_to_add,
    handle_what_now,
    load_dish_glossary,
)
import math
from datetime import timedelta as _td

from services.booking_constraints import (
    _ensure_aware,
    _local_date_of,
    find_constraining_flight,
    find_covering_hotel,
    hotel_morning_origin,
    is_first_unlocked_activity,
    is_last_unlocked_activity,
    violates_flight_cutoff,
    violates_hotel_return,
)
from services.catalog_itinerary import duration_for as _duration_for
from services.destination_tz import destination_tz as _dest_tz
from services.destination_tz import to_destination_local as _to_local
from services.destination_tz import parse_destination_wall_time as _parse_wall_time
from services.maps_service import maps_service
from services.opening_hours import HoursResult as _HoursResult
from services.transit import walking_minutes as _walking_minutes
from services.opening_hours import hours_for_slot as _hours_for_slot
from services.booking_reflow import (
    INTENT_MOVE_NEXT_DAY,
    apply_booking_reflow,
    build_booking_reflow,
    compute_move_plan,
)
from services.scheduler import reschedule_and_validate
from agents.router_agent import router_agent
from services.llm_service import llm_service


def _current_or_next_pending(nodes, now_utc):
    """Return the first pending node whose window has not fully elapsed.

    Skips completed, skipped, and fully-elapsed nodes so that a later-city
    corridor question uses the correct geo_region.
    """
    from datetime import timedelta

    for node in nodes:
        if node.status in (NodeStatus.COMPLETED, NodeStatus.SKIPPED):
            continue
        end = node.scheduled_start + timedelta(minutes=node.duration_minutes)
        if now_utc < end:
            return node
    return None


def _next_eligible_pending(nodes, current_node, now_utc):
    """Return the next pending node after *current_node*, skipping
    completed/skipped/elapsed.  Not simply index + 1."""
    from datetime import timedelta

    found_current = False
    for node in nodes:
        if node is current_node:
            found_current = True
            continue
        if not found_current:
            continue
        if node.status in (NodeStatus.COMPLETED, NodeStatus.SKIPPED):
            continue
        end = node.scheduled_start + timedelta(minutes=node.duration_minutes)
        if now_utc < end:
            return node
    return None


STRUCTURAL_EDIT_EVENTS = {
    EventType.CANCEL_ACTIVITY.value,
    EventType.SWAP_ACTIVITY.value,
    EventType.ADD_ACTIVITY.value,
    EventType.REROUTE.value,
    EventType.ADD_BOOKING.value,
    EventType.EDIT_BOOKING.value,
    EventType.DELETE_BOOKING.value,
    EventType.MOVE_ACTIVITY.value,
    EventType.CONFIRM_BOOKING_REFLOW.value,
}
VENUE_REQUIRED_EVENTS = {
    EventType.SWAP_ACTIVITY.value,
    EventType.ADD_ACTIVITY.value,
    EventType.REROUTE.value,
}


def _finite(v) -> bool:
    """True when v is a finite float/int (not None, NaN, or inf)."""
    return v is not None and math.isfinite(v)


def _same_local_day(a_start, b_start, geo_region) -> bool:
    """True when two UTC datetimes fall on the same destination-local calendar day."""
    tz = _dest_tz(geo_region)
    if tz is None:
        return a_start.date() == b_start.date()
    return a_start.astimezone(tz).date() == b_start.astimezone(tz).date()


def _is_swap_reachable(
    target_node: TripNode,
    cand_lat: Optional[float],
    cand_lng: Optional[float],
    cand_dwell: int,
    nodes: List[TripNode],
    target_idx: int,
) -> bool:
    """Unified swap reachability predicate (SPEC-41 A3b).

    Checks:
      1. prev-active -> candidate  (same region + same local day only)
      2. candidate -> next-locked  (same region + same local day only)

    Requires finite coordinates on the candidate and on every neighbour
    it is compared against.  Returns False when coords are missing.
    """
    if not _finite(cand_lat) or not _finite(cand_lng):
        return False

    target_region = getattr(target_node, "geo_region", None)

    # --- prev-active check (SPEC-10: hotel origin for first-of-day) ---
    prev_active = None
    for pi in range(target_idx - 1, -1, -1):
        pn = nodes[pi]
        if pn.status == NodeStatus.SKIPPED:
            continue
        if pn.node_kind == "booking" and pn.booking_type == "hotel":
            continue
        prev_active = pn
        break

    _used_hotel_origin = False
    if target_region:
        _slot_ld = _local_date_of(_ensure_aware(target_node.scheduled_start), target_region)
        _htl = find_covering_hotel(nodes, target_region, _slot_ld)
        if _htl is not None and is_first_unlocked_activity(
            target_node, nodes, target_region, _slot_ld
        ):
            if _finite(_htl.lat) and _finite(_htl.lng):
                _origin_instant = hotel_morning_origin(_htl, target_region, _slot_ld)
                if _origin_instant is not None:
                    _target_utc = _ensure_aware(target_node.scheduled_start)
                    if _target_utc >= _origin_instant:
                        _walk = _walking_minutes(_htl.lat, _htl.lng, cand_lat, cand_lng)
                        if _origin_instant + _td(minutes=_walk) > _target_utc:
                            return False
                        _used_hotel_origin = True

    if not _used_hotel_origin and prev_active is not None:
        pa_region = getattr(prev_active, "geo_region", None)
        if (
            pa_region
            and target_region
            and pa_region == target_region
            and _same_local_day(
                prev_active.scheduled_start,
                target_node.scheduled_start,
                target_region,
            )
        ):
            if not _finite(prev_active.lat) or not _finite(prev_active.lng):
                return False
            prev_end = prev_active.scheduled_start + _td(minutes=prev_active.duration_minutes)
            transfer = _walking_minutes(prev_active.lat, prev_active.lng, cand_lat, cand_lng)
            if prev_end + _td(minutes=transfer) > target_node.scheduled_start:
                return False

    # --- next-locked check ---
    next_lock = None
    for ni in range(target_idx + 1, len(nodes)):
        nn = nodes[ni]
        if nn.status == NodeStatus.SKIPPED:
            continue
        if nn.node_kind == "booking" and nn.booking_type == "hotel":
            continue
        nn_region = getattr(nn, "geo_region", None)
        if nn_region != target_region:
            break
        if not _same_local_day(target_node.scheduled_start, nn.scheduled_start, target_region):
            break
        if nn.is_locked:
            next_lock = nn
            break

    if next_lock is not None:
        if not _finite(next_lock.lat) or not _finite(next_lock.lng):
            return False
        cand_end = target_node.scheduled_start + _td(minutes=cand_dwell)
        transfer = _walking_minutes(cand_lat, cand_lng, next_lock.lat, next_lock.lng)
        if cand_end + _td(minutes=transfer) > next_lock.scheduled_start:
            return False

    # --- SPEC-10: flight cutoff (scoped to future flights, same region) ---
    if target_region:
        fl = find_constraining_flight(nodes, target_node)
        if fl is not None:
            if violates_flight_cutoff(
                target_node.scheduled_start,
                cand_dwell,
                fl,
                activity_lat=cand_lat,
                activity_lng=cand_lng,
            ):
                return False

    # --- SPEC-10: hotel return wall (only last unlocked of the day) ---
    if target_region and _finite(cand_lat) and _finite(cand_lng):
        _slot_ld2 = _local_date_of(_ensure_aware(target_node.scheduled_start), target_region)
        if is_last_unlocked_activity(target_node, nodes, target_region, _slot_ld2):
            hotel = find_covering_hotel(nodes, target_region, _slot_ld2)
            if hotel is not None:
                if violates_hotel_return(
                    target_node.scheduled_start,
                    cand_dwell,
                    hotel,
                    target_region,
                    _slot_ld2,
                    activity_lat=cand_lat,
                    activity_lng=cand_lng,
                ):
                    return False

    return True


def _geo_region_for_booking(
    preferred_region: str | None,
    raw_scheduled_start: str | None,
    trip_state,
) -> str | None:
    """Derive the booking geo_region for corridor trips.

    Resolution order:
    1. Explicit prefs geo_region, validated against trip.segments.
    2. Derive from *destination-local* date of scheduled_start vs
       each segment's [starts_on, ends_on].  Each segment is checked
       using its own timezone so that e.g. 2026-10-06T00:30 local LP
       resolves to LP (Oct 6) not VTE.
    3. If no segment owns the date: refuse (return None).  No silent
       nearest-segment assignment -- brief says "refuse without
       explicit traveller confirmation".

    For single-city trips (no segments) returns preferred_region
    unchanged (may be None; caller falls back to trip.geo_region).

    *raw_scheduled_start* is the original ISO string from preferences
    (not the UTC datetime) so we can re-parse per-segment TZ.
    """
    segments = getattr(trip_state, "segments", None) or []

    # Single-city trip: caller falls back to trip.geo_region.
    if not segments:
        return preferred_region  # may be None; caller resolves normally

    valid_regions = {s.geo_region for s in segments}

    # Explicit preference validated against segment list.
    if preferred_region and preferred_region in valid_regions:
        return preferred_region

    # Explicit preference that is NOT a corridor city: refuse.
    if preferred_region and preferred_region not in valid_regions:
        return None

    # No explicit preference: derive from scheduled_start date vs spans.
    # B5: use each segment's destination-local calendar date, not UTC .date().
    if raw_scheduled_start is not None:
        try:
            from services.destination_tz import parse_destination_wall_time

            for seg in segments:
                try:
                    utc_dt = parse_destination_wall_time(raw_scheduled_start, seg.geo_region)
                except (ValueError, TypeError):
                    continue
                from services.destination_tz import to_destination_local

                local_dt = to_destination_local(utc_dt, seg.geo_region)
                local_date = local_dt.date()
                if seg.starts_on <= local_date <= seg.ends_on:
                    return seg.geo_region
        except Exception:
            pass

    # B4: date outside all spans or no date: refuse, don't pick nearest.
    return None


class TripStateMachine:
    """State machine for trip management."""

    def __init__(self):
        self.max_loop_depth = settings.max_loop_depth

    async def process_event(
        self,
        trip_state: TripState,
        event_type: str,
        message: str,
        target_node_id: Optional[str] = None,
        preferences: Optional[dict] = None,
        now_utc: Optional[datetime] = None,
        user_id: str = "anonymous",
        is_anonymous: bool = True,
    ) -> Dict:
        state = {
            "trip_state": trip_state,
            "event_type": event_type,
            "now_utc": now_utc,
            "message": message,
            "target_node_id": target_node_id,
            "preferences": preferences or {},
            "loop_depth": 0,
            "routing_tier": RoutingTier.LIGHT,
            "from_cache": False,
            "venues_found": [],
            "response": "",
            "schedule_warnings": [],
            "breaker_tripped": False,
            "no_candidates": False,
            "user_id": user_id,
            "is_anonymous": is_anonymous,
        }

        # Bug #4: ASK_INFO bypasses legacy semantic cache entirely
        is_ask = event_type == EventType.ASK_INFO.value

        # SPEC-42 thin typed Move: deterministic, no venue search, no LLM.
        if event_type == EventType.MOVE_ACTIVITY.value:
            return self._handle_move(state)

        # Typed Ask-to-Add: add_activity + preferences.mode=ask_to_add
        _prefs = preferences or {}
        if event_type == EventType.ADD_ACTIVITY.value:
            if _prefs.get("mode") == "ask_to_add":
                return await self._handle_typed_add(state)
            if _prefs.get("mode") == "direct_add":
                return self._handle_direct_add(state)
            if _prefs.get("mode") == "uncatalogued_add":
                return self._handle_uncatalogued_add(state)
            if _prefs.get("mode") == "import_plan":
                return self._handle_import_plan(state)
            return self._refuse_bare_add(state)

        state = self._node_classify_intent(state)
        if not is_ask:
            state = self._node_check_cache(state)

        if not state["from_cache"]:
            state = self._node_venue_search(state)
            state = self._node_apply_structural(state)
            state = await self._node_generate_response(state)
            # Only cache non-ASK LIGHT responses -- never mutations.
            if (
                not is_ask
                and state["routing_tier"] == RoutingTier.LIGHT
                and state["event_type"] not in STRUCTURAL_EDIT_EVENTS
            ):
                self._store_light_response(state)

        # Bug #1: copy ask_response onto return dict
        result = {
            "updated_trip_state": state["trip_state"],
            "response": state["response"],
            "routing_tier_used": state["routing_tier"].value,
            "from_cache": state["from_cache"],
            "venues_found": state["venues_found"],
            "schedule_warnings": state.get("schedule_warnings") or [],
        }
        if state.get("booking_refused"):
            result["booking_refused"] = True
        if state.get("booking_reflow") is not None:
            result["booking_reflow"] = state["booking_reflow"]
        if "ask_response" in state:
            result["ask_response"] = state["ask_response"]
        return result

    # =========================================================================
    # Graph Nodes
    # =========================================================================

    def _node_classify_intent(self, state: Dict) -> Dict:
        tier, confidence = router_agent.classify_intent(state["message"], state["event_type"])
        state["routing_tier"] = tier
        state["confidence"] = confidence
        return state

    def _cache_scope(self, state: Dict) -> Dict[str, str]:
        """Exact-match semantic-cache context shared by check and store.

        SPEC-43 Gap 8: region + venue of the current-or-next node, plus the
        trip, the destination-local date, and the source version
        (itinerary version + catalog version). A change in any is a miss.
        """
        trip = state["trip_state"]
        now_utc = state.get("now_utc") or datetime.now(timezone.utc)
        cn = _current_or_next_pending(trip.nodes, now_utc)
        geo = getattr(cn, "geo_region", None) or trip.geo_region or ""
        venue = cn.venue_name if cn else ""
        return {
            "geo_region": geo,
            "venue_name": venue,
            "trip_id": str(trip.trip_id or ""),
            "local_date": _local_date_of(now_utc, geo).isoformat(),
            "source_version": f"{trip.version}:{_CATALOG_VERSION}",
        }

    @staticmethod
    def _restricted_needles(state: Dict) -> list:
        """Every node's confirmation_code and booking_notes (SPEC-43 Gap 3/8)."""
        trip = state["trip_state"]
        return [
            value
            for node in trip.nodes or []
            for value in (
                getattr(node, "confirmation_code", None),
                getattr(node, "booking_notes", None),
            )
            if value
        ]

    def _store_light_response(self, state: Dict) -> None:
        """Cache a LIGHT response for this identity / region / venue.

        SPEC-43 Gap 8: every node's confirmation_code and booking_notes are
        passed as restricted needles, so a response that echoes them is not
        stored.
        """
        needles = self._restricted_needles(state)
        cache_service.store_response(
            state["message"],
            state["response"],
            identity_scope=state["user_id"],
            restricted_needles=needles,
            **self._cache_scope(state),
        )

    def _node_check_cache(self, state: Dict) -> Dict:
        """Light requests only \u2014 structural edits always need fresh processing."""
        if (
            state["routing_tier"] == RoutingTier.LIGHT
            and state["event_type"] not in STRUCTURAL_EDIT_EVENTS
        ):
            # Resolve context for cache key so the same question in another
            # region, venue, trip, local day, or source version never hits.
            cache_result = cache_service.check_cache(
                state["message"],
                identity_scope=state["user_id"],
                restricted_needles=self._restricted_needles(state),
                **self._cache_scope(state),
            )
            if cache_result:
                response_text, _ = cache_result
                state["response"] = response_text
                state["from_cache"] = True
        return state

    def _node_venue_search(self, state: Dict) -> Dict:
        if state["routing_tier"] != RoutingTier.HEAVY:
            return state

        # SPEC-29: Cancel never needs venue search
        if state["event_type"] not in VENUE_REQUIRED_EVENTS:
            return state

        trip_state: TripState = state["trip_state"]
        user_lat = trip_state.current_context.location_lat
        user_lng = trip_state.current_context.location_lng
        target_node = next(
            (node for node in trip_state.nodes if node.node_id == state.get("target_node_id")),
            None,
        )

        # A sheet selection is an explicit choice, not another search prompt.
        # Resolve the stable ID server-side so the event applies exactly the
        # venue the traveller tapped without trusting client-supplied venue data.
        replacement_id = state["preferences"].get("replacement_venue_id")
        if state["event_type"] == EventType.SWAP_ACTIVITY.value and replacement_id:
            if target_node and target_node.venue_id == replacement_id:
                state["no_candidates"] = True
                return state
            replacement = db_service.get_venue_by_id(replacement_id)
            target_region = (
                target_node.geo_region if target_node else None
            ) or trip_state.geo_region
            if replacement is None or (
                replacement.geo_region and target_region and replacement.geo_region != target_region
            ):
                state["no_candidates"] = True
                return state
            # G0-B4: shared eligibility check (infrastructure + slot-typed).
            _target_slot_confirm = getattr(target_node, "slot_name", None) if target_node else None
            _repl_row = {
                "category": getattr(replacement, "category", None),
                "vibe_tags": getattr(replacement, "vibe_tags", None) or [],
            }
            from services.catalog_itinerary import is_swap_eligible_venue

            if not is_swap_eligible_venue(_repl_row, _target_slot_confirm):
                state["no_candidates"] = True
                return state
            # SPEC-41 A2: refuse CLOSED for the target slot
            structured = getattr(replacement, "opening_hours_structured", None)
            if target_node is not None:
                cand_dwell = _duration_for(
                    {"typical_dwell_minutes": getattr(replacement, "typical_dwell_minutes", None)}
                )
                hr = _hours_for_slot(
                    structured,
                    target_node.scheduled_start,
                    cand_dwell,
                    target_region,
                )
                if hr == _HoursResult.CLOSED:
                    state["no_candidates"] = True
                    return state
                # SPEC-41 A3b: unified reachability predicate
                target_idx = trip_state.nodes.index(target_node)
                if not _is_swap_reachable(
                    target_node,
                    getattr(replacement, "lat", None),
                    getattr(replacement, "lng", None),
                    cand_dwell,
                    trip_state.nodes,
                    target_idx,
                ):
                    state["no_candidates"] = True
                    return state
            state["venues_found"] = [
                VenueSearchResult(
                    venue=replacement,
                    similarity_score=0.0,
                    final_score=0.0,
                )
            ]
            return state

        search_query = state["message"]
        if state["preferences"].get("mood"):
            search_query += f" {state['preferences']['mood']}"
        if state["preferences"].get("vibe"):
            search_query += f" {state['preferences']['vibe']}"

        # Use the target node's city for structural changes. The last itinerary
        # node is not a safe proxy once a trip spans multiple cities.
        geo_region = (target_node.geo_region if target_node else None) or trip_state.geo_region

        venues = db_service.hybrid_venue_search(
            query=search_query,
            user_lat=user_lat,
            user_lng=user_lng,
            vibe_filter=state["preferences"].get("vibe_tags"),
            audience_filter=state["preferences"].get("audience"),
            geo_region=geo_region,
        )
        if state["event_type"] == EventType.SWAP_ACTIVITY.value and target_node:
            venues = [result for result in venues if result.venue.venue_id != target_node.venue_id]

        # SPEC-41 A2: hydrate + hours-filter swap search candidates.
        # Hybrid-search RPC may omit opening_hours_structured / typical_dwell_minutes;
        # hydrate each candidate from the catalog so the predicate sees real data.
        if (
            state["event_type"] == EventType.SWAP_ACTIVITY.value
            and target_node is not None
            and venues
        ):
            eligible = []
            _target_slot_search = getattr(target_node, "slot_name", None)
            from services.catalog_itinerary import is_swap_eligible_venue as _is_swap_elig

            for v in venues:
                hydrated = db_service.get_venue_by_id(v.venue.venue_id)
                if hydrated is None:
                    continue  # unhydratable candidate discarded
                v = VenueSearchResult(
                    venue=hydrated,
                    similarity_score=v.similarity_score,
                    final_score=v.final_score,
                )
                # G0-B4: shared eligibility check (infrastructure + slot-typed).
                _h_row = {
                    "category": getattr(v.venue, "category", None),
                    "vibe_tags": getattr(v.venue, "vibe_tags", None) or [],
                }
                if not _is_swap_elig(_h_row, _target_slot_search):
                    continue
                structured = getattr(v.venue, "opening_hours_structured", None)
                cand_dwell = _duration_for(
                    {"typical_dwell_minutes": getattr(v.venue, "typical_dwell_minutes", None)}
                )
                hr = _hours_for_slot(
                    structured,
                    target_node.scheduled_start,
                    cand_dwell,
                    geo_region,
                )
                if hr == _HoursResult.CLOSED:
                    continue

                # SPEC-41 A3b: unified reachability predicate
                target_idx = trip_state.nodes.index(target_node)
                if not _is_swap_reachable(
                    target_node,
                    getattr(v.venue, "lat", None),
                    getattr(v.venue, "lng", None),
                    cand_dwell,
                    trip_state.nodes,
                    target_idx,
                ):
                    continue

                eligible.append(v)
            venues = eligible

        # Maps validation -- swap uses target-slot structured hours as the sole
        # hours authority; do not call validate_venues (which uses datetime.now()).
        if venues and state["event_type"] != EventType.SWAP_ACTIVITY.value:
            venue_dicts = [
                {
                    "name": v.venue.name,
                    "lat": v.venue.lat,
                    "lng": v.venue.lng,
                    "opening_hours": v.venue.opening_hours,
                }
                for v in venues
            ]
            validated = maps_service.validate_venues(venue_dicts, user_lat, user_lng)
            validated_names = {v["name"] for v in validated}
            venues = [v for v in venues if v.venue.name in validated_names]

        # Keep several candidates so the circuit breaker has alternatives to try.
        state["venues_found"] = venues[:5]
        return state

    def _node_apply_structural(self, state: Dict) -> Dict:
        """Apply a structural edit with reschedule + circuit breaker.

        Non-structural HEAVY events (change_mood / weather_alert) and LIGHT
        events don\'t mutate the itinerary here.
        """
        event_type = state["event_type"]
        if event_type not in STRUCTURAL_EDIT_EVENTS:
            return state

        trip_state: TripState = state["trip_state"]
        venues: List[VenueSearchResult] = state["venues_found"]
        target = state.get("target_node_id")

        # SPEC-10: Booking anchors bypass venue search entirely
        if event_type == EventType.ADD_BOOKING.value:
            prefs = state.get("preferences") or {}
            raw_start = prefs.get("scheduled_start") or state.get("message")
            # SPEC G0-B2: resolve geo_region from segments for corridor trips.
            _pref_region = prefs.get("geo_region")
            # B5: pass raw ISO string so _geo_region_for_booking can re-parse
            # per-segment TZ.  Do NOT pre-parse to UTC here.
            bk_region = _geo_region_for_booking(_pref_region, raw_start, trip_state)
            if bk_region is None and (getattr(trip_state, "segments", None) or []):
                # B3: honest refusal -- set flag so router returns non-success.
                state["booking_refused"] = True
                state["schedule_warnings"] = [
                    "Could not determine which city this booking belongs to. "
                    "Please specify the city (geo_region) for this booking."
                ]
                return state
            if bk_region is None:
                bk_region = trip_state.geo_region
            booking_region = bk_region
            try:
                start_dt = _parse_wall_time(raw_start, booking_region)
            except (ValueError, TypeError):
                start_dt = datetime.now(tz=timezone.utc)

            bk_lat = prefs.get("lat")
            bk_lng = prefs.get("lng")
            bk_name = prefs.get("venue_name") or prefs.get("title") or "Booking"
            # SPEC-10: catalog name-match for missing coords (hotels only,
            # only when BOTH lat and lng are absent).
            bk_type = prefs.get("booking_type", "flight")
            # SPEC-42: a non-hotel booking inside an active excursion window is
            # refused before anything is inserted.
            from services.uncatalogued_add_service import (
                active_window_overlap,
                booking_over_window_message,
            )

            _window_hit = active_window_overlap(
                trip_state.nodes, start_dt, int(prefs.get("duration_minutes", 90)), bk_type
            )
            if _window_hit is not None:
                state["booking_refused"] = True
                state["schedule_warnings"] = [
                    booking_over_window_message(_window_hit, start_dt, booking_region)
                ]
                return state
            if bk_type == "hotel" and bk_lat is None and bk_lng is None and bk_region:
                from services.catalog_name_match import catalog_coords_for_name

                cat_lat, cat_lng = catalog_coords_for_name(bk_name, bk_region)
                if cat_lat is not None and cat_lng is not None:
                    bk_lat = cat_lat
                    bk_lng = cat_lng
            booking_node = TripNode(
                venue_name=bk_name,
                scheduled_start=start_dt,
                duration_minutes=int(prefs.get("duration_minutes", 90)),
                is_locked=True,
                status=NodeStatus.PENDING,
                micro_location=prefs.get("micro_location"),
                lat=bk_lat,
                lng=bk_lng,
                geo_region=bk_region,
                node_kind="booking",
                booking_type=prefs.get("booking_type", "flight"),
                confirmation_code=prefs.get("confirmation_code"),
                booking_notes=prefs.get("booking_notes"),
                import_source=prefs.get("import_source", "manual"),
            )
            nodes = list(trip_state.nodes)
            inserted = False
            for i, n in enumerate(nodes):
                if n.scheduled_start > booking_node.scheduled_start:
                    nodes.insert(i, booking_node)
                    inserted = True
                    break
            if not inserted:
                nodes.append(booking_node)
            result = reschedule_and_validate(nodes, mutated_node_ids={booking_node.node_id})
            trip_state.nodes = result.nodes
            state["schedule_warnings"] = result.warnings
            # SPEC-10 HITL reflow: propose thinning; nothing is skipped here.
            state["booking_reflow"] = build_booking_reflow(
                trip_state.nodes,
                booking_node.node_id,
                trip_state.geo_region,
                trip=trip_state,
                db=db_service,
            )
            return state

        # SPEC-10: Edit an existing booking (patch supplied fields only)
        # B6: validate first -- refuse with no mutation on invalid city/time.
        if event_type == EventType.EDIT_BOOKING.value:
            target_id = state.get("target_node_id")
            prefs = state.get("preferences") or {}
            node = next(
                (n for n in trip_state.nodes if n.node_id == target_id),
                None,
            )
            if node is None:
                return state

            # --- Phase 1: validate before mutating anything ---
            _has_segments = bool(getattr(trip_state, "segments", None) or [])
            new_region = node.geo_region  # default: keep current
            if "geo_region" in prefs:
                _validated = _geo_region_for_booking(prefs["geo_region"], None, trip_state)
                if _validated is None and _has_segments:
                    # B6: invalid city -> refuse, no mutation at all.
                    state["booking_refused"] = True
                    state["schedule_warnings"] = [
                        f"'{prefs['geo_region']}' is not a city on this corridor trip."
                    ]
                    return state
                new_region = _validated or prefs["geo_region"]

            new_start = node.scheduled_start
            if "scheduled_start" in prefs:
                _edit_tz_region = new_region or trip_state.geo_region
                try:
                    new_start = _parse_wall_time(prefs["scheduled_start"], _edit_tz_region)
                except (ValueError, TypeError):
                    state["booking_refused"] = True
                    state["schedule_warnings"] = ["Could not parse the booking time."]
                    return state

            # SPEC-42: only a changed time, duration or type is checked against
            # active excursion windows (values compared, not keys present).
            new_duration = (
                int(prefs["duration_minutes"])
                if "duration_minutes" in prefs
                else node.duration_minutes
            )
            new_type = prefs.get("booking_type", node.booking_type)
            if (
                new_start != node.scheduled_start
                or new_duration != node.duration_minutes
                or new_type != node.booking_type
            ):
                from services.uncatalogued_add_service import (
                    active_window_overlap,
                    booking_over_window_message,
                )

                _window_hit = active_window_overlap(
                    trip_state.nodes, new_start, new_duration, new_type, ignore_node_id=node.node_id
                )
                if _window_hit is not None:
                    state["booking_refused"] = True
                    state["schedule_warnings"] = [
                        booking_over_window_message(_window_hit, new_start, new_region)
                    ]
                    return state

            # --- Phase 2: all validated, now apply atomically ---
            schedule_changed = False
            time_changed = False  # SPEC-10 HITL reflow trigger
            _original_name = node.venue_name
            if "venue_name" in prefs:
                node.venue_name = prefs["venue_name"]
            if "booking_type" in prefs:
                node.booking_type = prefs["booking_type"]
            if "confirmation_code" in prefs:
                node.confirmation_code = prefs["confirmation_code"]
            if "booking_notes" in prefs:
                node.booking_notes = prefs["booking_notes"]
            if "import_source" in prefs:
                node.import_source = prefs["import_source"]
            if "duration_minutes" in prefs:
                new_duration = int(prefs["duration_minutes"])
                if new_duration != node.duration_minutes:
                    node.duration_minutes = new_duration
                    schedule_changed = True
                    time_changed = True
            if "micro_location" in prefs:
                node.micro_location = prefs["micro_location"]

            # B7: coords handling -- clear when the city changes unless an
            # exact catalog match resolves in the new region.
            _city_changed = "geo_region" in prefs and new_region != node.geo_region
            _title_changed = "venue_name" in prefs and prefs["venue_name"] != _original_name
            _bk_type = prefs.get("booking_type", node.booking_type)
            _bk_name = prefs.get("venue_name", node.venue_name)
            if _city_changed:
                # Clear old-city coords.
                node.lat = None
                node.lng = None
                # Attempt exact catalog re-resolve for hotels only.
                if _bk_type == "hotel" and new_region:
                    from services.catalog_name_match import catalog_coords_for_name

                    _cat_lat, _cat_lng = catalog_coords_for_name(_bk_name, new_region)
                    if _cat_lat is not None and _cat_lng is not None:
                        node.lat = _cat_lat
                        node.lng = _cat_lng
            elif _title_changed:
                # SPEC-10 slice 2: a title-only edit replaces only coordinates
                # the catalog filled (stored lat/lng equal the old name's row).
                # Supplied coordinates stay, whatever the new name matches.
                if _bk_type == "hotel" and new_region:
                    from services.catalog_name_match import catalog_coords_for_name

                    _old_lat, _old_lng = catalog_coords_for_name(_original_name, new_region)
                    _no_coords = node.lat is None and node.lng is None
                    _catalog_filled = (
                        _old_lat is not None and node.lat == _old_lat and node.lng == _old_lng
                    )
                    if _no_coords or _catalog_filled:
                        _cat_lat, _cat_lng = catalog_coords_for_name(_bk_name, new_region)
                        node.lat = _cat_lat
                        node.lng = _cat_lng
                # Explicit coords in the same edit win.
                if "lat" in prefs:
                    node.lat = prefs["lat"]
                if "lng" in prefs:
                    node.lng = prefs["lng"]
            else:
                # No city/title change: apply explicit coords from prefs.
                if "lat" in prefs:
                    node.lat = prefs["lat"]
                if "lng" in prefs:
                    node.lng = prefs["lng"]

            if "geo_region" in prefs:
                if new_region != node.geo_region:
                    schedule_changed = True  # C5: city change needs reschedule
                node.geo_region = new_region
            if new_start != node.scheduled_start:
                node.scheduled_start = new_start
                schedule_changed = True
                time_changed = True

            # node_kind and is_locked are NEVER changed by edit
            assert node.node_kind == "booking"
            assert node.is_locked is True
            if schedule_changed:
                # Re-sort into chronological order and reschedule
                nodes = list(trip_state.nodes)
                nodes.remove(node)
                inserted = False
                for i, n in enumerate(nodes):
                    if n.scheduled_start > node.scheduled_start:
                        nodes.insert(i, node)
                        inserted = True
                        break
                if not inserted:
                    nodes.append(node)
                result = reschedule_and_validate(nodes, mutated_node_ids={target_id})
                trip_state.nodes = result.nodes
                state["schedule_warnings"] = result.warnings
            if time_changed:
                state["booking_reflow"] = build_booking_reflow(
                    trip_state.nodes,
                    target_id,
                    trip_state.geo_region,
                    trip=trip_state,
                    db=db_service,
                )
            return state

        # SPEC-10: Delete an existing booking (remove, not skip)
        if event_type == EventType.DELETE_BOOKING.value:
            target_id = state.get("target_node_id")
            trip_state.nodes = [n for n in trip_state.nodes if n.node_id != target_id]
            result = reschedule_and_validate(list(trip_state.nodes), mutated_node_ids=set())
            trip_state.nodes = result.nodes
            state["schedule_warnings"] = result.warnings
            return state

        # SPEC-10 HITL reflow: confirmed intent skips flexible nodes in place
        # (same status flip as unlocked cancel), then reschedules.
        if event_type == EventType.CONFIRM_BOOKING_REFLOW.value:
            intent = (state.get("preferences") or {}).get("intent")
            if intent == INTENT_MOVE_NEXT_DAY:
                # The router already matched expected_plan to this plan.
                plan = compute_move_plan(trip_state, state.get("target_node_id"), db=db_service)
                if plan is not None:
                    entries, planned_nodes, plan_skipped = plan
                    moved = {e["node_id"] for e in entries if e["outcome"] == "move"}
                    result = reschedule_and_validate(
                        list(planned_nodes), mutated_node_ids=set(plan_skipped) | moved
                    )
                    trip_state.nodes = result.nodes
                    state["schedule_warnings"] = result.warnings
                    return state
            skipped = apply_booking_reflow(
                trip_state.nodes, state.get("target_node_id"), intent, trip_state.geo_region
            )
            result = reschedule_and_validate(list(trip_state.nodes), mutated_node_ids=set(skipped))
            trip_state.nodes = result.nodes
            state["schedule_warnings"] = result.warnings
            return state

        # SPEC-42: cancelling an excursion window restores the stops it skipped.
        if event_type == EventType.CANCEL_ACTIVITY.value:
            window = next(
                (
                    n
                    for n in trip_state.nodes
                    if n.node_id == state.get("target_node_id")
                    and n.time_window
                    and not n.is_locked
                ),
                None,
            )
            if window is not None:
                return self._cancel_window(state, trip_state, window)

        # SPEC-29 D4: Cancel uses a direct status-flip; no venue loop needed.
        if event_type == EventType.CANCEL_ACTIVITY.value:
            target = state.get("target_node_id")
            for node in trip_state.nodes:
                if node.node_id == target:
                    if node.is_locked:
                        # Refuse: locked nodes cannot be canceled.
                        return state
                    node.status = NodeStatus.SKIPPED
                    break
            result = reschedule_and_validate(list(trip_state.nodes), mutated_node_ids={target})
            trip_state.nodes = result.nodes
            state["schedule_warnings"] = result.warnings
            return state

        if event_type in VENUE_REQUIRED_EVENTS and not venues:
            state["no_candidates"] = True
            state["schedule_warnings"] = ["No suitable venues found for this change."]
            return state

        accepted = None
        attempt = 0
        while attempt < self.max_loop_depth:
            candidate_nodes = self._build_candidate_nodes(
                trip_state, event_type, target, venues, attempt
            )
            if candidate_nodes is None:
                break  # no further candidates to try
            if not candidate_nodes:
                # Apply-time recheck failed; advance to next candidate
                attempt += 1
                continue
            # SPEC-41 A2: scope warnings to actually-mutated nodes
            original_map = {n.node_id: n for n in trip_state.nodes}
            _mutated = set()
            for cn in candidate_nodes:
                orig = original_map.get(cn.node_id)
                if orig is None:
                    _mutated.add(cn.node_id)
                elif (
                    cn.venue_id != orig.venue_id
                    or cn.duration_minutes != orig.duration_minutes
                    or cn.scheduled_start != orig.scheduled_start
                ):
                    _mutated.add(cn.node_id)
            result = reschedule_and_validate(candidate_nodes, mutated_node_ids=_mutated)
            state["loop_depth"] = attempt + 1
            if not result.has_hard_conflict:
                accepted = result
                break
            attempt += 1

        if accepted is not None:
            trip_state.nodes = accepted.nodes
            state["schedule_warnings"] = accepted.warnings
        else:
            # Circuit breaker: no feasible candidate within max_loop_depth.
            state["breaker_tripped"] = True
            state["schedule_warnings"] = [
                "Couldn't find a change that keeps your locked reservations reachable in time."
            ]

        trip_state.updated_at = datetime.now(tz=timezone.utc)
        state["trip_state"] = trip_state
        return state

    def _build_candidate_nodes(
        self,
        trip_state: TripState,
        event_type: str,
        target_node_id: Optional[str],
        venues: List[VenueSearchResult],
        attempt: int,
    ) -> Optional[List[TripNode]]:
        """Return a fresh node list with the edit applied for this attempt, or
        None when there is no further candidate to try."""
        nodes = [n.model_copy(deep=True) for n in trip_state.nodes]

        if event_type == EventType.CANCEL_ACTIVITY.value:
            if attempt > 0:
                return None
            for node in nodes:
                if node.node_id == target_node_id and not node.is_locked:
                    node.status = NodeStatus.SKIPPED
                    break
            return nodes

        if event_type == EventType.SWAP_ACTIVITY.value:
            if attempt >= len(venues):
                return None
            venue = venues[attempt].venue
            cand_dwell = _duration_for(
                {"typical_dwell_minutes": getattr(venue, "typical_dwell_minutes", None)}
            )
            # Find the target slot in the fresh copy
            target_idx = None
            for i, node in enumerate(nodes):
                if node.node_id == target_node_id and not node.is_locked:
                    target_idx = i
                    break
            if target_idx is None:
                return None

            # Apply-time reachability recheck (SPEC-41 A3b)
            target_node = nodes[target_idx]
            geo_region = getattr(target_node, "geo_region", None) or trip_state.geo_region
            structured = getattr(venue, "opening_hours_structured", None)
            hr = _hours_for_slot(structured, target_node.scheduled_start, cand_dwell, geo_region)
            if hr == _HoursResult.CLOSED:
                return []  # advance to next candidate

            cand_lat = getattr(venue, "lat", None)
            cand_lng = getattr(venue, "lng", None)
            if not _is_swap_reachable(
                target_node, cand_lat, cand_lng, cand_dwell, nodes, target_idx
            ):
                return []  # advance to next candidate

            replacement = self._node_from_venue(
                venue, target_node.scheduled_start, cand_dwell, target_node.node_id
            )
            # G0: preserve the named slot from the target node.
            replacement.slot_name = target_node.slot_name
            nodes[target_idx] = replacement
            return nodes

        if event_type == EventType.ADD_ACTIVITY.value:
            if attempt >= len(venues):
                return None
            venue = venues[attempt].venue
            insert_at = len(nodes)
            if target_node_id:
                for i, node in enumerate(nodes):
                    if node.node_id == target_node_id:
                        insert_at = i + 1
                        break
            anchor = (
                nodes[insert_at - 1].scheduled_start
                if insert_at > 0 and nodes
                else datetime.now(tz=timezone.utc)
            )
            nodes.insert(
                insert_at,
                self._node_from_venue(venue, anchor, 90, None),
            )
            return nodes

        if event_type == EventType.REROUTE.value:
            window = venues[attempt:]
            if not window:
                return None
            vi = 0
            for i, node in enumerate(nodes):
                if not node.is_locked and node.status == NodeStatus.PENDING and vi < len(window):
                    nodes[i] = self._node_from_venue(
                        window[vi].venue,
                        node.scheduled_start,
                        node.duration_minutes,
                        node.node_id,
                    )
                    vi += 1
            return nodes

        return None

    @staticmethod
    def _node_from_venue(venue, scheduled_start, duration_minutes, node_id) -> TripNode:
        kwargs = dict(
            venue_name=venue.name,
            venue_id=venue.venue_id,
            scheduled_start=scheduled_start or datetime.now(tz=timezone.utc),
            duration_minutes=duration_minutes,
            is_locked=False,
            status=NodeStatus.PENDING,
            micro_location=venue.micro_location,
            vibe_tags=venue.vibe_tags,
            lat=venue.lat,
            lng=venue.lng,
            opening_hours=getattr(venue, "opening_hours", None),
            opening_hours_structured=getattr(venue, "opening_hours_structured", None),
            geo_region=getattr(venue, "geo_region", None),
            names_local=getattr(venue, "names_local", None),
            landmarks_local=getattr(venue, "landmarks_local", None),
            nearest_landmark=getattr(venue, "nearest_landmark", None),
        )
        if node_id is not None:
            kwargs["node_id"] = node_id
        return TripNode(**kwargs)

    @staticmethod
    def _local_day(node: TripNode, trip_state: TripState):
        """Destination-local calendar date of a node (UTC when tz unknown)."""
        from datetime import timezone as _tz

        from services.destination_tz import destination_tz

        tz = destination_tz(node.geo_region or trip_state.geo_region or "") or _tz.utc
        start = node.scheduled_start
        if start.tzinfo is None:
            start = start.replace(tzinfo=_tz.utc)
        return start.astimezone(tz).date()

    def _window_restore_clashes(
        self, cand: TripNode, nodes: List[TripNode], trip_state: TripState
    ) -> bool:
        """True when a skipped stop cannot come back without a clash.

        A clash is its slot used by a locked node or non-hotel booking that
        day, or its span overlapping one of those, or overlapping another
        non-skipped excursion window that day.
        """
        from datetime import timedelta

        day = self._local_day(cand, trip_state)
        start = cand.scheduled_start
        end = start + timedelta(minutes=cand.duration_minutes)
        for other in nodes:
            if other.node_id == cand.node_id or other.status == NodeStatus.SKIPPED:
                continue
            if self._local_day(other, trip_state) != day:
                continue
            is_hotel = other.node_kind == "booking" and other.booking_type == "hotel"
            anchor = (other.is_locked or other.node_kind == "booking") and not is_hotel
            o_start = other.scheduled_start
            o_end = o_start + timedelta(minutes=other.duration_minutes)
            overlaps = o_start < end and o_end > start
            if anchor and cand.slot_name and other.slot_name == cand.slot_name:
                return True
            if (anchor or other.time_window) and overlaps:
                return True
        return False

    def _try_window_restore(
        self,
        cand: TripNode,
        nodes: List[TripNode],
        trip_state: TripState,
        mutated: set,
        base_hard: bool,
    ):
        """Reschedule with *cand* back to PENDING; None when it clashes."""
        if self._window_restore_clashes(cand, nodes, trip_state):
            return None
        trial = [
            n.model_copy(update={"status": NodeStatus.PENDING, "skipped_by_window_id": None})
            if n.node_id == cand.node_id
            else n
            for n in nodes
        ]
        result = reschedule_and_validate(trial, mutated_node_ids=mutated | {cand.node_id})
        if result.has_hard_conflict and not base_hard:
            return None
        return result

    def _cancel_window(self, state: Dict, trip_state: TripState, window: TripNode) -> Dict:
        """SPEC-42: cancel an excursion window and restore the stops it skipped.

        Only stops tagged with this window's node_id are candidates. A
        legacy excursion (no tagged stops) cancels exactly as before. Names go
        in the transient state for the reply; nothing extra is persisted.
        """
        window.status = NodeStatus.SKIPPED
        mutated = {window.node_id}
        base = reschedule_and_validate(list(trip_state.nodes), mutated_node_ids=set(mutated))
        nodes, warnings = base.nodes, base.warnings
        owned = [
            n
            for n in nodes
            if n.status == NodeStatus.SKIPPED and n.skipped_by_window_id == window.node_id
        ]
        restored: List[str] = []
        clashed: List[str] = []
        if owned:
            candidates = owned
            for cand in sorted(candidates, key=lambda n: n.scheduled_start):
                result = self._try_window_restore(
                    cand, nodes, trip_state, mutated, base.has_hard_conflict
                )
                if result is None:
                    clashed.append(cand.venue_name)
                    continue
                nodes, warnings = result.nodes, result.warnings
                mutated.add(cand.node_id)
                restored.append(cand.venue_name)
        trip_state.nodes = nodes
        state["schedule_warnings"] = warnings
        state["window_cancel_restored"] = restored
        state["window_cancel_clashed"] = clashed
        return state

    async def _node_generate_response(self, state: Dict) -> Dict:
        """Node: produce the user-facing text (LLM when configured, else canned)."""
        # SPEC-29 D4: Cancel is fully deterministic -- no LLM, no RAG.
        if state["event_type"] == EventType.CANCEL_ACTIVITY.value:
            target = state.get("target_node_id")
            trip_state: TripState = state["trip_state"]
            target_node = next((n for n in trip_state.nodes if n.node_id == target), None)
            if target_node and target_node.is_locked:
                # Locked nodes cannot be canceled -- refuse calmly.
                state["response"] = (
                    f"'{target_node.venue_name}' is a locked booking and "
                    "cannot be canceled. Unlock it first if you need to remove it."
                )
                # Do not mutate state -- node stays unchanged.
                return state
            if target_node:
                state["response"] = f"Canceled {target_node.venue_name}."
                # SPEC-42: excursion cancel notice (names from the transient state).
                restored = state.get("window_cancel_restored") or []
                clashed = state.get("window_cancel_clashed") or []
                if restored:
                    noun = "stop" if len(restored) == 1 else "stops"
                    state["response"] += (
                        f" Brought back {len(restored)} {noun}: {', '.join(restored)}."
                    )
                if clashed:
                    verb = "it now clashes" if len(clashed) == 1 else "they now clash"
                    state["response"] += f" Left skipped because {verb}: {', '.join(clashed)}."
            else:
                state["response"] = "Activity canceled."
            return state

        if state["event_type"] == EventType.ADD_BOOKING.value:
            if state.get("booking_refused"):
                # B3: honest refusal -- use the schedule_warnings message.
                state["response"] = state.get("schedule_warnings", ["Booking refused."])[0]
                return state
            state["response"] = "Booking saved as a locked itinerary anchor."
            return state

        if state["event_type"] == EventType.EDIT_BOOKING.value:
            if state.get("booking_refused"):
                state["response"] = state.get("schedule_warnings", ["Edit refused."])[0]
                return state
            state["response"] = "Booking updated."
            return state

        if state["event_type"] == EventType.DELETE_BOOKING.value:
            state["response"] = "Booking removed from your itinerary."
            return state

        if state["event_type"] == EventType.CONFIRM_BOOKING_REFLOW.value:
            state["response"] = "Day adjusted around your booking."
            return state

        # SPEC-25: Grounded trip-scoped Ask -- retrieval-first
        if state["event_type"] == EventType.ASK_INFO.value:
            return await self._handle_grounded_ask(state)

        if state.get("breaker_tripped"):
            state["response"] = self._fallback_response(state)
            return state

        if state.get("no_candidates"):
            state["response"] = (
                "I couldn't find a suitable alternative nearby that fits your "
                "preferences and transit range, so your itinerary is unchanged."
            )
            return state

        # SPEC-41: swap_activity uses a deterministic response -- never LLM.
        # Placed AFTER no_candidates / breaker_tripped so a refused swap
        # keeps the honest refusal and never says "Swapped to ...".
        if state["event_type"] == EventType.SWAP_ACTIVITY.value:
            target_id = state.get("target_node_id")
            trip = state["trip_state"]
            applied = next((n for n in trip.nodes if n.node_id == target_id), None)
            if applied is not None:
                state["response"] = f"Swapped to {applied.venue_name}."
            else:
                state["response"] = "Activity swapped."
            return state

        if settings.litellm_api_key or settings.gemini_api_key:
            # Build destination context BEFORE try so the except clause
            # can use it regardless of whether the HEAVY or LIGHT path
            # threw.  Also used for cache keying and router fallback.
            trip = state["trip_state"]
            now_utc = state.get("now_utc") or datetime.now(timezone.utc)
            target_id = state.get("target_node_id")
            current_node = None
            next_node = None
            if target_id:
                current_node = next(
                    (n for n in trip.nodes if n.node_id == target_id),
                    None,
                )
            if current_node is None:
                current_node = _current_or_next_pending(trip.nodes, now_utc)
            if current_node:
                next_node = _next_eligible_pending(trip.nodes, current_node, now_utc)
            info_ctx = {
                "geo_region": (getattr(current_node, "geo_region", None) or trip.geo_region or ""),
            }
            if current_node:
                info_ctx["venue_name"] = current_node.venue_name
            if next_node:
                info_ctx["next_venue_name"] = next_node.venue_name

            try:
                if state["routing_tier"] == RoutingTier.HEAVY:
                    venues = [
                        {
                            "name": v.venue.name,
                            "micro_location": v.venue.micro_location,
                            "vibe_tags": v.venue.vibe_tags,
                            "lat": v.venue.lat,
                            "lng": v.venue.lng,
                        }
                        for v in state["venues_found"]
                    ]
                    base = await llm_service.generate_itinerary_response(
                        user_message=state["message"],
                        trip_state=state["trip_state"].model_dump(mode="json"),
                        venues_found=venues,
                        routing_tier="heavy",
                        context=info_ctx,
                        user_id=state.get("user_id"),
                    )
                else:
                    base = await llm_service.generate_info_response(
                        state["message"],
                        context=info_ctx,
                        user_id=state.get("user_id"),
                        restricted_needles=self._restricted_needles(state),
                    )
                state["response"] = base
            except Exception as exc:
                print(f"LLM generation failed, using canned fallback: {exc}")
                state["response"] = router_agent.generate_response(
                    state["message"],
                    state["routing_tier"],
                    {
                        "venues_found": state["venues_found"],
                        "geo_region": info_ctx.get("geo_region", ""),
                    },
                )
        else:
            trip = state["trip_state"]
            now_utc = state.get("now_utc") or datetime.now(timezone.utc)
            cn = _current_or_next_pending(trip.nodes, now_utc)
            fallback_geo = (
                (getattr(cn, "geo_region", None) or trip.geo_region or "")
                if cn
                else (trip.geo_region or "")
            )
            info_ctx = {"geo_region": fallback_geo}
            if cn:
                info_ctx["venue_name"] = cn.venue_name
            state["response"] = router_agent.generate_response(
                state["message"],
                state["routing_tier"],
                {
                    "venues_found": state["venues_found"],
                    "target_node_id": state.get("target_node_id", ""),
                    "geo_region": fallback_geo,
                },
            )

        return state

    async def _handle_grounded_ask(self, state: Dict) -> Dict:
        """SPEC-25: Grounded trip-scoped Ask via retrieval-first pipeline.

        Ask never persists itinerary nodes. Mutations return a proposal
        for the confirmation sheet.
        """
        trip = state["trip_state"]
        now_utc = state.get("now_utc") or datetime.now(timezone.utc)
        target_id = state.get("target_node_id")

        current_node = None
        next_node = None
        if target_id:
            current_node = next((n for n in trip.nodes if n.node_id == target_id), None)
        if current_node is None:
            current_node = _current_or_next_pending(trip.nodes, now_utc)
        if current_node:
            next_node = _next_eligible_pending(trip.nodes, current_node, now_utc)

        geo_region = getattr(current_node, "geo_region", None) or trip.geo_region or ""
        venue_name = current_node.venue_name if current_node else None
        venue_id = getattr(current_node, "venue_id", None) if current_node else None
        next_venue_name = next_node.venue_name if next_node else None

        current_summary = None
        if current_node:
            local_start = _to_local(current_node.scheduled_start, geo_region)
            current_summary = (
                f"{current_node.venue_name} at "
                f"{local_start.strftime('%H:%M')} "
                f"({current_node.duration_minutes} min)"
            )
        next_summary = None
        if next_node:
            # Use the next node's own geo_region for timezone conversion,
            # not the current node's, so cross-city corridors are correct.
            next_geo = getattr(next_node, "geo_region", None) or geo_region
            local_start = _to_local(next_node.scheduled_start, next_geo)
            next_summary = (
                f"{next_node.venue_name} at "
                f"{local_start.strftime('%H:%M')} "
                f"({next_node.duration_minutes} min)"
            )

        # Bug #9: per-request glossary, exact region match
        dish_glossary = load_dish_glossary(geo_region)
        ask_svc = AskService(
            llm_service=llm_service,
            db=db_service,
            dish_glossary=dish_glossary,
        )

        user_id = state.get("user_id", "anonymous")
        is_anonymous = state.get("is_anonymous", True)
        llm_key_present = bool(settings.litellm_api_key or settings.gemini_api_key)

        # SPEC-25 Phase B: pass trip nodes for TODAY_TONIGHT intent
        trip_nodes_dicts = [n.model_dump(mode="json") for n in trip.nodes]

        # SPEC-46: Route what_now via preferences.mode
        _prefs_raw = state.get("preferences") or {}
        if _prefs_raw.get("mode") == "what_now":
            from datetime import datetime as _dt
            from datetime import timezone as _tz

            try:
                wn_req = WhatNowRequest(
                    available_minutes=_prefs_raw.get("available_minutes", 90),
                    energy=_prefs_raw.get("energy", "normal"),
                    walking=_prefs_raw.get("walking", "normal"),
                    intent=_prefs_raw.get("intent", "anything"),
                    context_node_id=_prefs_raw.get("context_node_id"),
                )
            except (ValidationError, ValueError):
                ask_resp = AskResponse(
                    answer=(
                        "I could not process that What Now request. "
                        "Please pick from the available options and try again."
                    ),
                    tier=TrustTier.REFUSE,
                    path=AskPath.RETRIEVAL_MISS,
                    intent=AskIntent.WHAT_NOW,
                )
            else:
                _now = state.get("now_utc") or _dt.now(tz=_tz.utc)
                from services.reachability_provider import (
                    booking_return_enabled,
                    get_reachability_provider,
                )

                _provider = get_reachability_provider()
                booking_reach = None
                if booking_return_enabled():
                    import asyncio

                    reach, booking_reach = await asyncio.gather(
                        fetch_what_now_reachability(
                            request=wn_req,
                            trip_nodes=trip_nodes_dicts,
                            now_utc=_now,
                            geo_region=geo_region,
                            provider=_provider,
                            identity=user_id,
                        ),
                        fetch_booking_return_reachability(
                            trip_nodes=trip_nodes_dicts,
                            now_utc=_now,
                            geo_region=geo_region,
                            provider=_provider,
                            identity=user_id,
                        ),
                    )
                else:
                    reach = await fetch_what_now_reachability(
                        request=wn_req,
                        trip_nodes=trip_nodes_dicts,
                        now_utc=_now,
                        geo_region=geo_region,
                        provider=_provider,
                        identity=user_id,
                    )
                ask_resp = handle_what_now(
                    request=wn_req,
                    trip_nodes=trip_nodes_dicts,
                    now_utc=_now,
                    geo_region=geo_region,
                    db=db_service,
                    reach_polygons=reach,
                    booking_reach=booking_reach,
                )
        else:
            from services.ask_anchor import ask_anchor_for

            _ask_now = state.get("now_utc") or datetime.now(tz=timezone.utc)
            ask_resp = await ask_svc.handle_ask(
                question=state["message"],
                geo_region=geo_region,
                user_id=user_id,
                is_anonymous=is_anonymous,
                venue_name=venue_name,
                venue_id=venue_id or "",
                next_venue_name=next_venue_name,
                current_node_summary=current_summary,
                next_node_summary=next_summary,
                llm_key_present=llm_key_present,
                target_node_id=state.get("target_node_id"),
                trip_nodes=trip_nodes_dicts,
                near=None
                if trip_nodes_dicts
                else ask_anchor_for(trip_nodes_dicts, _ask_now, geo_region),
                in_trip=True,
            )

        state["response"] = ask_resp.answer
        # Bug #1: structured Ask envelope for downstream.
        # Proposal must match PlanChangeProposal schema when present.
        proposal_dict = None
        if ask_resp.proposal is not None:
            proposal_dict = {
                "event_type": ask_resp.proposal.get("event_type", "swap_activity"),
                "target_node_id": ask_resp.proposal.get("target_node_id", ""),
                "summary": ask_resp.proposal.get("summary", ""),
            }
        state["ask_response"] = {
            "answer": ask_resp.answer,
            "tier": ask_resp.tier.value,
            "path": ask_resp.path.value,
            "intent": ask_resp.intent.value,
            "source_ids": ask_resp.source_ids,
            "source_class": ask_resp.source_class,
            "from_cache": ask_resp.from_cache,
            "fallback_reason": ask_resp.fallback_reason,
            "proposal": proposal_dict,
            "food_disclaimer": ask_resp.food_disclaimer,
            "what_now": ask_resp.what_now,
            "added_node": getattr(ask_resp, "added_node", None),
        }
        return state

    async def _handle_typed_add(self, state: Dict) -> Dict:
        """Handle add_activity with preferences.mode=ask_to_add."""
        from datetime import datetime as _dt
        from datetime import timezone as _tz

        trip: TripState = state["trip_state"]
        geo_region = trip.geo_region or ""
        prefs = state.get("preferences") or {}
        trip_nodes_dicts = [n.model_dump(mode="json") for n in trip.nodes]
        _now = state.get("now_utc") or _dt.now(tz=_tz.utc)

        ask_resp = handle_ask_to_add(
            preferences=prefs,
            trip_nodes=trip_nodes_dicts,
            now_utc=_now,
            geo_region=geo_region,
            db=db_service,
        )

        if ask_resp.added_node is not None:
            new_node = TripNode(
                **{k: v for k, v in ask_resp.added_node.items() if k in TripNode.model_fields}
            )
            trip.nodes.append(new_node)
            state["trip_state"] = trip

        ask_response_dict = {
            "answer": ask_resp.answer,
            "tier": ask_resp.tier.value,
            "path": ask_resp.path.value,
            "intent": ask_resp.intent.value,
            "source_ids": ask_resp.source_ids,
            "source_class": ask_resp.source_class,
            "from_cache": False,
            "fallback_reason": "",
            "proposal": None,
            "food_disclaimer": None,
            "what_now": None,
            "added_node": ask_resp.added_node,
        }
        return {
            "updated_trip_state": trip,
            "response": ask_resp.answer,
            "routing_tier_used": "light",
            "from_cache": False,
            "venues_found": [],
            "schedule_warnings": [],
            "ask_response": ask_response_dict,
        }

    def _refuse_bare_add(self, state: Dict) -> Dict:
        """Refuse add_activity without a typed venue payload."""
        msg = (
            "I need a specific venue to add. Use What Now to browse "
            "available options, then tap Add to plan."
        )
        ask_response_dict = {
            "answer": msg,
            "tier": "refuse",
            "path": "retrieval_miss",
            "intent": "what_now",
            "source_ids": [],
            "source_class": "",
            "from_cache": False,
            "fallback_reason": "",
            "proposal": None,
            "food_disclaimer": None,
            "what_now": None,
            "added_node": None,
        }
        return {
            "updated_trip_state": state["trip_state"],
            "response": msg,
            "routing_tier_used": "light",
            "from_cache": False,
            "venues_found": [],
            "schedule_warnings": [],
            "ask_response": ask_response_dict,
        }

    def _handle_uncatalogued_add(self, state: Dict) -> Dict:
        """SPEC-42 trip-private Add: one node, no catalog write.

        Refusals carry ``uncatalogued_add_refused`` so the router refuses
        before persistence.
        """
        from services.uncatalogued_add_service import apply_uncatalogued_add

        trip: TripState = state["trip_state"]
        outcome = apply_uncatalogued_add(trip, state.get("preferences") or {}, db_service)
        if outcome.ok:
            trip = trip.model_copy(update={"nodes": outcome.nodes})
        result = {
            "updated_trip_state": trip,
            "response": outcome.message,
            "routing_tier_used": RoutingTier.LIGHT.value,
            "from_cache": False,
            "venues_found": [],
            "schedule_warnings": list(outcome.warnings),
        }
        if outcome.review is not None:
            # SPEC-42: review before skip; nothing is applied or persisted.
            result["excursion_review"] = outcome.review
        elif not outcome.ok:
            result["uncatalogued_add_refused"] = True
            result["uncatalogued_add_refusal_code"] = outcome.code
        return result

    def _handle_import_plan(self, state: Dict) -> Dict:
        """SPEC-58 batch import: existing add checks per item, one command.

        Refusals carry ``import_plan_refused`` so the router refuses before
        persistence (nothing written, no quota).
        """
        from services.catalog_match_service import apply_import_plan

        trip: TripState = state["trip_state"]
        outcome = apply_import_plan(trip, state.get("preferences") or {}, db_service)
        if outcome.ok:
            trip = trip.model_copy(update={"nodes": outcome.nodes})
        result = {
            "updated_trip_state": trip,
            "response": outcome.message,
            "routing_tier_used": RoutingTier.LIGHT.value,
            "from_cache": False,
            "venues_found": [],
            "schedule_warnings": [],
            "import_results": outcome.results,
        }
        if not outcome.ok:
            result["import_plan_refused"] = True
            result["import_plan_refusal_code"] = outcome.code
        return result

    def _handle_direct_add(self, state: Dict) -> Dict:
        """SPEC-42 empty-day catalog Add: one node, shared evaluator.

        Returns the real process_event contract. Refusals carry
        ``direct_add_refused`` so the router refuses before persistence.
        """
        from services.direct_add_service import apply_direct_add

        trip: TripState = state["trip_state"]
        outcome = apply_direct_add(trip, state.get("preferences") or {}, db_service)
        if outcome.ok:
            trip = trip.model_copy(update={"nodes": outcome.nodes})
        result = {
            "updated_trip_state": trip,
            "response": outcome.message,
            "routing_tier_used": RoutingTier.LIGHT.value,
            "from_cache": False,
            "venues_found": [],
            "schedule_warnings": [],
        }
        if not outcome.ok:
            result["direct_add_refused"] = True
            result["direct_add_refusal_code"] = outcome.code
        return result

    def _handle_move(self, state: Dict) -> Dict:
        """SPEC-42: move one flexible node to a typed date + slot.

        Returns the real process_event contract. On refusal the trip is
        returned unchanged with ``move_refused`` so the router can refuse
        before persistence and before quota.
        """
        from services.move_service import apply_move

        trip: TripState = state["trip_state"]
        outcome = apply_move(
            trip,
            state.get("target_node_id"),
            state.get("preferences") or {},
            db=db_service,
        )
        if outcome.ok:
            trip = trip.model_copy(update={"nodes": outcome.nodes})
        result = {
            "updated_trip_state": trip,
            "response": outcome.message,
            "routing_tier_used": RoutingTier.LIGHT.value,
            "from_cache": False,
            "venues_found": [],
            "schedule_warnings": [],
        }
        if not outcome.ok:
            result["move_refused"] = True
            result["move_refusal_code"] = outcome.code
        return result

    def _fallback_response(self, state: Dict) -> str:
        return (
            "I couldn't safely rework the schedule around your locked "
            "reservations for this request, so nothing was changed. Try a "
            "different activity, a nearer venue, or freeing up a locked slot. "
            "Your locked reservations remain intact."
        )


# Singleton instance
state_machine = TripStateMachine()
