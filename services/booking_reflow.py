"""SPEC-10 slice 1: create-then-book HITL reflow (proposal and apply).

Bookings define what is possible on a day; intent may only choose among the
remaining slots. This module thins existing flexible nodes only. It never
calls pack_day, never searches the catalog, and never invents venues. The
booking itself is saved immediately by add/edit; the thinning persists only
after the traveller confirms an intent (confirm_booking_reflow).

Affected days for one booking (one entry per local date, this booking only):

- flight / train / ferry / tour: the destination-local date of scheduled_start;
- hotel: the check-in local date (remaining at the check-in hour), and the
  checkout local date only when checkout is before 12:00 and no other hotel
  checks in on that date (chained stay). Middle nights are never listed.

A day is listed only when it has flexible nodes outside its conservative
slots. Nothing here logs node or place names.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional

from models.schemas import NodeStatus, TripNode
from services.booking_constraints import (
    _ensure_aware,
    _local_date_of,
    find_covering_hotel,
    is_hotel_booking,
)
from services.day_slots import SLOT_ORDER, compute_remaining_slots
from services.destination_tz import destination_tz

INTENT_CONSERVATIVE = "conservative"
INTENT_RESTORE_EVENING = "restore_evening"
INTENT_RESTORE_MORNING = "restore_morning"
INTENT_KEEP_OPEN = "keep_open"
INTENT_MOVE_NEXT_DAY = "move_next_day"  # SPEC-10 amendment 2026-11-29
BOOKING_REFLOW_INTENTS = (
    INTENT_CONSERVATIVE,
    INTENT_RESTORE_EVENING,
    INTENT_RESTORE_MORNING,
    INTENT_KEEP_OPEN,
    INTENT_MOVE_NEXT_DAY,
)
# A move chain never spans more trip days than this.
_MAX_CHAIN_DAYS = 14

KIND_ARRIVAL = "arrival"  # late arrival or hotel check-in at 14:00 or later
KIND_MORNING = "morning"  # hotel checkout morning or early departure
KIND_OTHER = "other"

_EVENING_SLOTS = ("afternoon_evening_tour", "dinner")
_MORNING_SLOT = "morning_tour"
_TRAVEL_TYPES = ("flight", "train", "ferry")


@dataclass(frozen=True)
class ReflowDay:
    local_date: date
    kind: str
    conservative: tuple


def _local(dt: datetime, region: Optional[str]) -> datetime:
    aware = _ensure_aware(dt)
    tz = destination_tz(region)
    return aware.astimezone(tz) if tz is not None else aware


def _node_local_date(node: TripNode, fallback_region: Optional[str]) -> date:
    return _local_date_of(node.scheduled_start, node.geo_region or fallback_region)


def _is_flexible(node: TripNode) -> bool:
    return (
        not node.is_locked
        and node.node_kind != "booking"
        and node.status not in (NodeStatus.SKIPPED, NodeStatus.COMPLETED)
        and bool(node.slot_name)
    )


def _chained_checkin(
    booking: TripNode, nodes: List[TripNode], day: date, region: Optional[str]
) -> bool:
    """True when another hotel booking checks in on *day* (chained stay)."""
    for node in nodes:
        if node.node_id == booking.node_id or not is_hotel_booking(node):
            continue
        if node.status == NodeStatus.SKIPPED:
            continue
        if _node_local_date(node, region) == day:
            return True
    return False


def affected_days(
    booking: TripNode, nodes: List[TripNode], trip_region: Optional[str]
) -> List[ReflowDay]:
    """Candidate days for this booking, before the non-empty extras filter."""
    region = booking.geo_region or trip_region
    start = _local(booking.scheduled_start, region)
    btype = booking.booking_type
    if btype == "hotel":
        # Check-in day: the arrival-hour rows of the table. has_hotel=False so
        # a check-in before noon is not read as the checkout row.
        hour = start.hour
        days = [
            ReflowDay(
                start.date(),
                KIND_ARRIVAL if hour >= 14 else KIND_OTHER,
                tuple(compute_remaining_slots(hour, "hotel", False)),
            )
        ]
        checkout = _local(
            booking.scheduled_start + timedelta(minutes=booking.duration_minutes), region
        )
        if (
            checkout.hour < 12
            and checkout.date() != start.date()
            and not _chained_checkin(booking, nodes, checkout.date(), trip_region)
        ):
            days.append(
                ReflowDay(
                    checkout.date(),
                    KIND_MORNING,
                    tuple(compute_remaining_slots(checkout.hour, "hotel", True)),
                )
            )
        return days

    hour = start.hour
    has_hotel = find_covering_hotel(nodes, region, start.date()) is not None
    if btype in _TRAVEL_TYPES and hour >= 14:
        kind = KIND_ARRIVAL
    elif btype in _TRAVEL_TYPES and hour < 12:
        kind = KIND_MORNING
    else:
        kind = KIND_OTHER
    return [ReflowDay(start.date(), kind, tuple(compute_remaining_slots(hour, btype, has_hotel)))]


def remaining_for(intent: str, day: ReflowDay) -> tuple:
    """Remaining slots on *day* for *intent* (section 3 table, Option A scope)."""
    if intent == INTENT_CONSERVATIVE:
        return day.conservative
    if intent == INTENT_RESTORE_EVENING:
        return _EVENING_SLOTS if day.kind == KIND_ARRIVAL else day.conservative
    if intent == INTENT_RESTORE_MORNING:
        if day.kind != KIND_MORNING or _MORNING_SLOT in day.conservative:
            return day.conservative
        wanted = set(day.conservative) | {_MORNING_SLOT}
        return tuple(s for s in SLOT_ORDER if s in wanted)
    if intent == INTENT_KEEP_OPEN:
        return ()
    if intent == INTENT_MOVE_NEXT_DAY:
        # Extras that cannot move fall back to the conservative skip.
        return day.conservative
    raise ValueError("unknown booking reflow intent")


def _flexible_on(day: ReflowDay, nodes: List[TripNode], region: Optional[str]) -> List[TripNode]:
    return [n for n in nodes if _is_flexible(n) and _node_local_date(n, region) == day.local_date]


def _listed_days(booking: TripNode, nodes: List[TripNode], trip_region: Optional[str]):
    """(day, extra nodes) for days whose conservative set squeezes a node."""
    listed = []
    seen = set()
    for day in affected_days(booking, nodes, trip_region):
        if day.local_date in seen:
            continue
        seen.add(day.local_date)
        extra = [
            n for n in _flexible_on(day, nodes, trip_region) if n.slot_name not in day.conservative
        ]
        if extra:
            listed.append((day, extra))
    return listed


def _find_booking(nodes: List[TripNode], booking_node_id: Optional[str]) -> Optional[TripNode]:
    for node in nodes:
        if node.node_id == booking_node_id and node.node_kind == "booking":
            return node
    return None


def _same_city_day(trip, city: str, day: date) -> bool:
    """apply_move's corridor rule: a day is in *city* when a node of that city
    falls on it. A single-city trip has every span day in the same city."""
    from services.move_service import _is_corridor, _local_date, _region

    if not _is_corridor(trip):
        return True
    return any(_region(n, trip) == city and _local_date(n, trip) == day for n in trip.nodes)


def _move_next_day_offered(trip, booking: TripNode, listed) -> bool:
    """Offered only when every listed day has a following same-city trip day."""
    from services.move_service import _region, trip_span

    span = trip_span(trip)
    if span is None or not listed:
        return False
    city = _region(booking, trip)
    for day, _extra in listed:
        following = day.local_date + timedelta(days=1)
        if following > span[1] or not _same_city_day(trip, city, following):
            return False
    return True


def _slot_rank(node: TripNode) -> int:
    return SLOT_ORDER.index(node.slot_name) if node.slot_name in SLOT_ORDER else len(SLOT_ORDER)


def compute_move_plan(trip, booking_node_id: str, db=None):
    """Deterministic move_next_day plan, dry run on a deep copy.

    Returns (entries, nodes, skipped_ids) or None when the intent is not
    offered. Each extra node E (listed day ascending, then SLOT_ORDER) targets
    the same slot on the next day; a holder there is bumped one more day,
    until a free day. The chain is applied from the free end backwards, every
    step through move_service.apply_move. Any refusal, the trip end or another
    city makes E a skip (conservative) and nothing in its chain moves.
    """
    from services.move_service import MOVE_MODE, _local_date, _region, apply_move, trip_span

    booking = _find_booking(trip.nodes, booking_node_id)
    if booking is None or booking.status == NodeStatus.SKIPPED:
        return None
    listed = _listed_days(booking, trip.nodes, trip.geo_region)
    if not _move_next_day_offered(trip, booking, listed):
        return None
    span_end = trip_span(trip)[1]
    ordered = [
        (day.local_date, node)
        for day, extra in sorted(listed, key=lambda pair: pair[0].local_date)
        for node in sorted(extra, key=_slot_rank)
    ]
    work = trip.model_copy(deep=True)
    entries: List[Dict] = []
    handled: set = set()
    skipped: List[str] = []
    for start_day, extra in ordered:
        if extra.node_id in handled:
            continue
        handled.add(extra.node_id)
        first = next(n for n in work.nodes if n.node_id == extra.node_id)
        slot = first.slot_name
        city = _region(first, work)
        chain = [first]
        reason = None
        target_day = start_day + timedelta(days=1)
        while True:
            if len(chain) > _MAX_CHAIN_DAYS or target_day > span_end:
                reason = "outside_span"
                break
            if not _same_city_day(work, city, target_day):
                reason = "cross_city_date"
                break
            in_chain = {c.node_id for c in chain}
            holder = next(
                (
                    n
                    for n in work.nodes
                    if _is_flexible(n)
                    and n.slot_name == slot
                    and n.node_id not in in_chain
                    and _region(n, work) == city
                    and _local_date(n, work) == target_day
                ),
                None,
            )
            if holder is None:
                break
            chain.append(holder)
            target_day += timedelta(days=1)
        trial = work
        if reason is None:
            for i in range(len(chain) - 1, -1, -1):
                outcome = apply_move(
                    trial,
                    chain[i].node_id,
                    {
                        "mode": MOVE_MODE,
                        "target_date": (start_day + timedelta(days=i + 1)).isoformat(),
                        "target_slot": slot,
                    },
                    db=db,
                )
                if not outcome.ok:
                    reason = outcome.code
                    break
                trial = trial.model_copy(update={"nodes": outcome.nodes})
        if reason is None:
            work = trial
            for i, node in enumerate(chain):
                handled.add(node.node_id)
                entries.append(
                    {
                        "node_id": node.node_id,
                        "from_date": (start_day + timedelta(days=i)).isoformat(),
                        "to_date": (start_day + timedelta(days=i + 1)).isoformat(),
                        "slot": slot,
                        "outcome": "move",
                        "reason": None,
                    }
                )
        else:
            skipped.append(first.node_id)
            entries.append(
                {
                    "node_id": first.node_id,
                    "from_date": start_day.isoformat(),
                    "to_date": None,
                    "slot": slot,
                    "outcome": "skip",
                    "reason": reason,
                }
            )
    for node in work.nodes:
        if node.node_id in skipped:
            node.status = NodeStatus.SKIPPED
    return entries, list(work.nodes), skipped


def move_plan_signature(entries) -> List[tuple]:
    """Comparable form of a plan: (node_id, to_date, outcome) in plan order."""
    return [(e.get("node_id"), e.get("to_date"), e.get("outcome")) for e in entries]


def expected_plan_matches(entries, expected) -> bool:
    """True when the client's expected_plan equals the recomputed plan."""
    if not isinstance(expected, list) or not all(isinstance(e, dict) for e in expected):
        return False
    return move_plan_signature(entries) == move_plan_signature(expected)


def build_booking_reflow(
    nodes: List[TripNode],
    booking_node_id: str,
    trip_region: Optional[str],
    *,
    trip=None,
    db=None,
) -> Optional[Dict]:
    """Proposal DTO for this booking, or None when no flexible node is squeezed.

    With *trip* (and *db* for venue profiles) the proposal also offers
    move_next_day, first and as the default, when it applies.
    """
    booking = _find_booking(nodes, booking_node_id)
    if booking is None or booking.status == NodeStatus.SKIPPED:
        return None
    listed = _listed_days(booking, nodes, trip_region)
    if not listed:
        return None
    kinds = {day.kind for day, _ in listed}
    intents = [INTENT_CONSERVATIVE]
    if KIND_ARRIVAL in kinds:
        intents.append(INTENT_RESTORE_EVENING)
    if KIND_MORNING in kinds:
        intents.append(INTENT_RESTORE_MORNING)
    intents.append(INTENT_KEEP_OPEN)
    proposal = {
        "booking_node_id": booking.node_id,
        "intents": intents,
        "default_intent": INTENT_CONSERVATIVE,
        "days": [
            {
                "local_date": day.local_date.isoformat(),
                "conservative_slots": list(day.conservative),
                "extra_node_ids": [n.node_id for n in extra],
            }
            for day, extra in listed
        ],
    }
    if trip is not None:
        plan = compute_move_plan(
            trip.model_copy(update={"nodes": list(nodes)}), booking.node_id, db
        )
        if plan is not None:
            proposal["intents"] = [INTENT_MOVE_NEXT_DAY] + intents
            proposal["default_intent"] = INTENT_MOVE_NEXT_DAY
            proposal["move_plan"] = plan[0]
    return proposal


def apply_booking_reflow(
    nodes: List[TripNode], booking_node_id: str, intent: str, trip_region: Optional[str]
) -> List[str]:
    """Skip in place (same as unlocked cancel) every flexible node on a listed
    day whose slot is outside the intent's remaining set. Returns skipped ids.
    Idempotent: already-skipped nodes are not flexible and are never counted.
    """
    if intent not in BOOKING_REFLOW_INTENTS:
        raise ValueError("unknown booking reflow intent")
    booking = _find_booking(nodes, booking_node_id)
    if booking is None:
        return []
    listed = _listed_days(booking, nodes, trip_region)
    to_skip: List[TripNode] = []
    for day, _extra in listed:
        remaining = remaining_for(intent, day)
        to_skip.extend(
            n for n in _flexible_on(day, nodes, trip_region) if n.slot_name not in remaining
        )
    for node in to_skip:
        node.status = NodeStatus.SKIPPED
    return [n.node_id for n in to_skip]
