"""Travel Buddy MVP - Pydantic Models & TypedDicts

Defines the TripState schema, request/response models, and
all data structures used across the application.
"""

from __future__ import annotations

import uuid
import datetime as _dt_module
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Literal, Optional, TypedDict

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_serializer

from models.ids import generate_node_id


# ==============================================================================
# Enums
# ==============================================================================


class TierStatus(str, Enum):
    FREE = "free"
    PRO = "pro"


class NodeStatus(str, Enum):
    PENDING = "pending"
    ACTIVE = "active"
    COMPLETED = "completed"
    SKIPPED = "skipped"


class RoutingTier(str, Enum):
    LIGHT = "light"
    HEAVY = "heavy"


class EventType(str, Enum):
    """User event types that trigger state changes."""

    CANCEL_ACTIVITY = "cancel_activity"
    SWAP_ACTIVITY = "swap_activity"
    ADD_ACTIVITY = "add_activity"
    CHANGE_MOOD = "change_mood"
    WEATHER_ALERT = "weather_alert"
    TRANSLATE = "translate"
    ASK_INFO = "ask_info"
    REROUTE = "reroute"
    ADD_BOOKING = "add_booking"
    EDIT_BOOKING = "edit_booking"
    DELETE_BOOKING = "delete_booking"
    MOVE_ACTIVITY = "move_activity"  # SPEC-42 thin typed Move
    CONFIRM_BOOKING_REFLOW = "confirm_booking_reflow"  # SPEC-10 HITL reflow


# ==============================================================================
# TripState (Core State Object - TypedDict for LangGraph)
# ==============================================================================


class TripNode(BaseModel):
    """A single activity node in the itinerary graph."""

    node_id: str = Field(default_factory=lambda: generate_node_id())
    venue_name: str
    venue_id: Optional[str] = None
    scheduled_start: datetime
    duration_minutes: int = 90
    is_locked: bool = False
    status: NodeStatus = NodeStatus.PENDING
    micro_location: Optional[str] = None
    vibe_tags: List[str] = []
    lat: Optional[float] = None
    lng: Optional[float] = None
    opening_hours: Optional[str] = None  # "HH:MM-HH:MM"; used for re-validation
    opening_hours_structured: Optional[Dict[str, Any]] = None  # SPEC-41 A2
    geo_region: Optional[str] = None  # Per-node region; overrides trip's default for multi-city
    names_local: Optional[Dict[str, Any]] = (
        None  # SPEC-12: {lang: {value, source}} local script names
    )
    landmarks_local: Optional[Dict[str, Any]] = None  # SPEC-12: {lang: landmark_text}
    nearest_landmark: Optional[str] = None  # SPEC-12: English-language landmark
    # SPEC-10: Booking anchor fields
    node_kind: str = "activity"  # "activity" | "booking"
    booking_type: Optional[str] = None  # "flight" | "hotel" | "train" | "ferry" | "tour"
    confirmation_code: Optional[str] = None
    booking_notes: Optional[str] = None
    import_source: Optional[str] = None  # "manual" | "email" | "pdf" | "screenshot"
    # SPEC-41: named day slot for flexible catalog-packed nodes.
    # Locked bookings keep None (they render exact local times).
    slot_name: Optional[str] = None
    # SPEC-42: provenance. Missing on old cached trips -> "catalog".
    # "trip_private" = traveller-added place, never written to the catalog.
    place_source: Literal["catalog", "trip_private"] = "catalog"
    # SPEC-42 unknown-time excursion window (trip-private Add only).
    time_window: Optional[Literal["morning", "afternoon", "whole_day"]] = None
    # SPEC-42: node_id of the excursion window that skipped this stop in place
    # (set only by the window apply path; cleared when the stop is restored).
    skipped_by_window_id: Optional[str] = None


class CurrentContext(BaseModel):
    """Real-time traveler context."""

    location_lat: float = 25.1972
    location_lng: float = 55.2744
    time_of_day: str = "14:30"
    weather_condition: Optional[str] = None
    mood: Optional[str] = None


class ExecutionControl(BaseModel):
    """Cost-control metadata for the state machine."""

    routing_tier: RoutingTier = RoutingTier.LIGHT
    loop_depth_counter: int = 0
    max_loop_depth: int = 3


class TripSegmentIn(BaseModel):
    """SPEC-36: One city segment in a corridor create request."""

    geo_region: str
    starts_on: _dt_module.date
    ends_on: _dt_module.date


class TripSegment(BaseModel):
    """SPEC-36: Stored city segment in a corridor trip."""

    geo_region: str
    starts_on: _dt_module.date
    ends_on: _dt_module.date


class SupportedCorridor(BaseModel):
    """Client-facing corridor limits advertised by the trip list."""

    corridor_id: str
    display_name: str
    geo_regions: List[str]
    max_days: int
    max_days_per_segment: int
    max_days_per_region: Dict[str, int]


class CreationContext(BaseModel):
    """SPEC-40: Persisted inputs from the guided create flow.

    Stored inside TripState JSON so no migration is needed.
    Party remains in the existing SPEC-03 party contract.
    """

    destination: Optional[str] = None  # geo_region selected
    start_date_local: Optional[str] = None  # inclusive YYYY-MM-DD
    end_date_local: Optional[str] = None  # inclusive YYYY-MM-DD
    interest_ids: List[str] = Field(default_factory=list)


class TripState(BaseModel):
    """The live, mutable trip state object."""

    trip_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    version: int = Field(default=1, ge=1)
    geo_region: str = "dubai_uae"  # Per-trip geo-fence; unlocks multi-city
    current_context: CurrentContext = CurrentContext()
    execution_control: ExecutionControl = ExecutionControl()
    nodes: List[TripNode] = []
    schedule_basis: Optional[str] = None  # SPEC-35: "region_local_v1" when node times use region TZ
    corridor_id: Optional[str] = None  # SPEC-36: corridor identifier
    segments: List[TripSegment] = []  # SPEC-36: ordered city segments
    creation_context: Optional[CreationContext] = None  # SPEC-40: guided create inputs
    created_at: datetime = Field(default_factory=lambda: datetime.now(tz=timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(tz=timezone.utc))


class TripSummary(BaseModel):
    """Small projection used by the home/trip list."""

    trip_id: str
    geo_region: str
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    node_count: int
    booking_count: int
    updated_at: datetime
    corridor_id: Optional[str] = None  # SPEC-36


class FeaturedStop(BaseModel):
    """Current or next actionable stop inside a featured trip."""

    node_id: str
    venue_id: Optional[str] = None
    venue_name: str
    scheduled_start: datetime
    status: NodeStatus
    geo_region: Optional[str] = None


class FeaturedTrip(BaseModel):
    """Lightweight projection for the Home featured card.

    Contains the trip header plus the single actionable stop.
    Never includes state_json or a full node list.
    """

    trip_id: str
    geo_region: str
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    is_active: bool
    actionable_stop: Optional[FeaturedStop] = None
    corridor_id: Optional[str] = None  # SPEC-36


# TypedDict version for LangGraph state
class GraphState(TypedDict):
    """LangGraph-compatible state dict."""

    trip_state: dict  # Serialized TripState
    user_message: str
    event_type: str
    routing_tier: str
    loop_depth: int
    response: str
    venues_found: list
    requires_rewrite: bool


# ==============================================================================
# API Request/Response Models
# ==============================================================================


class TripEventRequest(BaseModel):
    """POST /api/v1/trip/event - Incoming user event."""

    # NOTE: user_id is derived from the auth token server-side; any value sent
    # by the client is ignored. Kept optional only for backward compatibility.
    user_id: Optional[str] = None
    trip_id: str
    event_type: EventType
    message: str
    target_node_id: Optional[str] = None
    preferences: Optional[dict] = None
    command_id: Optional[str] = Field(default=None, min_length=1, max_length=128)
    expected_version: Optional[int] = Field(default=None, ge=1)


class PlanChangeProposal(BaseModel):
    """SPEC-25: Typed plan-change proposal for HITL confirmation."""

    event_type: Literal["swap_activity", "cancel_activity", "add_activity", "reroute"]
    target_node_id: str = ""
    summary: str = ""


class WhatNowCandidate(BaseModel):
    candidate_id: str
    venue_id: str
    name: str
    micro_location_display: str = ""
    category: str = ""
    typical_dwell_minutes: Optional[int] = None
    scheduled_start: Optional[str] = None
    reason_codes: List[str] = []
    unknown_fields: List[str] = []


class WhatNowResult(BaseModel):
    location_source: Literal["trip_position", "region_anchor"]
    context_label: str
    candidates: List[WhatNowCandidate] = []
    reachability_source: Literal["network_isochrone", "haversine_estimate", "not_applicable"] = (
        "haversine_estimate"
    )
    booking_reachability_source: Literal[
        "network_isochrone", "haversine_estimate", "not_applicable"
    ] = "not_applicable"


class AskResponseEnvelope(BaseModel):
    """SPEC-25: Typed Ask response envelope."""

    answer: str
    tier: Literal["assert", "hedge", "ask", "defer", "refuse"]
    path: Literal[
        "grounded_deterministic",
        "grounded_model_phrased",
        "cache_hit",
        "no_key",
        "retrieval_miss",
        "budget_exhausted",
        "breaker_open",
        "model_error_fallback",
        "out_of_scope",
    ]
    intent: Literal[
        "place_identity",
        "opening_hours",
        "dish_fact",
        "trip_current_next",
        "plan_change",
        "today_tonight",
        "nearby_option",
        "practical_rule",
        "compare",
        "what_now",
        "out_of_scope",
    ]
    source_ids: List[str] = []
    source_class: str = ""
    from_cache: bool = False
    fallback_reason: str = ""
    proposal: Optional[PlanChangeProposal] = None
    food_disclaimer: Optional[str] = None
    what_now: Optional[WhatNowResult] = None


class BookingReflowDay(BaseModel):
    """SPEC-10 HITL reflow: one affected local day of a booking."""

    model_config = ConfigDict(extra="forbid")

    local_date: str
    conservative_slots: List[str]
    extra_node_ids: List[str]


class BookingReflowMove(BaseModel):
    """SPEC-10 move_next_day: one plan entry (no venue or node names)."""

    model_config = ConfigDict(extra="forbid")

    node_id: str
    from_date: str
    to_date: Optional[str] = None  # null when outcome is "skip"
    slot: str
    outcome: str  # "move" | "skip"
    reason: Optional[str] = None  # apply_move refusal code when "skip"


class BookingReflow(BaseModel):
    """SPEC-10 HITL reflow proposal (closed shape; persisted only on confirm)."""

    model_config = ConfigDict(extra="forbid")

    booking_node_id: str
    intents: List[str]
    default_intent: str = "conservative"
    days: List[BookingReflowDay]
    # Only when move_next_day is offered; omitted from the wire otherwise.
    move_plan: Optional[List[BookingReflowMove]] = None

    @model_serializer(mode="wrap")
    def _omit_absent_move_plan(self, handler):
        data = handler(self)
        if isinstance(data, dict) and data.get("move_plan") is None:
            data.pop("move_plan", None)
        return data


class ExcursionReview(BaseModel):
    """SPEC-42 unknown-time excursion: stops a window would skip (not applied)."""

    model_config = ConfigDict(extra="forbid")

    time_window: str
    skip_node_ids: List[str]


class ImportPlanItemResult(BaseModel):
    """SPEC-58: one per-item result of an import_plan batch."""

    model_config = ConfigDict(extra="forbid")

    index: int
    status: Literal["added", "refused"]
    node_id: Optional[str] = None
    code: Optional[str] = None
    message: Optional[str] = None


class CatalogMatchRequest(BaseModel):
    """SPEC-58: stop names plus a registered region; nothing else."""

    model_config = ConfigDict(extra="forbid")

    geo_region: str
    names: List[str]

    @field_validator("geo_region")
    @classmethod
    def _region(cls, value: str) -> str:
        from config.regions import REGIONS

        if value not in REGIONS:
            raise ValueError("geo_region is not a supported region")
        return value

    @field_validator("names")
    @classmethod
    def _names(cls, value: List[str]) -> List[str]:
        if not 1 <= len(value) <= 60:
            raise ValueError("send 1 to 60 names")
        cleaned = [v.strip() for v in value]
        if any(not 2 <= len(v) <= 80 for v in cleaned):
            raise ValueError("each name must be 2 to 80 characters")
        return cleaned


class CatalogMatchVenue(BaseModel):
    venue_id: str
    name: str
    geo_region: Optional[str] = None
    provenance: str


class CatalogMatchResult(BaseModel):
    name: str
    match: Optional[CatalogMatchVenue] = None
    near: List[CatalogMatchVenue] = []


class CatalogMatchResponse(BaseModel):
    results: List[CatalogMatchResult]


class TripEventResponse(BaseModel):
    """Response after processing a trip event."""

    trip_id: str
    version: int = 1
    status: str
    message: str
    updated_nodes: List[TripNode] = []
    routing_tier_used: str = "light"
    from_cache: bool = False
    reroutes_remaining: Optional[int] = None
    food_disclaimer: Optional[str] = None
    schedule_warnings: List[str] = []
    ask_response: Optional[AskResponseEnvelope] = None
    booking_reflow: Optional[BookingReflow] = None  # SPEC-10 HITL reflow
    excursion_review: Optional[ExcursionReview] = None  # SPEC-42 needs_review
    import_results: Optional[List[ImportPlanItemResult]] = None  # SPEC-58 batch


class AddCandidate(BaseModel):
    """SPEC-42 empty-day Add: one server-approved catalog candidate."""

    venue_id: str
    name: str
    category: str = ""
    micro_location: Optional[str] = None
    vibe_tags: List[str] = []
    planned_start: str  # destination-local ISO-8601 with offset
    typical_dwell_minutes: int


class AddCandidatesResponse(BaseModel):
    """SPEC-42 GET /trip/{trip_id}/add_candidates (closed DTO)."""

    target_date: str
    target_slot: str
    geo_region: Optional[str] = None
    candidates: List[AddCandidate] = []
    refusal_code: Optional[
        Literal["no_catalog", "duplicate", "hours", "reachability", "occupied", "invalid_date"]
    ] = None
    refusal_copy: Optional[str] = None


class CreatePreferences(BaseModel):
    """SPEC-40: Typed preferences for guided create."""

    interest_ids: List[str] = Field(default_factory=list)

    @field_validator("interest_ids", mode="before")
    @classmethod
    def _coerce_interest_ids(cls, v):  # noqa: N805
        """Reject null, string, or object values with a clear message."""
        if v is None:
            raise ValueError("interest_ids must be a list of strings, got null")
        if not isinstance(v, list):
            raise ValueError(f"interest_ids must be a list of strings, got {type(v).__name__}")
        for idx, item in enumerate(v):
            if not isinstance(item, str):
                raise ValueError(f"interest_ids[{idx}] must be a string, got {type(item).__name__}")
        return v


class CreateTripRequest(BaseModel):
    """POST /api/v1/trip/create - Create a new trip."""

    # NOTE: user_id is derived from the auth token server-side; ignored if sent.
    user_id: Optional[str] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None  # SPEC-40: inclusive range end
    geo_region: Optional[str] = None
    segments: Optional[List[TripSegmentIn]] = None
    preferences: Optional[CreatePreferences] = None
    initial_mood: Optional[str] = "exploratory"
    party: Optional[TripPartyIn] = None  # SPEC-03: defaults to solo if absent
    command_id: Optional[str] = Field(default=None, min_length=1, max_length=128)
    # SPEC-58: create a range trip with every day empty (import target).
    start_empty: bool = False


class UserTier(BaseModel):
    """User tier information."""

    user_id: str
    tier_status: TierStatus = TierStatus.FREE
    daily_reroute_count: int = 0
    max_daily_reroutes: int = 5


# ==============================================================================
# Trip Party (SPEC-03 -- party_context stamping)
# ==============================================================================


class PartyMemberIn(BaseModel):
    """A member of the travel party (input model)."""

    role: str = Field(..., description="self|partner|child|teen|parent|friend")
    age_band: str = Field(
        ..., description="infant|toddler|child|teen|adult|senior (NEVER a birth date)"
    )
    needs: List[str] = Field(
        default_factory=list, description="nap_schedule|stroller|dietary:*|low_stamina"
    )


class TripPartyIn(BaseModel):
    """Trip party composition (input model for create-trip)."""

    party_type: str = Field(
        default="solo",
        description="solo|couple|friends|family_young_kids|family_teens|multigen|daddy_kiddo|accessibility_focused|mixed",
    )
    size: int = Field(default=1, ge=1)
    members: List[PartyMemberIn] = Field(default_factory=list)
    notes: Optional[str] = None


class TripParty(BaseModel):
    """Stored trip party (response model)."""

    party_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    trip_id: str
    party_type: str
    size: int = 1
    members: List[PartyMemberIn] = Field(default_factory=list)
    notes: Optional[str] = None


# ==============================================================================
# Venue / RAG Models
# ==============================================================================


class VenueRAG(BaseModel):
    """A venue entry with RAG metadata."""

    venue_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    description: str
    micro_location: str
    lat: float
    lng: float
    vibe_tags: List[str] = []
    audience: List[str] = []
    category: str = "experience"
    is_sponsored: bool = False
    bid_weight: float = 0.0
    opening_hours: str = "09:00-23:00"
    opening_hours_structured: Optional[Dict[str, Any]] = (
        None  # SPEC-41: weekday -> [[open, close], ...]
    )
    geo_region: Optional[str] = None
    names_local: Optional[Dict[str, Any]] = None
    landmarks_local: Optional[Dict[str, Any]] = None
    nearest_landmark: Optional[str] = None
    typical_dwell_minutes: Optional[int] = None  # SPEC-41 A2: candidate dwell
    embedding: Optional[List[float]] = None  # 1536-dim vector


class VenueSearchResult(BaseModel):
    """Result from hybrid venue search."""

    venue: VenueRAG
    similarity_score: float
    final_score: float  # After sponsored boost
    is_open_now: bool = True
    transit_minutes: Optional[int] = None
