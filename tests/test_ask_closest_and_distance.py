"""SPEC-25: "closest" routing fix and the distance answer for nearest/closest (CD1-CD10).

Owner decision 2026-12-06: "nearest" and "closest" get the distance answer,
the same way ranking questions do. The hours keyword "close" matches only as
a whole word, so "closest" no longer scores opening hours. Fake catalog, no
network.
"""

from __future__ import annotations

import re

import pytest

from services.ask_service import (
    OUT_OF_SCOPE_COPY,
    RANKING_CAPTION,
    AskBudget,
    AskCache,
    AskIntent,
    AskPath,
    AskService,
    TrustTier,
    classify_ask_intent,
    haversine_km,
    is_distance_place_question,
)

REGION = "vientiane_laos"
ANCHOR = {"label": "Wat Si Saket (your 9:00 AM stop)", "lat": 17.96401, "lng": 102.61203}
NO_ANCHOR_TEXT = (
    "I can measure distance from a stop or hotel on a trip with a map location. "
    "Open a trip, then ask again."
)
CAPTION = f"Closest to {ANCHOR['label']}, by straight-line distance (not by quality):"
KM_LINE = re.compile(r" -- about (\d+\.\d) km$")


def _v(vid, name, cat, lat=None, lng=None):
    return {
        "venue_id": vid,
        "name": name,
        "category": cat,
        "micro_location": "Test area",
        "description": f"{name} description.",
        "geo_region": REGION,
        "lat": lat,
        "lng": lng,
    }


# Catalog order is deliberately not distance order.
VENUES = [
    _v("m0", "No Coords Museum", "museum"),
    _v("m1", "Far Museum", "museum", 17.9900, 102.6400),
    _v("g1", "Riverside Gallery", "gallery", 17.9670, 102.6160),
    _v("m2", "City Museum", "museum", 17.9645, 102.6125),
    _v("m3", "Farthest Museum", "museum", 18.0200, 102.7000),
    _v("k1", "Morning Market", "market", 17.9655, 102.6135),
    _v("b1", "Rooftop Bar", "bar", 17.9650, 102.6130),
    _v("c1", "Corner Cafe", "cafe", 17.9641, 102.6121),
]


class _FakeDB:
    def __init__(self, venues):
        self._venues = venues

    def list_venues_for_region(self, geo_region):
        return [v for v in self._venues if v.get("geo_region") == geo_region]


async def _ask(question, near=None):
    svc = AskService(db=_FakeDB(VENUES), cache=AskCache(), budget=AskBudget())
    return await svc.handle_ask(
        question=question, geo_region=REGION, user_id="cd-user-SENTINEL", near=near
    )


def _km(name):
    v = next(x for x in VENUES if x["name"] == name)
    return haversine_km(ANCHOR["lat"], ANCHOR["lng"], v["lat"], v["lng"])


def test_cd1_closest_market_is_nearby_option_not_opening_hours():
    assert classify_ask_intent("closest market") == AskIntent.NEARBY_OPTION
    assert classify_ask_intent("closest market") != AskIntent.OPENING_HOURS


@pytest.mark.parametrize(
    "question",
    [
        "close",
        "is it closed",
        "what time does it close",
        "when does it close",
        "what time does the market close",
        "it closes at 5, right",
        "when is it closing",
    ],
)
def test_cd2_close_closed_closes_closing_still_opening_hours(question):
    assert classify_ask_intent(question) == AskIntent.OPENING_HOURS


@pytest.mark.parametrize("question", ["nearest museum", "closest museum"])
def test_cd3_nearest_and_closest_museum_are_nearby_option(question):
    assert classify_ask_intent(question) == AskIntent.NEARBY_OPTION


def test_cd4_where_is_a_bar_stays_place_identity():
    assert classify_ask_intent("where is a bar") == AskIntent.PLACE_IDENTITY


@pytest.mark.asyncio
async def test_cd5_nearest_beach_with_anchor_is_the_retrieval_miss_refusal():
    resp = await _ask("nearest beach", near=ANCHOR)
    assert resp.path == AskPath.RETRIEVAL_MISS
    assert resp.tier == TrustTier.REFUSE
    assert resp.answer == "I don't have catalog options matching that in this region right now."
    assert "km" not in resp.answer and resp.source_ids == []


@pytest.mark.asyncio
async def test_cd6_nearest_museum_with_anchor_is_sorted_by_distance():
    resp = await _ask("nearest museum", near=ANCHOR)
    assert resp.intent == AskIntent.NEARBY_OPTION
    lines = resp.answer.split("\n")
    assert lines[0] == CAPTION
    items = lines[1:]
    assert 1 <= len(items) <= 3
    kms = []
    for line in items:
        m = KM_LINE.search(line)
        assert m, line
        kms.append(float(m.group(1)))
    assert kms == sorted(kms)
    assert items[0].startswith("City Museum") and items[1].startswith("Riverside Gallery")
    assert kms[0] == round(_km("City Museum"), 1)
    assert not any("No Coords Museum" in line for line in items)


@pytest.mark.asyncio
async def test_cd7_nearest_museum_without_anchor_is_exactly_the_no_anchor_text():
    resp = await _ask("nearest museum")
    assert resp.answer == NO_ANCHOR_TEXT
    assert "\n" not in resp.answer and " km" not in resp.answer
    assert RANKING_CAPTION not in resp.answer and "Closest to" not in resp.answer
    assert resp.intent == AskIntent.NEARBY_OPTION and resp.source_ids == []


@pytest.mark.asyncio
async def test_cd8_best_museum_behaviour_is_unchanged():
    with_near = await _ask("best museum", near=ANCHOR)
    lines = with_near.answer.split("\n")
    assert lines[0] == CAPTION
    assert all(KM_LINE.search(line) for line in lines[1:])
    without = await _ask("best museum")
    lines = without.answer.split("\n")
    assert lines[0] == RANKING_CAPTION
    assert len(lines) > 1 and not any(KM_LINE.search(line) for line in lines)


def test_cd9_compare_with_a_distance_word_does_not_use_the_distance_rule():
    question = "compare the nearest cafes"
    assert is_distance_place_question(question) is False
    assert classify_ask_intent(question) != AskIntent.NEARBY_OPTION


@pytest.mark.asyncio
async def test_cd10_answers_carry_no_rating_best_user_id_or_coordinates():
    for question, near in (
        ("nearest museum", ANCHOR),
        ("closest market", ANCHOR),
        ("nearest museum", None),
        ("closest bar", ANCHOR),
    ):
        resp = await _ask(question, near=near)
        text = resp.answer
        assert "best" not in text.lower(), question
        assert not re.search(r"\d(\.\d)?\s*/\s*5|\brating\b|\bstars?\b", text, re.I), question
        assert not any(sym in text for sym in ("\u2605", "\u2606", "*")), question
        assert "cd-user-SENTINEL" not in text, question
        for coord in (ANCHOR["lat"], ANCHOR["lng"]):
            assert str(coord) not in text and f"{coord:.3f}" not in text, question


@pytest.mark.parametrize("question", ["nearest one", "closest one"])
@pytest.mark.parametrize("near", [ANCHOR, None], ids=["near", "no_near"])
@pytest.mark.asyncio
async def test_cd11_distance_word_without_a_place_word_does_not_use_the_distance_path(
    question, near
):
    # Baseline on 779316a: out of scope, refused, the out-of-scope copy, no sources.
    resp = await _ask(question, near=near)
    assert "by straight-line distance" not in resp.answer
    assert not any(KM_LINE.search(line) for line in resp.answer.split("\n"))
    assert not any(v["name"] in resp.answer for v in VENUES)
    assert resp.answer != NO_ANCHOR_TEXT
    assert resp.intent == AskIntent.OUT_OF_SCOPE and resp.path == AskPath.OUT_OF_SCOPE
    assert resp.answer == OUT_OF_SCOPE_COPY and resp.source_ids == []
