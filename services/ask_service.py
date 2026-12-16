"""SPEC-25: Grounded trip-scoped Ask service (correction pass).

Retrieval-first query: classify -> retrieve -> template (or refuse).
Ask never persists itinerary rows. Mutations stay HITL.

This slice: NO llm.complete calls. Deterministic templates or refuse.
SPEC-14: never emit suitable_for / dietary suitability claims.
SPEC-43: question text never stored in telemetry or cache keys.
SPEC-41: prefer structured hours; flat defaults get hedge/refuse.

Status: PARTIAL -- model fallback, budget gating, circuit breaker
activation, Flutter acceptance, and offline acceptance remain deferred
in this deterministic-only slice.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Dict, List, Optional

from pydantic import BaseModel, ConfigDict

from services.geo_polygon import point_in_multipolygon
from services.opening_hours import is_valid_structured_hours as _validate_structured_hours

if TYPE_CHECKING:
    from services.reachability_provider import ReachabilityProvider

logger = logging.getLogger("ask_service")


# ---------------------------------------------------------------------------
# Closed intent set (SPEC-25 design decision 2)
# ---------------------------------------------------------------------------


class AskIntent(str, Enum):
    """Closed intent set for trip-scoped Ask."""

    PLACE_IDENTITY = "place_identity"
    OPENING_HOURS = "opening_hours"
    DISH_FACT = "dish_fact"
    TRIP_CURRENT_NEXT = "trip_current_next"
    PLAN_CHANGE = "plan_change"
    TODAY_TONIGHT = "today_tonight"
    NEARBY_OPTION = "nearby_option"
    PRACTICAL_RULE = "practical_rule"
    COMPARE = "compare"
    WHAT_NOW = "what_now"
    OUT_OF_SCOPE = "out_of_scope"


# ---------------------------------------------------------------------------
# SPEC-17 trust tier (interim -- five tiers)
# ---------------------------------------------------------------------------


class TrustTier(str, Enum):
    ASSERT = "assert"
    HEDGE = "hedge"
    ASK = "ask"
    DEFER = "defer"
    REFUSE = "refuse"


# ---------------------------------------------------------------------------
# Response envelope
# ---------------------------------------------------------------------------


class AskPath(str, Enum):
    """Named response paths (SPEC-25 remainder)."""

    GROUNDED_DETERMINISTIC = "grounded_deterministic"
    GROUNDED_MODEL_PHRASED = "grounded_model_phrased"
    CACHE_HIT = "cache_hit"
    NO_KEY = "no_key"
    RETRIEVAL_MISS = "retrieval_miss"
    BUDGET_EXHAUSTED = "budget_exhausted"
    BREAKER_OPEN = "breaker_open"
    MODEL_ERROR_FALLBACK = "model_error_fallback"
    OUT_OF_SCOPE = "out_of_scope"


@dataclass
class AskResponse:
    """Structured Ask response with trust envelope."""

    answer: str
    tier: TrustTier
    path: AskPath
    intent: AskIntent
    source_ids: List[str] = field(default_factory=list)
    source_class: str = ""
    from_cache: bool = False
    fallback_reason: str = ""
    proposal: Optional[Dict[str, Any]] = None
    food_disclaimer: Optional[str] = None
    what_now: Optional[Dict[str, Any]] = None
    added_node: Optional[Dict[str, Any]] = None


# ---------------------------------------------------------------------------
# Telemetry (SPEC-25: record without question text or secrets)
# ---------------------------------------------------------------------------


@dataclass
class AskTelemetry:
    """Cost and observability record for one Ask call."""

    intent: str = ""
    path: str = ""
    model: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    cache_status: str = "miss"
    fallback_reason: str = ""
    geo_region: str = ""
    source_ids: List[str] = field(default_factory=list)
    prompt_version: str = "v1"
    policy_version: str = "v1"
    # SPEC-43: question_text is NEVER recorded here


# ---------------------------------------------------------------------------
# Per-identity budget (SPEC-25 design decision 6)
# ---------------------------------------------------------------------------

_BUDGET_SIGNED_IN = 20
_BUDGET_ANONYMOUS = 5


class AskBudget:
    """In-memory per-identity Ask budget.

    Anonymous identities get a lower ceiling.
    Deterministic/cache answers never consume budget.
    """

    def __init__(self) -> None:
        self._counts: Dict[str, int] = {}

    def remaining(self, user_id: str, is_anonymous: bool = False) -> int:
        limit = _BUDGET_ANONYMOUS if is_anonymous else _BUDGET_SIGNED_IN
        return max(0, limit - self._counts.get(user_id, 0))

    def consume(self, user_id: str, is_anonymous: bool = False) -> bool:
        """Consume one ask. Returns True if allowed, False if exhausted."""
        if self.remaining(user_id, is_anonymous) <= 0:
            return False
        self._counts[user_id] = self._counts.get(user_id, 0) + 1
        return True

    def reset(self, user_id: str) -> None:
        self._counts.pop(user_id, None)


# ---------------------------------------------------------------------------
# Exact-match response cache (SPEC-25: semantic similarity insufficient)
# ---------------------------------------------------------------------------


# Bump when venue/dish catalog data changes to invalidate stale cache.
_CATALOG_VERSION = "2026-09-16-v1"


def _cache_key(question: str, geo_region: str, venue_id: str, catalog_version: str = "") -> str:
    """Deterministic cache key scoped to question + region + venue + catalog."""
    cv = catalog_version or _CATALOG_VERSION
    raw = f"{question.strip().lower()}|{geo_region}|{venue_id}|{cv}"
    return hashlib.sha256(raw.encode()).hexdigest()


_CACHEABLE_INTENTS = frozenset(
    {AskIntent.PLACE_IDENTITY, AskIntent.OPENING_HOURS, AskIntent.DISH_FACT}
)


class AskCache:
    """Exact-match public-fact cache.

    Never caches TRIP_CURRENT_NEXT, PLAN_CHANGE, OUT_OF_SCOPE,
    refusals, or model-phrased prose.
    """

    def __init__(self) -> None:
        self._store: Dict[str, AskResponse] = {}

    def get(self, question: str, geo_region: str, venue_id: str) -> Optional[AskResponse]:
        key = _cache_key(question, geo_region, venue_id)
        hit = self._store.get(key)
        if hit is not None:
            # Return a copy marked as cache hit
            return AskResponse(
                answer=hit.answer,
                tier=hit.tier,
                path=AskPath.CACHE_HIT,
                intent=hit.intent,
                source_ids=list(hit.source_ids),
                source_class=hit.source_class,
                from_cache=True,
                food_disclaimer=hit.food_disclaimer,
            )
        return None

    def put(
        self,
        question: str,
        geo_region: str,
        venue_id: str,
        response: AskResponse,
    ) -> None:
        """Store only if the response is safe to cache."""
        if response.intent not in _CACHEABLE_INTENTS:
            return
        if response.path != AskPath.GROUNDED_DETERMINISTIC:
            return
        key = _cache_key(question, geo_region, venue_id)
        self._store[key] = response

    def size(self) -> int:
        return len(self._store)


# ---------------------------------------------------------------------------
# Intent classifier (closed, keyword-based -- SPEC-25 DD7: cheap model)
# ---------------------------------------------------------------------------

_HOURS_KEYWORDS = {
    "open",
    "close",
    "hours",
    "timing",
    "when does",
    "opening",
    "closing",
    "what time",
    "schedule",
}
_DISH_KEYWORDS = {
    "dish",
    "food",
    "eat",
    "menu",
    "cuisine",
    "ingredient",
    "try",
    "taste",
    "recommend food",
    "street food",
    "what should i eat",
}
_DIETARY_KEYWORDS = {
    "halal",
    "vegetarian",
    "vegan",
    "allergy",
    "allergen",
    "gluten free",
    "kosher",
    "dairy free",
}
_PLACE_KEYWORDS = {
    "where is",
    "location",
    "how to get",
    "directions",
    "address",
    "what is",
    "tell me about",
    "describe",
    "information about",
    "nearby",
}
_CURRENT_NEXT_KEYWORDS = {
    "current",
    "next",
    "what's next",
    "where am i",
    "what now",
    "after this",
    "upcoming",
}
_PLAN_CHANGE_KEYWORDS = {
    # Must be a superset of all sub-classifier keywords so the main
    # classifier can reach PLAN_CHANGE for every phrase the sub-classifier
    # handles.
    "swap",
    "replace",
    "switch",
    "something else",
    "different place",
    "cancel",
    "remove",
    "delete",
    "drop",
    "skip",
    "add",
    "insert",
    "include",
    "add activity",
    "move",
    "reschedule",
    "shift",
    "earlier",
    "later",
    "push",
    "reroute",
    "change plan",
}


_TODAY_TONIGHT_KEYWORDS = {
    "today",
    "tonight",
    "this evening",
    "rest of the day",
    "remaining today",
    "what's left",
    "left today",
    "still to do",
    "this afternoon",
}
_NEARBY_OPTION_KEYWORDS = {
    "where can i",
    "nearby",
    "close by",
    "walking distance",
    "somewhere to",
    "find a",
    "work",
    "coffee",
    "wifi",
    "indoor",
    "low effort",
    "quick meal",
    "grab food",
    "lunch spot",
    "dinner spot",
    "breakfast",
}
_PRACTICAL_RULE_KEYWORDS = {
    "temple",
    "wat",
    "dress code",
    "wear",
    "etiquette",
    "tuk tuk",
    "transport",
    "how to get",
    "get around",
    "atm",
    "cash",
    "payment",
    "pay",
    "kip",
    "sim card",
    "internet",
    "connectivity",
    "book",
    "booking",
    "reserve",
    "how to book",
}
_COMPARE_KEYWORDS = {
    "compare",
    "versus",
    "vs",
    "which is better",
    "difference between",
    "which one",
    "best of",
    "options for",
    "alternatives",
    "x or y",
}

# SPEC-25 amendment 2026-11-30: ranking questions about places. Catalog venues
# carry no ratings, so these route to the catalog list with an honest caption
# and never a quality ranking. Matched as whole words (optional plural "s").
_RANKING_WORDS = (
    "best",
    "top",
    "good",
    "great",
    "nicest",
    "favourite",
    "recommend",
    "recommendation",
    "where should i",
)
# Owner decision 2026-12-06: "nearest" / "closest" get the distance answer.
_DISTANCE_WORDS = ("nearest", "closest")
_RANKING_PLACE_WORDS = (
    "food",
    "eat",
    "lunch",
    "dinner",
    "breakfast",
    "coffee",
    "quick meal",
    "restaurant",
    "cafe",
    "bar",
    "place",
    "spot",
    "beach",
    "museum",
    "market",
)
DISTANCE_NO_ANCHOR_TEXT = (
    "I can measure distance from a stop or hotel on a trip with a map location. "
    "Open a trip, then ask again."
)
# Trip Chat (in_trip): the trip has no stop or hotel with a map location.
DISTANCE_NO_ANCHOR_IN_TRIP_TEXT = (
    "I can't find a stop or hotel with a map location to measure from right now."
)
RANKING_CAPTION = "We do not rank places by quality. These are places from our list for this area:"
OUT_OF_SCOPE_COPY = (
    "I can't rank places by quality, because we don't have review data. I can "
    "list places from our catalog for a meal or a type of place, and answer "
    "questions about hours and your trip. For other topics, try a general search."
)


def _has_word(lower: str, words) -> bool:
    return any(re.search(r"\b" + re.escape(w) + r"s?\b", lower) for w in words)


def is_ranking_place_question(message: str) -> bool:
    """A ranking word AND a place word, and no COMPARE keyword (rule 2)."""
    lower = message.lower()
    if any(kw in lower for kw in _COMPARE_KEYWORDS):
        return False
    return _has_word(lower, _RANKING_WORDS) and _has_word(lower, _RANKING_PLACE_WORDS)


def is_distance_place_question(message: str) -> bool:
    """A distance word AND a place word, and no COMPARE keyword."""
    lower = message.lower()
    if any(kw in lower for kw in _COMPARE_KEYWORDS):
        return False
    return _has_word(lower, _DISTANCE_WORDS) and _has_word(lower, _RANKING_PLACE_WORDS)


# The hours keyword "close" matches only as a whole word (close, closes,
# closed), never inside "closest", "closer" or "closeness".
_CLOSE_WORD = re.compile(r"\bclose(?:s|d)?\b")


def _keyword_hit(kw: str, lower: str) -> bool:
    if kw == "close":
        return _CLOSE_WORD.search(lower) is not None
    return kw in lower


def classify_ask_intent(message: str) -> AskIntent:
    """Classify a free-text question into the closed intent set."""
    lower = message.lower()

    def _score(keywords: set) -> int:
        return sum(1 for kw in keywords if _keyword_hit(kw, lower))

    scores = {
        AskIntent.PLAN_CHANGE: _score(_PLAN_CHANGE_KEYWORDS),
        AskIntent.OPENING_HOURS: _score(_HOURS_KEYWORDS),
        AskIntent.DISH_FACT: _score(_DISH_KEYWORDS) + _score(_DIETARY_KEYWORDS),
        AskIntent.PLACE_IDENTITY: _score(_PLACE_KEYWORDS),
        AskIntent.TRIP_CURRENT_NEXT: _score(_CURRENT_NEXT_KEYWORDS),
        AskIntent.TODAY_TONIGHT: _score(_TODAY_TONIGHT_KEYWORDS),
        AskIntent.NEARBY_OPTION: _score(_NEARBY_OPTION_KEYWORDS),
        AskIntent.PRACTICAL_RULE: _score(_PRACTICAL_RULE_KEYWORDS),
        AskIntent.COMPARE: _score(_COMPARE_KEYWORDS),
    }

    best = max(scores, key=scores.get)  # type: ignore[arg-type]
    # SPEC-25 amendment: "best restaurant" lists catalog places (no ranking).
    # Amendment (b) item 7: also when only the generic place keywords
    # ("where is", "what is") scored; every other intent keeps winning.
    if (
        scores[AskIntent.COMPARE] == 0
        and is_ranking_place_question(message)
        and (scores[best] == 0 or best == AskIntent.PLACE_IDENTITY)
    ):
        return AskIntent.NEARBY_OPTION
    # Owner decision 2026-12-06: "nearest museum" / "closest market" get the
    # distance answer, under the same conditions as the ranking rule above.
    if (
        scores[AskIntent.COMPARE] == 0
        and is_distance_place_question(message)
        and (scores[best] == 0 or best == AskIntent.PLACE_IDENTITY)
    ):
        return AskIntent.NEARBY_OPTION
    if scores[best] == 0:
        return AskIntent.OUT_OF_SCOPE
    return best


def _is_dietary_question(message: str) -> bool:
    """Check if the question is specifically about dietary suitability."""
    lower = message.lower()
    return any(kw in lower for kw in _DIETARY_KEYWORDS)


# ---------------------------------------------------------------------------
# Plan-change sub-classifier (blocker 3)
# ---------------------------------------------------------------------------

_CANCEL_KEYWORDS = {"cancel", "remove", "delete", "drop"}
_ADD_KEYWORDS = {"add", "insert", "include", "add activity"}
_MOVE_KEYWORDS = {"move", "reschedule", "shift", "earlier", "later", "push"}
_SWAP_KEYWORDS = {"swap", "replace", "switch", "something else", "different place"}


def _classify_plan_change(message: str) -> Optional[str]:
    """Sub-classify a PLAN_CHANGE into an unambiguous command.

    Returns one of 'cancel_activity', 'add_activity', 'reroute',
    'swap_activity', or None when ambiguous.

    Uses word-boundary matching so 'remove' does not false-hit 'move'.
    """
    import re

    lower = message.lower()

    def _hits(keywords: set) -> int:
        total = 0
        for kw in keywords:
            if " " in kw:
                # Multi-word: plain substring
                if kw in lower:
                    total += 1
            else:
                # Single-word: word-boundary
                if re.search(r"\b" + re.escape(kw) + r"\b", lower):
                    total += 1
        return total

    scores = {
        "cancel_activity": _hits(_CANCEL_KEYWORDS),
        "add_activity": _hits(_ADD_KEYWORDS),
        "reroute": _hits(_MOVE_KEYWORDS),
        "swap_activity": _hits(_SWAP_KEYWORDS),
    }
    best = max(scores, key=scores.get)  # type: ignore[arg-type]
    if scores[best] == 0:
        return None  # no keyword hit at all
    # Ambiguous: two commands score equally
    top_score = scores[best]
    if sum(1 for v in scores.values() if v == top_score) > 1:
        return None
    return best


# ---------------------------------------------------------------------------
# Structured-hours renderer (blocker 4)
# ---------------------------------------------------------------------------

_DAY_ORDER = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

# Hours validation delegates to the canonical SPEC-41 evaluator
# (imported at module top as _validate_structured_hours).


def _render_structured_hours(structured: Dict[str, Any]) -> str:
    """Render a validated opening_hours_structured dict to human-readable text.

    Caller must validate first; this function assumes valid input.
    Example input:  {"mon": [["17:00", "23:00"]], "tue": [["17:00", "23:00"]]}
    Example output: "Mon 17:00-23:00, Tue 17:00-23:00"
    """
    parts = []
    for day in _DAY_ORDER:
        slots = structured.get(day)
        if not slots:
            continue
        slot_strs = [f"{s[0]}-{s[1]}" for s in slots]
        parts.append(f"{day.capitalize()} {', '.join(slot_strs)}")
    return ", ".join(parts) if parts else "hours not specified"


# ---------------------------------------------------------------------------
# Catalog retrieval (SPEC-14: no suitable_for, SPEC-41: structured hours)
# ---------------------------------------------------------------------------


@dataclass
class CatalogFact:
    """A single retrieved fact from the curated catalog."""

    fact_type: str  # e.g. "venue_description", "opening_hours", "dish"
    text: str
    source_id: str  # venue_id or dish_key
    source_class: str  # e.g. "curated_catalog"
    geo_region: str


def retrieve_catalog_facts(
    intent: AskIntent,
    geo_region: str,
    venue_name: Optional[str],
    question: str,
    db: Any,
    dish_glossary: Optional[Dict] = None,
) -> List[CatalogFact]:
    """Retrieve curated catalog facts for the given intent and context.

    Returns an empty list when no facts match (retrieval miss).
    Region-scoping: only returns facts matching geo_region.
    """
    facts: List[CatalogFact] = []

    if not geo_region:
        return facts  # Empty region is always a miss

    # Find the venue in the catalog by name + region
    venue = None
    if venue_name:
        venues = db.list_venues_for_region(geo_region) if geo_region else []
        for v in venues:
            if v.get("name", "").lower() == venue_name.lower():
                venue = v
                break
            # Partial match fallback
            if venue_name.lower() in v.get("name", "").lower():
                venue = v

    if intent == AskIntent.PLACE_IDENTITY and venue:
        facts.append(
            CatalogFact(
                fact_type="venue_description",
                text=(
                    f"{venue['name']} is located at {venue.get('micro_location', 'unknown location')}. "
                    f"{venue.get('description', '')}"
                ),
                source_id=venue.get("venue_id", venue["name"]),
                source_class="curated_catalog",
                geo_region=geo_region,
            )
        )

    elif intent == AskIntent.OPENING_HOURS and venue:
        structured = venue.get("opening_hours_structured")
        flat_hours = venue.get("opening_hours", "")
        _dflt = {"09:00-23:00", "09:00-22:00", "08:00-22:00"}

        if structured is not None:
            # Structured data present: use it only if SPEC-41-valid.
            # Malformed/partial structured -> RETRIEVAL_MISS (no fallback
            # to flat_hours, because flat is the legacy format for the
            # same data; the structured form is canonical).
            if _validate_structured_hours(structured):
                rendered = _render_structured_hours(structured)
                facts.append(
                    CatalogFact(
                        fact_type="opening_hours",
                        text=(
                            f"{venue['name']} hours: {rendered}. "
                            "These are catalog hours and may not reflect "
                            "holidays or temporary closures -- verify locally."
                        ),
                        source_id=venue.get("venue_id", venue["name"]),
                        source_class="curated_catalog",
                        geo_region=geo_region,
                    )
                )
            # else: malformed structured -> facts stays empty -> miss
        elif flat_hours and flat_hours not in _dflt:
            facts.append(
                CatalogFact(
                    fact_type="opening_hours",
                    text=(
                        f"{venue['name']} recorded hours: {flat_hours}. "
                        "These are catalog hours and may not reflect "
                        "holidays or temporary closures -- verify locally."
                    ),
                    source_id=venue.get("venue_id", venue["name"]),
                    source_class="curated_catalog",
                    geo_region=geo_region,
                )
            )

    elif intent == AskIntent.DISH_FACT:
        # Search dish glossary by region
        if dish_glossary and dish_glossary.get("dishes"):
            region_key = dish_glossary.get("geo_region", dish_glossary.get("region", ""))
            # Only return dishes if glossary region matches trip region
            if _region_matches(region_key, geo_region):
                lower_q = question.lower()
                for dish in dish_glossary["dishes"]:
                    name_en = dish.get("name_en", "").lower()
                    name_roman = dish.get("name_roman", "").lower()
                    if (
                        name_en in lower_q
                        or name_roman in lower_q
                        or (
                            # Broad food question -- return top matches
                            any(
                                kw in lower_q
                                for kw in ["food", "eat", "dish", "try", "street food"]
                            )
                        )
                    ):
                        desc = dish.get("description", "")
                        contains = dish.get("contains", [])
                        # SPEC-14: NEVER include suitable_for
                        text_parts = [f"{dish.get('name_en', '')}: {desc}"]
                        if contains:
                            text_parts.append(f"Contains: {', '.join(contains)}")
                        facts.append(
                            CatalogFact(
                                fact_type="dish",
                                text=". ".join(text_parts),
                                source_id=dish.get("dish_key", dish.get("name_en", "unknown")),
                                source_class="curated_catalog",
                                geo_region=geo_region,
                            )
                        )
                        if len(facts) >= 3:
                            break

    elif intent == AskIntent.PLACE_IDENTITY and not venue:
        # No venue found -- retrieval miss
        pass

    return facts


def _region_matches(glossary_region: str, trip_region: str) -> bool:
    """Check if a glossary region matches the trip region.

    The glossary uses 'laos', the trip uses 'vientiane_laos' etc.
    """
    if not glossary_region or not trip_region:
        return False
    if glossary_region == trip_region:
        return True
    return glossary_region in trip_region.split("_")


# ---------------------------------------------------------------------------
# Deterministic answer templates (SPEC-25: templates first)
# ---------------------------------------------------------------------------


def format_deterministic_answer(
    intent: AskIntent,
    facts: List[CatalogFact],
    venue_name: Optional[str] = None,
    next_venue_name: Optional[str] = None,
    current_node_summary: Optional[str] = None,
    next_node_summary: Optional[str] = None,
) -> Optional[str]:
    """Format a deterministic answer from retrieved facts.

    Returns None if facts are insufficient for a complete answer.
    """
    if not facts and intent != AskIntent.TRIP_CURRENT_NEXT:
        return None

    if intent == AskIntent.PLACE_IDENTITY:
        return facts[0].text

    if intent == AskIntent.OPENING_HOURS:
        return facts[0].text

    if intent == AskIntent.DISH_FACT:
        lines = [f.text for f in facts]
        return "\n".join(lines)

    if intent == AskIntent.TRIP_CURRENT_NEXT:
        parts = []
        if current_node_summary:
            parts.append(f"Current: {current_node_summary}")
        if next_node_summary:
            parts.append(f"Next: {next_node_summary}")
        if parts:
            return "\n".join(parts)
        return None

    return None


# ---------------------------------------------------------------------------
# Dish glossary loader (per-request, exact region match)
# ---------------------------------------------------------------------------


def load_dish_glossary(geo_region: str) -> Optional[Dict]:
    """Load the dish glossary for the given region."""
    if not geo_region:
        return None
    data_dir = Path(__file__).resolve().parent.parent / "data"
    exact = data_dir / f"{geo_region}_dish_glossary.json"
    if exact.exists():
        with open(exact) as f:
            return json.load(f)
    for candidate in sorted(data_dir.glob("*_dish_glossary.json")):
        with open(candidate) as f:
            glossary = json.load(f)
        region_key = glossary.get("geo_region", glossary.get("region", ""))
        if _region_matches(region_key, geo_region):
            return glossary
    return None


# ---------------------------------------------------------------------------
# Practical rules loader (SPEC-25 Phase B)
# ---------------------------------------------------------------------------


def load_practical_rules() -> list:
    """Load the practical rules catalog."""
    rules_path = Path(__file__).resolve().parent.parent / "data" / "practical_rules.json"
    if not rules_path.exists():
        return []
    with open(rules_path) as f:
        data = json.load(f)
    return data.get("rules", [])


def retrieve_practical_rule(question: str, geo_region: str) -> Optional[CatalogFact]:
    """Retrieve a matching practical rule for the question and region."""
    rules = load_practical_rules()
    if not rules:
        return None
    lower = question.lower()
    best = None
    best_score = 0
    for rule in rules:
        if geo_region not in rule.get("geo_regions", []):
            continue
        score = sum(1 for kw in rule.get("keywords", []) if kw in lower)
        if score > best_score:
            best_score = score
            best = rule
    if best is None:
        return None
    return CatalogFact(
        fact_type="practical_rule",
        text=best["text"],
        source_id=best["source_id"],
        source_class=best.get("source_class", "curated_static"),
        geo_region=geo_region,
    )


# ---------------------------------------------------------------------------
# NEARBY_OPTION retrieval (SPEC-25 Phase B)
# ---------------------------------------------------------------------------

_NEARBY_CATEGORY_MAP = {
    "coffee": ["cafe"],
    "work": ["cafe"],
    "wifi": ["cafe"],
    "food": ["restaurant", "street_food"],
    "eat": ["restaurant", "street_food"],
    "lunch": ["restaurant", "street_food"],
    "dinner": ["restaurant", "street_food"],
    "breakfast": ["cafe", "restaurant"],
    "quick meal": ["street_food", "restaurant"],
    "grab food": ["street_food", "restaurant"],
    "indoor": ["cafe", "museum", "massage_spa"],
    "low effort": ["cafe", "massage_spa"],
    # Amendment (b) item 8: catalog categories that exist today. Matched as
    # whole words (optional plural "s"), so "barbecue" is not a bar.
    "museum": ["museum", "gallery"],
    "bar": ["bar"],
    "market": ["market"],
}
_WHOLE_WORD_CATEGORY_KEYS = frozenset({"museum", "bar", "market"})
# Amendment (b) item 9: place words with no catalog category (no fallback).
_PLACE_WORDS_WITHOUT_CATEGORY = ("beach",)


def _category_key_hits(keyword: str, lower: str) -> bool:
    if keyword in _WHOLE_WORD_CATEGORY_KEYS:
        return _has_word(lower, (keyword,))
    return keyword in lower


def _nearby_target_categories(lower: str) -> set:
    target_cats: set[str] = set()
    for keyword, cats in _NEARBY_CATEGORY_MAP.items():
        if _category_key_hits(keyword, lower):
            target_cats.update(cats)
    return target_cats or {"cafe", "restaurant"}


def ranking_place_has_no_category(message: str) -> bool:
    """Item 9: every place word in a ranking question lacks a catalog category."""
    lower = message.lower()
    hits = [w for w in _RANKING_PLACE_WORDS if _has_word(lower, (w,))]
    return bool(hits) and all(w in _PLACE_WORDS_WITHOUT_CATEGORY for w in hits)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line (great-circle) distance in km. Pure; no network."""
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def _nearby_fact(v: dict, geo_region: str) -> CatalogFact:
    name = v.get("name", "")
    cat = v.get("category", "")
    desc = v.get("description", "")
    micro = v.get("micro_location", "")
    return CatalogFact(
        fact_type="nearby_option",
        text=f"{name} ({cat}) -- {micro}. {desc[:120]}",
        source_id=v.get("venue_id", name),
        source_class="curated_catalog",
        geo_region=geo_region,
    )


def _finite_coords(v: dict):
    try:
        lat, lng = float(v.get("lat")), float(v.get("lng"))
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lat) and math.isfinite(lng)):
        return None
    return lat, lng


def nearest_nearby_options(question: str, geo_region: str, db: Any, lat: float, lng: float):
    """Amendment (b): category venues sorted by distance from an anchor.

    Venues without coordinates are skipped. Returns up to 3 (fact, km) pairs.
    The anchor is used for this computation only; it is never stored.
    """
    if not geo_region or db is None:
        return []
    cats = _nearby_target_categories(question.lower())
    scored = []
    for index, v in enumerate(db.list_venues_for_region(geo_region)):
        if v.get("category", "") not in cats:
            continue
        coords = _finite_coords(v)
        if coords is None:
            continue
        scored.append((haversine_km(lat, lng, coords[0], coords[1]), index, v))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [(_nearby_fact(v, geo_region), km) for km, _index, v in scored[:3]]


def retrieve_nearby_options(
    question: str,
    geo_region: str,
    db: Any,
) -> list[CatalogFact]:
    """Retrieve nearby catalog venues matching the question category."""
    if not geo_region or db is None:
        return []
    target_cats = _nearby_target_categories(question.lower())

    venues = db.list_venues_for_region(geo_region)
    facts = []
    for v in venues:
        if v.get("category", "") not in target_cats:
            continue
        facts.append(_nearby_fact(v, geo_region))
        if len(facts) >= 3:
            break
    return facts


# ---------------------------------------------------------------------------
# COMPARE retrieval (SPEC-25 Phase B)
# ---------------------------------------------------------------------------


def retrieve_compare_options(
    question: str,
    geo_region: str,
    db: Any,
) -> list[CatalogFact]:
    """Retrieve at most 3 catalog venues for comparison."""
    if not geo_region or db is None:
        return []
    lower = question.lower()
    venues = db.list_venues_for_region(geo_region)
    matches = []
    for v in venues:
        name = v.get("name", "").lower()
        if name and name in lower:
            matches.append(v)
    if not matches:
        # Broad match: pick venues from the same category as hint words
        target_cats: set[str] = set()
        for keyword, cats in _NEARBY_CATEGORY_MAP.items():
            if keyword in lower:
                target_cats.update(cats)
        if target_cats:
            for v in venues:
                if v.get("category", "") in target_cats:
                    matches.append(v)
                    if len(matches) >= 3:
                        break

    facts = []
    for v in matches[:3]:
        name = v.get("name", "")
        desc = v.get("description", "")
        micro = v.get("micro_location", "")
        facts.append(
            CatalogFact(
                fact_type="compare_option",
                text=f"{name} -- {micro}. {desc[:120]}",
                source_id=v.get("venue_id", name),
                source_class="curated_catalog",
                geo_region=geo_region,
            )
        )
    return facts


# ---------------------------------------------------------------------------
# TODAY_TONIGHT: filter trip nodes to today's remaining (SPEC-25 Phase B)
# ---------------------------------------------------------------------------


def format_today_tonight(
    trip_nodes: list,
    now_utc: Any,
    geo_region: str,
) -> Optional[tuple[str, list[str]]]:
    """Format remaining stops today/this evening.

    Returns (answer_text, source_ids) or None if no remaining nodes today.
    Uses destination-local date comparison.
    """
    if not trip_nodes:
        return None

    from services.destination_tz import to_destination_local

    remaining = []
    for node in trip_nodes:
        start = node.get("scheduled_start") or node.get("scheduledStart")
        if start is None:
            continue
        if hasattr(start, "timestamp"):
            node_time = start
        else:
            from datetime import datetime as _dt

            try:
                node_time = _dt.fromisoformat(str(start).replace("Z", "+00:00"))
            except (ValueError, TypeError):
                continue

        # Check destination-local date is today
        node_region = node.get("geo_region") or geo_region
        node_local = to_destination_local(node_time, node_region)
        now_local = to_destination_local(now_utc, node_region)

        if node_local.date() != now_local.date():
            continue

        # Only remaining (not ended)
        duration = node.get("duration_minutes") or node.get("durationMinutes") or 60
        end = node_time + __import__("datetime").timedelta(minutes=duration)
        if now_utc >= end:
            continue

        status = node.get("status", "pending")
        if status in ("completed", "skipped"):
            continue

        remaining.append(node)

    if not remaining:
        return None

    lines = []
    source_ids = []
    for n in remaining:
        name = n.get("venue_name") or n.get("venueName") or "Unknown"
        start = n.get("scheduled_start") or n.get("scheduledStart")
        start_str = ""
        if hasattr(start, "strftime"):
            start_str = f" at {start.strftime('%H:%M')}"
        lines.append(f"- {name}{start_str}")
        sid = n.get("venue_id") or n.get("venueId") or name
        source_ids.append(sid)

    answer = "Remaining today:\n" + "\n".join(lines)
    return answer, source_ids


# ---------------------------------------------------------------------------
# Core Ask handler (no llm.complete this slice)
# ---------------------------------------------------------------------------

try:
    from config.disclaimers import FOOD_DISCLAIMER as _FOOD_DISCLAIMER
except ImportError:
    _FOOD_DISCLAIMER = "Confirm ingredients with the venue."


# ---------------------------------------------------------------------------
# Module-level singletons (survive across HTTP requests -- blocker 1)
# ---------------------------------------------------------------------------

_shared_cache = AskCache()
_shared_budget = AskBudget()


def reset_ask_budget(user_id: str) -> None:
    """SPEC-43 Gap 4: forget one identity's Ask budget count (erase)."""
    _shared_budget.reset(user_id)


# ---------------------------------------------------------------------------
# SPEC-46 What Now -- closed request context and deterministic handler
# ---------------------------------------------------------------------------

_WHAT_NOW_INTENT_MAP: Dict[str, set] = {
    "quiet": {"temple", "viewpoint", "nature", "walking_area", "museum"},
    "food": {"restaurant", "street_food", "cafe"},
    "indoors": {"museum", "cafe", "restaurant", "massage_spa"},
    "culture": {"temple", "museum"},
    "anything": set(),
}

_WALKING_CAPS: Dict[str, int] = {"short": 15, "normal": 25, "longer": 45}
# Reverse walking isochrone bands for the next-booking check (minutes).
_BOOKING_RETURN_BANDS = (15, 30, 45, 60, 90, 120)
_ENERGY_DWELL_CAPS: Dict[str, int] = {"low": 60, "normal": 120, "high": 180}


class WhatNowRequest(BaseModel):
    """Validated What Now request context (Pydantic)."""

    model_config = ConfigDict(extra="ignore")

    mode: str = "what_now"
    available_minutes: int
    energy: str = "normal"
    walking: str = "normal"
    intent: str = "anything"
    context_node_id: Optional[str] = None

    ALLOWED_MINUTES: ClassVar = {45, 90, 120}
    ALLOWED_ENERGY: ClassVar = {"low", "normal", "high"}
    ALLOWED_WALKING: ClassVar = {"short", "normal", "longer"}
    ALLOWED_INTENT: ClassVar = {"quiet", "food", "indoors", "culture", "anything"}

    def model_post_init(self, __context: Any) -> None:
        if self.available_minutes not in self.ALLOWED_MINUTES:
            raise ValueError(
                f"available_minutes must be one of {sorted(self.ALLOWED_MINUTES)}, "
                f"got {self.available_minutes}"
            )
        if self.energy not in self.ALLOWED_ENERGY:
            raise ValueError(
                f"energy must be one of {sorted(self.ALLOWED_ENERGY)}, got {self.energy!r}"
            )
        if self.walking not in self.ALLOWED_WALKING:
            raise ValueError(
                f"walking must be one of {sorted(self.ALLOWED_WALKING)}, got {self.walking!r}"
            )
        if self.intent not in self.ALLOWED_INTENT:
            raise ValueError(
                f"intent must be one of {sorted(self.ALLOWED_INTENT)}, got {self.intent!r}"
            )


def _resolve_what_now_context(
    request: WhatNowRequest,
    trip_nodes: List[Dict[str, Any]],
    now_utc,
    geo_region: str,
) -> Optional[Dict[str, Any]]:
    """Resolve context node and location source for What Now."""
    from datetime import timedelta

    from services.destination_tz import to_destination_local

    if request.context_node_id:
        for n in trip_nodes:
            if n.get("node_id") == request.context_node_id:
                node_region = n.get("geo_region") or geo_region
                if node_region:
                    return {
                        "node": n,
                        "location_source": "trip_position",
                        "context_label": "Using your trip position",
                        "geo_region": node_region,
                    }
                return None
        return None

    local_now = to_destination_local(now_utc, geo_region)
    best_node = None
    best_distance = None
    for n in trip_nodes:
        start_raw = n.get("scheduled_start")
        if not start_raw:
            continue
        if isinstance(start_raw, str):
            from datetime import datetime as _dt

            try:
                start = _dt.fromisoformat(start_raw.replace("Z", "+00:00"))
            except (ValueError, TypeError):
                continue
        else:
            start = start_raw
        node_region = n.get("geo_region") or geo_region
        node_local = to_destination_local(start, node_region)
        dur = n.get("duration_minutes", 90)
        end_local = node_local + timedelta(minutes=dur)
        if node_local <= local_now < end_local:
            return {
                "node": n,
                "location_source": "trip_position",
                "context_label": "Using your trip position",
                "geo_region": node_region,
            }
        dist = abs((node_local - local_now).total_seconds())
        if best_distance is None or dist < best_distance:
            best_distance = dist
            best_node = n
    if best_node:
        node_region = best_node.get("geo_region") or geo_region
        return {
            "node": best_node,
            "location_source": "trip_position",
            "context_label": "Using your trip position",
            "geo_region": node_region,
        }

    if geo_region:
        from config.regions import REGIONS

        region = REGIONS.get(geo_region)
        display = region.display_name if region else geo_region
        return {
            "node": None,
            "location_source": "region_anchor",
            "context_label": f"Browsing in {display}",
            "geo_region": geo_region,
        }
    return None


def _compute_walking_minutes(
    context_node: Optional[Dict[str, Any]], candidate: Dict[str, Any]
) -> Optional[int]:
    if context_node is None:
        return None
    from services.transit import walking_minutes as _walking

    try:
        return _walking(
            context_node.get("lat"),
            context_node.get("lng"),
            candidate.get("lat"),
            candidate.get("lng"),
        )
    except (ValueError, TypeError):
        return None


def _candidate_reason_codes(
    candidate: Dict[str, Any],
    request: "WhatNowRequest",
    context_node: Optional[Dict[str, Any]],
    walk_min: Optional[int],
    hours_ok: bool,
    has_next_booking: bool,
    trip_vibe_tags: set,
) -> List[str]:
    codes: List[str] = []
    dwell = candidate.get("typical_dwell_minutes")
    walk_known = walk_min is not None
    if dwell is not None and walk_known:
        total = dwell + walk_min
        if total <= request.available_minutes:
            codes.append("fits_available_window")
    if hours_ok:
        codes.append("open_for_planned_time")
    if has_next_booking and walk_known:
        codes.append("keeps_next_booking_reachable")
    cat = candidate.get("category", "")
    intent_cats = _WHAT_NOW_INTENT_MAP.get(request.intent, set())
    if intent_cats and cat in intent_cats:
        codes.append("matches_requested_type")
    cand_vibes = set(candidate.get("vibe_tags") or [])
    if trip_vibe_tags and cand_vibes & trip_vibe_tags:
        codes.append("matches_trip_interest")
    if context_node and candidate.get("micro_location"):
        ctx_micro = context_node.get("micro_location", "")
        if ctx_micro and ctx_micro == candidate.get("micro_location"):
            codes.append("same_neighbourhood")
    if walk_min is not None and walk_min <= 15:
        codes.append("short_walk_from_context")
    if dwell is not None and dwell <= 45:
        codes.append("lower_typical_dwell")
    indoor = candidate.get("indoor_outdoor", "")
    has_ac = candidate.get("has_aircon", False)
    if indoor in ("indoor", "mixed") or has_ac:
        codes.append("indoor_option")
    return codes


def _candidate_unknown_fields(
    candidate: Dict[str, Any], walk_min: Optional[int], hours_ok
) -> List[str]:
    unknowns: List[str] = []
    if candidate.get("typical_dwell_minutes") is None:
        unknowns.append("typical_dwell")
    if walk_min is None:
        unknowns.append("walking_time")
    if hours_ok is None:
        unknowns.append("opening_hours")
    unknowns.extend(["price", "live_crowds", "traffic"])
    return unknowns


def _find_next_locked_non_hotel(
    trip_nodes: List[Dict[str, Any]], now_utc
) -> Optional[Dict[str, Any]]:
    """Find the next future locked non-hotel booking."""
    from datetime import datetime as _dt

    from services.booking_constraints import _ensure_aware

    best = None
    best_start = None
    for n in trip_nodes:
        if not n.get("is_locked"):
            continue
        if n.get("node_kind") != "booking":
            continue
        if n.get("booking_type") == "hotel":
            continue
        raw = n.get("scheduled_start")
        if not raw:
            continue
        if isinstance(raw, str):
            try:
                start = _dt.fromisoformat(raw.replace("Z", "+00:00"))
            except (ValueError, TypeError):
                continue
        else:
            start = raw
        start = _ensure_aware(start)
        aware_now = _ensure_aware(now_utc)
        if start <= aware_now:
            continue
        if best_start is None or start < best_start:
            best = n
            best_start = start
    return best


def _violates_next_booking(
    now_utc,
    dwell_minutes: int,
    walk_to_candidate: Optional[int],
    candidate: Dict[str, Any],
    booking: Dict[str, Any],
    geo_region: str,
) -> bool:
    """True when candidate cannot finish and walk to the lock before it starts.

    Delegates to the shared ``fits_next_lock`` in booking_constraints which
    handles same-region, same local day, hotel skip, flight cutoff,
    and coord + walking arrival -- identical to pack_day.
    """
    from datetime import datetime as _dt
    from datetime import timedelta

    from services.booking_constraints import _ensure_aware, fits_next_lock

    # Build a lightweight TripNode-like object for the lock
    raw = booking.get("scheduled_start")
    if isinstance(raw, str):
        booking_start = _dt.fromisoformat(raw.replace("Z", "+00:00"))
    else:
        booking_start = raw
    booking_start = _ensure_aware(booking_start)

    aware_now = _ensure_aware(now_utc)
    activity_start = aware_now + timedelta(minutes=walk_to_candidate or 0)

    # Synthesise a minimal object with the fields fits_next_lock reads
    class _LockProxy:
        def __init__(self, b):
            self.scheduled_start = booking_start
            self.lat = b.get("lat")
            self.lng = b.get("lng")
            self.node_kind = b.get("node_kind", "booking")
            self.booking_type = b.get("booking_type", "")
            self.geo_region = b.get("geo_region")

    lock_proxy = _LockProxy(booking)
    return not fits_next_lock(candidate, activity_start, dwell_minutes, lock_proxy, geo_region)


def _violates_hotel_boundary(
    venue: Dict[str, Any],
    now_utc,
    dwell_minutes: int,
    walk_min: Optional[int],
    trip_nodes: List[Dict[str, Any]],
    geo_region: str,
) -> bool:
    """True when candidate would breach hotel evening return."""
    import math
    from datetime import timedelta

    from services.booking_constraints import (
        _ensure_aware,
        _local_date_of,
        find_covering_hotel,
        hotel_evening_wall,
    )
    from services.transit import walking_minutes as _walking

    aware_now = _ensure_aware(now_utc)
    local_date = _local_date_of(aware_now, geo_region)

    from models.schemas import TripNode

    node_objs = []
    for n in trip_nodes:
        try:
            node_objs.append(TripNode(**{k: v for k, v in n.items() if k in TripNode.model_fields}))
        except Exception:
            continue

    hotel = find_covering_hotel(node_objs, geo_region, local_date)
    if hotel is None:
        return False

    wall = hotel_evening_wall(hotel, geo_region, local_date)
    activity_start = aware_now + timedelta(minutes=walk_min or 0)
    activity_end = activity_start + timedelta(minutes=dwell_minutes)

    hotel_has_coords = (
        hotel.lat is not None
        and hotel.lng is not None
        and math.isfinite(hotel.lat)
        and math.isfinite(hotel.lng)
    )
    venue_has_coords = venue.get("lat") is not None and venue.get("lng") is not None
    if hotel_has_coords and venue_has_coords:
        try:
            walk_back = _walking(venue.get("lat"), venue.get("lng"), hotel.lat, hotel.lng)
            if activity_end + timedelta(minutes=walk_back) > wall:
                return True
        except (ValueError, TypeError):
            pass
    elif hotel_has_coords:
        return True

    return False


def _booking_return_band(
    booking: Optional[Dict[str, Any]], now_utc, geo_region: str
) -> Optional[int]:
    """Band (minutes) for the reverse isochrone around [booking], or None.

    Pure applicability rule shared by fetch_booking_return_reachability and
    handle_what_now so they cannot drift. None when there is no booking, it
    is a flight (flights use the 150-minute cutoff), it is in another region,
    it is on another destination-local day, it has no finite coordinates, or
    the gap (minutes to its start, rounded up) is under 1 or over 120. The
    band rounds UP so a candidate outside the area provably misses the
    booking.
    """
    import math
    from datetime import datetime as _dt

    from services.booking_constraints import _ensure_aware, _local_date_of

    if booking is None:
        return None
    if booking.get("booking_type") == "flight":
        return None
    region = booking.get("geo_region")
    if region and region != geo_region:
        return None
    try:
        lat_f, lng_f = float(booking.get("lat")), float(booking.get("lng"))
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lat_f) and math.isfinite(lng_f)):
        return None
    raw = booking.get("scheduled_start")
    if isinstance(raw, str):
        try:
            start = _dt.fromisoformat(raw.replace("Z", "+00:00"))
        except (ValueError, TypeError):
            return None
    elif raw is None:
        return None
    else:
        start = raw
    start = _ensure_aware(start)
    now = _ensure_aware(now_utc)
    if _local_date_of(start, geo_region) != _local_date_of(now, geo_region):
        return None
    gap = math.ceil((start - now).total_seconds() / 60.0)
    if gap < 1 or gap > _BOOKING_RETURN_BANDS[-1]:
        return None
    return next(band for band in _BOOKING_RETURN_BANDS if band >= gap)


async def fetch_booking_return_reachability(
    trip_nodes: List[Dict[str, Any]],
    now_utc,
    geo_region: str,
    provider: Optional["ReachabilityProvider"],
    identity: object,
) -> Optional[tuple]:
    """Reverse walking area around the next locked non-hotel booking.

    Returns (booking_node_id, band_minutes, polygons) or None. Origin is the
    booking node's own lat/lng from trip_nodes, never preferences or device
    fields. No provider call unless _booking_return_band applies. Any
    provider failure returns None so What Now keeps the Haversine check.
    """
    if provider is None:
        return None
    booking = _find_next_locked_non_hotel(trip_nodes, now_utc)
    band = _booking_return_band(booking, now_utc, geo_region)
    if band is None:
        return None
    lat_f, lng_f = float(booking["lat"]), float(booking["lng"])
    try:
        result = await provider.walk_isochrone_to(lat_f, lng_f, band, identity)
    except Exception:  # ReachabilityError or anything else: never fail What Now
        return None
    return (booking.get("node_id"), band, result.polygons)


async def fetch_what_now_reachability(
    request: WhatNowRequest,
    trip_nodes: List[Dict[str, Any]],
    now_utc,
    geo_region: str,
    provider: Optional["ReachabilityProvider"],
    identity: object,
) -> Optional[tuple]:
    """Optional network walking area for What Now (decision NETWORK_REACHABILITY).

    Origin is the resolved context trip node's lat/lng (the node Haversine
    uses), never preferences or device fields. Returns None, without a
    provider call, when there is no provider, the context is a region anchor
    or unresolved, or the node has no finite coordinates. Any provider failure
    returns None so What Now falls back to Haversine only.
    """
    import math

    if provider is None:
        return None
    ctx = _resolve_what_now_context(request, trip_nodes, now_utc, geo_region)
    if ctx is None or ctx.get("location_source") != "trip_position":
        return None
    node = ctx.get("node") or {}
    lat, lng = node.get("lat"), node.get("lng")
    try:
        lat_f, lng_f = float(lat), float(lng)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lat_f) and math.isfinite(lng_f)):
        return None
    minutes = _WALKING_CAPS[request.walking]
    try:
        result = await provider.walk_isochrone(lat_f, lng_f, minutes, identity)
    except Exception:  # ReachabilityError or anything else: never fail What Now
        return None
    return result.polygons


def handle_what_now(
    request: "WhatNowRequest",
    trip_nodes: List[Dict[str, Any]],
    now_utc,
    geo_region: str,
    db: Any,
    *,
    reach_polygons: Optional[tuple] = None,
    booking_reach: Optional[tuple] = None,
) -> "AskResponse":
    """Deterministic What Now handler. No LLM calls."""
    from datetime import timedelta

    from services.destination_tz import to_destination_local

    ctx = _resolve_what_now_context(request, trip_nodes, now_utc, geo_region)
    if ctx is None:
        return AskResponse(
            answer="I could not determine your current location from the trip.",
            tier=TrustTier.REFUSE,
            path=AskPath.RETRIEVAL_MISS,
            intent=AskIntent.WHAT_NOW,
        )

    context_node = ctx["node"]
    location_source = ctx["location_source"]
    context_label = ctx["context_label"]
    resolved_region = ctx["geo_region"]

    all_venues = db.list_venues_for_region(resolved_region) if db else []
    itinerary_ids = set()
    itinerary_names = set()
    trip_vibe_tags: set = set()
    for n in trip_nodes:
        vid = n.get("venue_id")
        if vid:
            itinerary_ids.add(vid)
        vname = n.get("venue_name", "")
        if vname:
            itinerary_names.add(vname.lower())
        trip_vibe_tags.update(n.get("vibe_tags") or [])

    ctx_name = (context_node.get("venue_name", "") if context_node else "").lower()
    ctx_vid = (context_node.get("venue_id") or "") if context_node else ""

    local_now = to_destination_local(now_utc, resolved_region)
    next_locked_booking = _find_next_locked_non_hotel(trip_nodes, now_utc)

    intent_cats = _WHAT_NOW_INTENT_MAP.get(request.intent, set())
    walking_cap = _WALKING_CAPS.get(request.walking, 25)
    energy_dwell_cap = _ENERGY_DWELL_CAPS.get(request.energy, 120)
    candidates = []

    for venue in all_venues:
        cat = venue.get("category", "")
        name = venue.get("name", "")
        raw_vid = venue.get("venue_id")
        if not raw_vid or not isinstance(raw_vid, str) or not raw_vid.strip():
            continue
        venue_id = raw_vid.strip()
        if cat in ("hospital", "pharmacy", "transport_hub"):
            continue
        if not name.strip():
            continue
        if venue_id in itinerary_ids or name.lower() in itinerary_names:
            continue
        if ctx_name and name.lower() == ctx_name:
            continue
        if ctx_vid and venue_id == ctx_vid:
            continue
        if intent_cats and cat not in intent_cats:
            continue

        walk_min = None
        if location_source == "trip_position" and context_node:
            walk_min = _compute_walking_minutes(context_node, venue)
        if walk_min is not None and walk_min > walking_cap:
            continue
        # Network enrichment only removes candidates Haversine keeps.
        if reach_polygons is not None and location_source == "trip_position":
            v_lat, v_lng = venue.get("lat"), venue.get("lng")
            if v_lat is not None and v_lng is not None:
                if not point_in_multipolygon(v_lng, v_lat, reach_polygons):
                    continue

        dwell = venue.get("typical_dwell_minutes")
        if dwell is not None and dwell > energy_dwell_cap:
            continue
        if dwell is not None and (dwell + (walk_min or 0)) > request.available_minutes:
            continue

        hours_struct = venue.get("opening_hours_structured")
        if hours_struct is None and isinstance(venue.get("opening_hours"), dict):
            hours_struct = venue.get("opening_hours")
        hours_ok = None
        if hours_struct is not None:
            from services.opening_hours import HoursResult, hours_for_slot

            proposed_utc = now_utc + timedelta(minutes=walk_min or 0)
            try:
                result = hours_for_slot(hours_struct, proposed_utc, dwell or 60, resolved_region)
                if result == HoursResult.CLOSED:
                    continue
                hours_ok = result == HoursResult.FITS
            except (ValueError, TypeError):
                pass

        has_next_booking = False
        if next_locked_booking is not None:
            if _violates_next_booking(
                now_utc,
                dwell or 60,
                walk_min,
                venue,
                next_locked_booking,
                resolved_region,
            ):
                continue
            # Reverse isochrone only removes candidates Haversine keeps.
            if booking_reach is not None and booking_reach[0] == next_locked_booking.get("node_id"):
                v_lat, v_lng = venue.get("lat"), venue.get("lng")
                if v_lat is not None and v_lng is not None:
                    if not point_in_multipolygon(v_lng, v_lat, booking_reach[2]):
                        continue
            has_next_booking = True

        # Hotel return boundary (SPEC-10)
        if _violates_hotel_boundary(
            venue, now_utc, dwell or 60, walk_min, trip_nodes, resolved_region
        ):
            continue

        reason_codes = _candidate_reason_codes(
            venue,
            request,
            context_node,
            walk_min,
            hours_ok or False,
            has_next_booking,
            trip_vibe_tags,
        )
        unknown_fields = _candidate_unknown_fields(venue, walk_min, hours_ok)
        proposed_start_local = local_now + timedelta(minutes=walk_min or 0)

        candidates.append(
            {
                "candidate_id": f"what_now:{venue_id}",
                "venue_id": venue_id,
                "name": name,
                "micro_location_display": venue.get("micro_location", ""),
                "category": cat,
                "typical_dwell_minutes": dwell,
                "scheduled_start": proposed_start_local.isoformat(),
                "reason_codes": reason_codes,
                "unknown_fields": unknown_fields,
                "_rc": len(reason_codes),
                "_dw": dwell or 999,
                "_wk": walk_min if walk_min is not None else 999,
                "_nm": name.lower(),
            }
        )

    candidates.sort(key=lambda c: (-c["_rc"], c["_dw"], c["_wk"], c["_nm"]))
    result_candidates = [
        {k: v for k, v in c.items() if not k.startswith("_")} for c in candidates[:5]
    ]

    if not result_candidates:
        return AskResponse(
            answer=(
                f"No feasible options found for {request.available_minutes} minutes "
                "with your current filters. Try a longer window or different activity type."
            ),
            tier=TrustTier.REFUSE,
            path=AskPath.RETRIEVAL_MISS,
            intent=AskIntent.WHAT_NOW,
        )

    if location_source == "region_anchor":
        reachability_source = "not_applicable"
    elif reach_polygons is not None:
        reachability_source = "network_isochrone"
    else:
        reachability_source = "haversine_estimate"
    if booking_reach is not None:
        booking_reachability_source = "network_isochrone"
    elif _booking_return_band(next_locked_booking, now_utc, geo_region) is not None:
        booking_reachability_source = "haversine_estimate"
    else:
        booking_reachability_source = "not_applicable"
    what_now_result = {
        "location_source": location_source,
        "context_label": context_label,
        "candidates": result_candidates,
        "reachability_source": reachability_source,
        "booking_reachability_source": booking_reachability_source,
    }
    count = len(result_candidates)
    names_str = ", ".join(c["name"] for c in result_candidates[:3])
    suffix = f" and {count - 3} more" if count > 3 else ""
    if location_source == "region_anchor":
        answer = f"Found {count} option{'s' if count != 1 else ''}: {names_str}{suffix}."
    else:
        answer = (
            f"Found {count} option{'s' if count != 1 else ''} within reach: {names_str}{suffix}."
        )
    return AskResponse(
        answer=answer,
        tier=TrustTier.HEDGE,
        path=AskPath.GROUNDED_DETERMINISTIC,
        intent=AskIntent.WHAT_NOW,
        source_ids=[c["venue_id"] for c in result_candidates],
        source_class="curated_catalog",
        what_now=what_now_result,
    )


def handle_ask_to_add(
    preferences: dict,
    trip_nodes: list,
    now_utc,
    geo_region: str,
    db,
) -> "AskResponse":
    """Typed Ask-to-Add: confirm one What Now candidate onto the trip.

    Returns an AskResponse with the new node in ``added_node`` on success,
    or a typed refusal on any failed predicate. Zero LLM calls.
    """
    from datetime import datetime as _dt
    from datetime import timedelta, timezone as _tz

    from services.booking_constraints import _ensure_aware, fits_next_lock
    from services.destination_tz import destination_tz, to_destination_local
    from services.opening_hours import HoursResult, hours_for_slot
    from services.transit import walking_minutes as _walking

    def _refuse(msg: str) -> "AskResponse":
        return AskResponse(
            answer=msg,
            tier=TrustTier.REFUSE,
            path=AskPath.RETRIEVAL_MISS,
            intent=AskIntent.WHAT_NOW,
        )

    venue_id = (preferences.get("venue_id") or "").strip()
    if not venue_id:
        return _refuse("I need to know which venue to add. Use What Now to pick a specific place.")

    venue = db.get_venue_by_id(venue_id) if db else None
    if venue is None:
        return _refuse(f"I could not find venue '{venue_id}' in the catalog.")

    venue_dict = venue.model_dump() if hasattr(venue, "model_dump") else dict(venue)

    venue_region = venue_dict.get("geo_region") or ""
    if venue_region != geo_region:
        return _refuse(f"{venue.name} is in a different region and cannot be added here.")

    cat = (venue_dict.get("category") or "").lower()
    if cat in ("hospital", "pharmacy", "transport_hub"):
        return _refuse(f"{venue.name} is infrastructure and cannot be added.")

    itinerary_ids = {n.get("venue_id") for n in trip_nodes if n.get("venue_id")}
    if venue_id in itinerary_ids:
        return _refuse(f"{venue.name} is already on your itinerary.")

    dwell = venue_dict.get("typical_dwell_minutes")
    if dwell is None:
        return _refuse(
            f"I do not know the typical visit duration for {venue.name}, "
            "so I cannot safely schedule it."
        )

    aware_now = _ensure_aware(now_utc)
    candidate_start_str = preferences.get("scheduled_start")
    if candidate_start_str:
        try:
            planned_start = _dt.fromisoformat(str(candidate_start_str).replace("Z", "+00:00"))
            planned_start = _ensure_aware(planned_start)
        except (ValueError, TypeError):
            planned_start = None
    else:
        planned_start = None

    if planned_start is None:
        from models.schemas import NodeStatus

        best_end = aware_now
        for n in trip_nodes:
            raw_start = n.get("scheduled_start")
            if not raw_start:
                continue
            if isinstance(raw_start, str):
                try:
                    ns = _dt.fromisoformat(raw_start.replace("Z", "+00:00"))
                except (ValueError, TypeError):
                    continue
            else:
                ns = raw_start
            ns = _ensure_aware(ns)
            dur = n.get("duration_minutes") or 60
            end = ns + timedelta(minutes=dur)
            if end > best_end:
                best_end = end
        planned_start = best_end

    hours_struct = venue_dict.get("opening_hours_structured")
    if hours_struct is None and isinstance(venue_dict.get("opening_hours"), dict):
        hours_struct = venue_dict.get("opening_hours")
    if hours_struct is not None:
        try:
            result = hours_for_slot(hours_struct, planned_start, dwell, geo_region)
            if result == HoursResult.CLOSED:
                local_start = to_destination_local(planned_start, geo_region)
                return _refuse(f"{venue.name} would be closed at {local_start.strftime('%H:%M')}.")
        except (ValueError, TypeError):
            pass

    next_locked = _find_next_locked_non_hotel(trip_nodes, now_utc)
    if next_locked is not None:
        if _violates_next_booking(
            planned_start,
            dwell,
            None,
            venue_dict,
            next_locked,
            geo_region,
        ):
            return _refuse(f"Adding {venue.name} would make your next booking unreachable.")

    import uuid

    local_start = to_destination_local(planned_start, geo_region)
    new_node_id = f"n-{uuid.uuid4().hex[:8]}"
    added_node = {
        "node_id": new_node_id,
        "venue_name": venue.name,
        "venue_id": venue_id,
        "scheduled_start": planned_start.isoformat(),
        "duration_minutes": dwell,
        "is_locked": False,
        "status": "pending",
        "geo_region": venue_region,
        "micro_location": venue_dict.get("micro_location"),
        "vibe_tags": venue_dict.get("vibe_tags") or [],
        "lat": venue_dict.get("lat"),
        "lng": venue_dict.get("lng"),
        "opening_hours": venue_dict.get("opening_hours"),
        "opening_hours_structured": hours_struct,
    }

    return AskResponse(
        answer=f"Added {venue.name} to your plan at {local_start.strftime('%H:%M')}.",
        tier=TrustTier.ASSERT,
        path=AskPath.GROUNDED_DETERMINISTIC,
        intent=AskIntent.WHAT_NOW,
        source_ids=[venue_id],
        source_class="curated_catalog",
        added_node=added_node,
    )


class AskService:
    """SPEC-25 grounded trip-scoped Ask.

    This slice: deterministic templates or refuse. No llm.complete.

    Cache, budget, and breaker are module-level singletons so they
    survive across HTTP requests.  Unit tests may inject their own.
    """

    def __init__(
        self,
        llm_service: Any = None,
        db: Any = None,
        dish_glossary: Optional[Dict] = None,
        cache: Optional[AskCache] = None,
        budget: Optional[AskBudget] = None,
    ) -> None:
        self.llm = llm_service
        self.db = db
        self.dish_glossary = dish_glossary
        self.cache = cache if cache is not None else _shared_cache
        self.budget = budget if budget is not None else _shared_budget
        self._breaker_failures = 0
        self._breaker_threshold = 3
        self._telemetry_log: List[AskTelemetry] = []

    @property
    def telemetry_log(self) -> List[AskTelemetry]:
        return self._telemetry_log

    def _breaker_open(self) -> bool:
        return self._breaker_failures >= self._breaker_threshold

    def _emit_telemetry(self, t: AskTelemetry) -> None:
        """Emit telemetry record. SPEC-43: no question text."""
        self._telemetry_log.append(t)
        logger.info(
            "ask_telemetry",
            extra={
                "intent": t.intent,
                "path": t.path,
                "geo_region": t.geo_region,
                "source_ids": t.source_ids,
                "cache_status": t.cache_status,
                "fallback_reason": t.fallback_reason,
                "latency_ms": t.latency_ms,
            },
        )

    async def handle_ask(
        self,
        question: str,
        geo_region: str,
        user_id: str,
        is_anonymous: bool = False,
        venue_name: Optional[str] = None,
        venue_id: Optional[str] = None,
        next_venue_name: Optional[str] = None,
        current_node_summary: Optional[str] = None,
        next_node_summary: Optional[str] = None,
        llm_key_present: bool = False,
        target_node_id: Optional[str] = None,
        near: Optional[dict] = None,
        in_trip: bool = False,
        **kwargs: Any,
    ) -> AskResponse:
        """Handle a trip-scoped Ask question.

        No llm.complete this slice. Deterministic templates or refuse.
        """
        t0 = time.monotonic()
        tel = AskTelemetry(geo_region=geo_region)

        # 1. Classify intent
        intent = classify_ask_intent(question)
        tel.intent = intent.value

        # OUT_OF_SCOPE: refuse immediately
        if intent == AskIntent.OUT_OF_SCOPE:
            resp = AskResponse(
                answer=OUT_OF_SCOPE_COPY,
                tier=TrustTier.REFUSE,
                path=AskPath.OUT_OF_SCOPE,
                intent=intent,
            )
            tel.path = resp.path.value
            tel.latency_ms = (time.monotonic() - t0) * 1000
            self._emit_telemetry(tel)
            return resp

        # PLAN_CHANGE: typed HITL proposal, never mutate
        if intent == AskIntent.PLAN_CHANGE:
            sub_cmd = _classify_plan_change(question)
            if sub_cmd is not None:
                proposal = {
                    "event_type": sub_cmd,
                    "target_node_id": target_node_id or "",
                    "summary": (
                        f"Proposed: {sub_cmd.replace('_', ' ')}. "
                        "Confirm on the trip controls to apply."
                    ),
                }
                answer = (
                    f"That sounds like a plan change ({sub_cmd.replace('_', ' ')}). "
                    "I'll prepare a proposal for your review."
                )
            else:
                # Ambiguous -- defer without executable proposal
                proposal = None
                answer = (
                    "That sounds like a plan change, but I'm not sure "
                    "exactly what you'd like. Could you clarify whether "
                    "you want to swap, cancel, add, or reschedule?"
                )
            resp = AskResponse(
                answer=answer,
                tier=TrustTier.DEFER,
                path=AskPath.GROUNDED_DETERMINISTIC,
                intent=intent,
                proposal=proposal,
            )
            tel.path = resp.path.value
            tel.latency_ms = (time.monotonic() - t0) * 1000
            self._emit_telemetry(tel)
            return resp

        # TODAY_TONIGHT: remaining stops today from trip nodes
        if intent == AskIntent.TODAY_TONIGHT:
            trip_nodes_raw = kwargs.get("trip_nodes") or []
            from datetime import datetime, timezone

            now_utc = kwargs.get("now_utc") or datetime.now(tz=timezone.utc)
            result = format_today_tonight(trip_nodes_raw, now_utc, geo_region)
            if result is not None:
                answer_text, sids = result
                resp = AskResponse(
                    answer=answer_text,
                    tier=TrustTier.HEDGE,
                    path=AskPath.GROUNDED_DETERMINISTIC,
                    intent=intent,
                    source_ids=sids,
                    source_class="trip_state",
                )
            else:
                resp = AskResponse(
                    answer=(
                        "No remaining stops scheduled for today. "
                        "Check tomorrow's plan or ask about nearby options."
                    ),
                    tier=TrustTier.REFUSE,
                    path=AskPath.RETRIEVAL_MISS,
                    intent=intent,
                )
            tel.path = resp.path.value
            tel.source_ids = resp.source_ids
            tel.latency_ms = (time.monotonic() - t0) * 1000
            self._emit_telemetry(tel)
            return resp

        # NEARBY_OPTION: catalog venues by category in geo_region
        if intent == AskIntent.NEARBY_OPTION:
            ranking = is_ranking_place_question(question)
            distance = is_distance_place_question(question)
            sorted_ask = ranking or distance
            nearest = None
            if sorted_ask and ranking_place_has_no_category(question):
                facts = []  # item 9: no category, never the cafe fallback
            elif sorted_ask and near is not None:
                nearest = nearest_nearby_options(
                    question, geo_region, self.db, near["lat"], near["lng"]
                )
                facts = [f for f, _km in nearest]
            elif distance and near is None and not ranking:
                # Owner decision 2026-12-06: a distance question needs an anchor.
                resp = AskResponse(
                    answer=DISTANCE_NO_ANCHOR_IN_TRIP_TEXT
                    if in_trip and not question
                    else DISTANCE_NO_ANCHOR_TEXT,
                    tier=TrustTier.HEDGE,
                    path=AskPath.GROUNDED_DETERMINISTIC,
                    intent=intent,
                )
                tel.path = resp.path.value
                tel.source_ids = resp.source_ids
                tel.latency_ms = (time.monotonic() - t0) * 1000
                self._emit_telemetry(tel)
                return resp
            else:
                facts = retrieve_nearby_options(question, geo_region, self.db)
            if facts:
                lines = [f.text for f in facts]
                if nearest is not None:
                    # Amendment (b): sorted by straight-line distance, not quality.
                    lines = [
                        f"Closest to {near['label']}, by straight-line distance (not by quality):"
                    ] + [f"{f.text} -- about {km:.1f} km" for f, km in nearest]
                elif ranking:
                    # SPEC-25 amendment: a ranking question gets the honest caption;
                    # the list order is not a ranking and no rating is added.
                    lines = [RANKING_CAPTION] + lines
                resp = AskResponse(
                    answer="\n".join(lines),
                    tier=TrustTier.HEDGE,
                    path=AskPath.GROUNDED_DETERMINISTIC,
                    intent=intent,
                    source_ids=[f.source_id for f in facts],
                    source_class="curated_catalog",
                )
            else:
                resp = AskResponse(
                    answer=("I don't have catalog options matching that in this region right now."),
                    tier=TrustTier.REFUSE,
                    path=AskPath.RETRIEVAL_MISS,
                    intent=intent,
                )
            tel.path = resp.path.value
            tel.source_ids = resp.source_ids
            tel.latency_ms = (time.monotonic() - t0) * 1000
            self._emit_telemetry(tel)
            return resp

        # PRACTICAL_RULE: sourced region rules from static catalog
        if intent == AskIntent.PRACTICAL_RULE:
            rule_fact = retrieve_practical_rule(question, geo_region)
            if rule_fact is not None:
                resp = AskResponse(
                    answer=rule_fact.text,
                    tier=TrustTier.HEDGE,
                    path=AskPath.GROUNDED_DETERMINISTIC,
                    intent=intent,
                    source_ids=[rule_fact.source_id],
                    source_class=rule_fact.source_class,
                )
            else:
                resp = AskResponse(
                    answer=(
                        "I don't have verified information for that "
                        "in this region. Check with local sources."
                    ),
                    tier=TrustTier.REFUSE,
                    path=AskPath.RETRIEVAL_MISS,
                    intent=intent,
                )
            tel.path = resp.path.value
            tel.source_ids = resp.source_ids
            tel.latency_ms = (time.monotonic() - t0) * 1000
            self._emit_telemetry(tel)
            return resp

        # COMPARE: at most 3 catalog-backed options with source_ids
        if intent == AskIntent.COMPARE:
            facts = retrieve_compare_options(question, geo_region, self.db)
            if facts:
                lines = [f.text for f in facts]
                resp = AskResponse(
                    answer="\n".join(lines),
                    tier=TrustTier.HEDGE,
                    path=AskPath.GROUNDED_DETERMINISTIC,
                    intent=intent,
                    source_ids=[f.source_id for f in facts],
                    source_class="curated_catalog",
                )
            else:
                resp = AskResponse(
                    answer=("I don't have enough catalog data to compare options in this region."),
                    tier=TrustTier.REFUSE,
                    path=AskPath.RETRIEVAL_MISS,
                    intent=intent,
                )
            tel.path = resp.path.value
            tel.source_ids = resp.source_ids
            tel.latency_ms = (time.monotonic() - t0) * 1000
            self._emit_telemetry(tel)
            return resp

        # Cache check (only catalog intents)
        if intent in _CACHEABLE_INTENTS:
            cached = self.cache.get(question, geo_region, venue_id or "")
            if cached is not None:
                tel.path = AskPath.CACHE_HIT.value
                tel.cache_status = "hit"
                tel.source_ids = list(cached.source_ids)
                tel.latency_ms = (time.monotonic() - t0) * 1000
                self._emit_telemetry(tel)
                return cached

        # TRIP_CURRENT_NEXT: template from node summaries, never cached
        if intent == AskIntent.TRIP_CURRENT_NEXT:
            det = format_deterministic_answer(
                intent=intent,
                facts=[],
                current_node_summary=current_node_summary,
                next_node_summary=next_node_summary,
            )
            if det is not None:
                resp = AskResponse(
                    answer=det,
                    tier=TrustTier.HEDGE,
                    path=AskPath.GROUNDED_DETERMINISTIC,
                    intent=intent,
                    source_class="trip_state",
                )
                tel.path = resp.path.value
                tel.latency_ms = (time.monotonic() - t0) * 1000
                self._emit_telemetry(tel)
                return resp
            resp = AskResponse(
                answer="I don't have enough trip context to answer that right now.",
                tier=TrustTier.REFUSE,
                path=AskPath.RETRIEVAL_MISS,
                intent=intent,
            )
            tel.path = resp.path.value
            tel.latency_ms = (time.monotonic() - t0) * 1000
            self._emit_telemetry(tel)
            return resp

        # Retrieve catalog facts
        facts = retrieve_catalog_facts(
            intent=intent,
            geo_region=geo_region,
            venue_name=venue_name,
            question=question,
            db=self.db,
            dish_glossary=self.dish_glossary,
        )
        tel.source_ids = [f.source_id for f in facts]

        # Retrieval miss -> refuse
        if not facts:
            resp = AskResponse(
                answer=(
                    "I don't have verified information for that "
                    "question in this region. Check with the venue "
                    "directly for the most accurate answer."
                ),
                tier=TrustTier.REFUSE,
                path=AskPath.RETRIEVAL_MISS,
                intent=intent,
            )
            tel.path = resp.path.value
            tel.latency_ms = (time.monotonic() - t0) * 1000
            self._emit_telemetry(tel)
            return resp

        # SPEC-14: dietary questions get hedge with disclaimer
        dietary_q = _is_dietary_question(question)
        if dietary_q and intent == AskIntent.DISH_FACT:
            ingredient_lines = [f.text for f in facts]
            source_ids = [f.source_id for f in facts]
            resp = AskResponse(
                answer=(
                    "I have ingredient information but cannot confirm "
                    "dietary suitability. " + "\n".join(ingredient_lines)
                ),
                tier=TrustTier.HEDGE,
                path=AskPath.GROUNDED_DETERMINISTIC,
                intent=intent,
                source_ids=source_ids,
                source_class="curated_catalog",
                food_disclaimer=_FOOD_DISCLAIMER,
            )
            self.cache.put(question, geo_region, venue_id or "", resp)
            tel.path = resp.path.value
            tel.latency_ms = (time.monotonic() - t0) * 1000
            self._emit_telemetry(tel)
            return resp

        # Deterministic template
        det_answer = format_deterministic_answer(
            intent=intent,
            facts=facts,
            venue_name=venue_name,
            next_venue_name=next_venue_name,
            current_node_summary=current_node_summary,
            next_node_summary=next_node_summary,
        )
        if det_answer is not None:
            source_class = facts[0].source_class if facts else "trip_state"
            food_disc = _FOOD_DISCLAIMER if intent == AskIntent.DISH_FACT else None
            resp = AskResponse(
                answer=det_answer,
                tier=TrustTier.HEDGE,
                path=AskPath.GROUNDED_DETERMINISTIC,
                intent=intent,
                source_ids=[f.source_id for f in facts],
                source_class=source_class,
                food_disclaimer=food_disc,
            )
            self.cache.put(question, geo_region, venue_id or "", resp)
            tel.path = resp.path.value
            tel.cache_status = "miss_then_store"
            tel.latency_ms = (time.monotonic() - t0) * 1000
            self._emit_telemetry(tel)
            return resp

        # Facts found but no template -- refuse this slice
        resp = AskResponse(
            answer=(
                "I found some information but cannot format a "
                "verified answer right now. Check with the venue "
                "directly."
            ),
            tier=TrustTier.REFUSE,
            path=AskPath.RETRIEVAL_MISS,
            intent=intent,
        )
        tel.path = resp.path.value
        tel.latency_ms = (time.monotonic() - t0) * 1000
        self._emit_telemetry(tel)
        return resp
