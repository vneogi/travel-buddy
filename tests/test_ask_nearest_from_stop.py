"""SPEC-25 amendment (b): ranking answers sorted by distance from a stop (NS1-NS9).

The anchor ("near") comes from a stored itinerary stop on the phone. It is used
for one answer only: never stored, logged or written to telemetry. Distance is
straight-line (haversine); nothing is ranked by quality.
"""

from __future__ import annotations

import logging

import pytest

from services.ask_service import (
    RANKING_CAPTION,
    AskBudget,
    AskCache,
    AskIntent,
    AskPath,
    AskService,
    TrustTier,
    classify_ask_intent,
    haversine_km,
    retrieve_nearby_options,
)
from tests.conftest import auth

REGION = "vientiane_laos"
ANCHOR = {"label": "Wat Si Saket (your 9:00 AM stop)", "lat": 17.96401, "lng": 102.61203}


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


# Catalog order is deliberately not distance order; the first one has no coords.
VENUES = [
    _v("r0", "No Coords Kitchen", "restaurant"),
    _v("r1", "Far Restaurant", "restaurant", 17.9900, 102.6400),
    _v("r2", "Near Restaurant", "restaurant", 17.9645, 102.6125),
    _v("r3", "Mid Restaurant", "restaurant", 17.9700, 102.6200),
    _v("r4", "Farthest Restaurant", "restaurant", 18.0200, 102.7000),
    _v("m1", "City Museum", "museum", 17.9660, 102.6150),
    _v("g1", "Riverside Gallery", "gallery", 17.9670, 102.6160),
    _v("b1", "Rooftop Bar", "bar", 17.9650, 102.6130),
    _v("k1", "Morning Market", "market", 17.9655, 102.6135),
    _v("c1", "Corner Cafe", "cafe", 17.9641, 102.6121),
]


class _FakeDB:
    def __init__(self, venues):
        self._venues = venues

    def list_venues_for_region(self, geo_region):
        return [v for v in self._venues if v.get("geo_region") == geo_region]


def _svc(venues=VENUES):
    return AskService(db=_FakeDB(venues), cache=AskCache(), budget=AskBudget())


async def _ask(question, near=None, svc=None):
    return await (svc or _svc()).handle_ask(
        question=question, geo_region=REGION, user_id="ns-user", near=near
    )


def _km(v):
    return haversine_km(ANCHOR["lat"], ANCHOR["lng"], v["lat"], v["lng"])


@pytest.mark.asyncio
async def test_ns1_ranking_with_near_lists_three_closest_with_caption_and_km():
    resp = await _ask("best restaurant", near=ANCHOR)
    assert resp.intent == AskIntent.NEARBY_OPTION
    assert resp.path == AskPath.GROUNDED_DETERMINISTIC
    assert resp.tier == TrustTier.HEDGE
    assert resp.source_class == "curated_catalog"
    lines = resp.answer.split("\n")
    assert lines[0] == (
        "Closest to Wat Si Saket (your 9:00 AM stop), by straight-line distance (not by quality):"
    )
    # Default categories for "restaurant" are cafe + restaurant (slice 1).
    candidates = [
        v for v in VENUES if v["category"] in ("cafe", "restaurant") and v["lat"] is not None
    ]
    expected = sorted(candidates, key=_km)[:3]
    assert resp.source_ids == [v["venue_id"] for v in expected]
    assert len(lines) == 4
    for line, v in zip(lines[1:], expected):
        assert line.startswith(f"{v['name']} ({v['category']})")
        assert line.endswith(f" -- about {_km(v):.1f} km")


@pytest.mark.asyncio
async def test_ns2_venues_without_coordinates_are_skipped():
    resp = await _ask("best restaurant", near=ANCHOR)
    assert "r0" not in resp.source_ids
    assert "No Coords Kitchen" not in resp.answer
    only_no_coords = [_v("r0", "No Coords Kitchen", "restaurant")]
    miss = await _ask("best restaurant", near=ANCHOR, svc=_svc(only_no_coords))
    assert miss.path == AskPath.RETRIEVAL_MISS
    assert "No Coords Kitchen" not in miss.answer


@pytest.mark.asyncio
async def test_ns3_without_near_the_answer_is_exactly_slice_1():
    resp = await _ask("best restaurant")
    expected = [f.text for f in retrieve_nearby_options("best restaurant", REGION, _FakeDB(VENUES))]
    assert resp.answer == "\n".join([RANKING_CAPTION] + expected)
    assert "km" not in resp.answer


@pytest.mark.asyncio
async def test_ns4_plain_nearby_question_with_near_is_not_sorted():
    question = "coffee nearby"  # rule 5 example; routes to nearby_option today
    assert classify_ask_intent(question) == AskIntent.NEARBY_OPTION
    with_near = await _ask(question, near=ANCHOR)
    without = await _ask(question)
    assert with_near.answer == without.answer
    assert with_near.source_ids == without.source_ids
    assert "Closest to" not in with_near.answer and "km" not in with_near.answer


@pytest.mark.parametrize(
    "near",
    [
        {"label": "Stop", "lat": 91, "lng": 102.6},
        {"label": "Stop", "lat": -91, "lng": 102.6},
        {"label": "Stop", "lat": 17.9, "lng": 181},
        {"label": "Stop", "lat": 17.9, "lng": -181},
        {"label": "", "lat": 17.9, "lng": 102.6},
        {"label": "   ", "lat": 17.9, "lng": 102.6},
        {"label": "x" * 81, "lat": 17.9, "lng": 102.6},
        {"label": "Stop", "lat": 17.9, "lng": 102.6, "accuracy": 5},
        {"label": "Stop", "lat": 17.9},
    ],
)
def test_ns5_invalid_near_is_422(client, near):
    r = client.post(
        "/api/v1/ask",
        headers=auth("ns5-user"),
        json={"question": "best restaurant", "geo_region": REGION, "near": near},
    )
    assert r.status_code == 422, r.text


def test_ns5_valid_near_is_accepted_and_trip_id_still_refused(client):
    ok = client.post(
        "/api/v1/ask",
        headers=auth("ns5-user"),
        json={"question": "best restaurant", "geo_region": REGION, "near": ANCHOR},
    )
    assert ok.status_code == 200, ok.text
    refused = client.post(
        "/api/v1/ask",
        headers=auth("ns5-user"),
        json={"question": "best restaurant", "geo_region": REGION, "near": ANCHOR, "trip_id": "t1"},
    )
    assert refused.status_code == 422
    assert refused.json()["detail"]["error"] == "use_trip_event"


@pytest.mark.asyncio
async def test_ns6_telemetry_and_logs_carry_no_near_coordinates(caplog, client):
    caplog.set_level(logging.DEBUG)
    svc = _svc()
    await _ask("best restaurant", near=ANCHOR, svc=svc)
    client.post(
        "/api/v1/ask",
        headers=auth("ns6-user"),
        json={"question": "best restaurant", "geo_region": REGION, "near": ANCHOR},
    )
    client.post(
        "/api/v1/ask",
        headers=auth("ns6-user"),
        json={
            "question": "best restaurant",
            "geo_region": REGION,
            "near": {**ANCHOR, "lat": 95.12345},
        },
    )
    needles = ("17.96401", "102.61203", "95.12345")
    assert svc._telemetry_log
    for t in svc._telemetry_log:
        dump = repr(vars(t))
        for n in needles:
            assert n not in dump, n
    for record in caplog.records:
        text = record.getMessage() + " " + repr(record.__dict__)
        for n in needles:
            assert n not in text, (n, record.name)


def test_ns7_where_is_and_what_is_the_best_route_to_nearby_option():
    assert classify_ask_intent("Where is the best restaurant?") == AskIntent.NEARBY_OPTION
    assert classify_ask_intent("What is the best cafe?") == AskIntent.NEARBY_OPTION
    assert (
        classify_ask_intent("What time does Ban Anou Night Market open?") == AskIntent.OPENING_HOURS
    )
    assert classify_ask_intent("which one is best of the two cafes") == AskIntent.COMPARE


@pytest.mark.asyncio
async def test_ns8_museum_bar_market_map_to_their_catalog_categories():
    by_id = {v["venue_id"]: v for v in VENUES}
    for question, allowed in (
        ("best museum", {"museum", "gallery"}),
        ("best bar", {"bar"}),
        ("best market", {"market"}),
        # Plain nearby question. ("museum nearby" ties nearby with place_identity
        # on main and routes to place_identity; this slice does not change that.)
        ("find a museum close by", {"museum", "gallery"}),
    ):
        resp = await _ask(question)
        assert resp.intent == AskIntent.NEARBY_OPTION, question
        assert resp.source_ids, question
        assert {by_id[s]["category"] for s in resp.source_ids} <= allowed, question
    # Whole word only: a barbecue lunch is not a bar.
    resp = await _ask("find a barbecue lunch spot")
    assert "b1" not in resp.source_ids


@pytest.mark.asyncio
async def test_ns9_best_beach_is_a_retrieval_miss_without_the_cafe_fallback():
    for near in (None, ANCHOR):
        resp = await _ask("best beach", near=near)
        assert resp.tier == TrustTier.REFUSE
        assert resp.path == AskPath.RETRIEVAL_MISS
        assert resp.answer == "I don't have catalog options matching that in this region right now."
        assert "restaurant" not in resp.answer.lower() and "cafe" not in resp.answer.lower()
