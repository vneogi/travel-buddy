"""SPEC-25: Ask distance anchor in the trip Chat (TA1 to TA14).

Pure anchor tests (TA1 to TA8) port NA1 to NA5 of mobile/test/ask_anchor_test.dart
to services.ask_anchor with destination-local days. Route tests (TA9 to TA14)
reuse the TestHTTPIntegration harness of tests/test_spec25_grounded_ask.py:
POST /api/v1/trip/event with an ask_info message. The trip router does not
pass now_utc, so route trips start 20 days ahead (the anchor is the hotel
before the trip on any day). Fake Zanzibar catalog, sentinel ids, no network.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from services.ask_anchor import ask_anchor_for
from services.ask_service import (
    DISTANCE_NO_ANCHOR_IN_TRIP_TEXT,
    DISTANCE_NO_ANCHOR_TEXT,
    RANKING_CAPTION,
    AskService,
    haversine_km,
)

REGION = "zanzibar_tanzania"  # Africa/Dar_es_Salaam, UTC+3
UTC = timezone.utc
OLD_TEXT = (
    "I can measure distance from a stop or hotel on a trip with a map location. "
    "Open a trip, then ask again."
)
IN_TRIP_TEXT = "I can't find a stop or hotel with a map location to measure from right now."
KM_LINE = re.compile(r" -- about (\d+\.\d) km$")
MISS_TEXT = "I don't have catalog options matching that in this region right now."


def _local(day, hour=0, minute=0):
    """A destination-local wall time in December 2026, as UTC."""
    return datetime(2026, 12, day, hour, minute, tzinfo=UTC) - timedelta(hours=3)


def _iso(moment):
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _node(nid, start, lat=None, lng=None, kind="activity", btype=None, name=None):
    return {
        "node_id": nid,
        "venue_name": name or f"Stop {nid}",
        "scheduled_start": _iso(start),
        "lat": lat,
        "lng": lng,
        "node_kind": kind,
        "booking_type": btype,
        "geo_region": REGION,
    }


def _hotel(nid, start, lat=-6.16, lng=39.19, name=None):
    return _node(nid, start, lat, lng, kind="booking", btype="hotel", name=name)


# --- Pure anchor rules (port of NA1 to NA5) -------------------------------


def test_ta1_during_the_trip_the_anchor_is_the_last_started_stop_with_coordinates():
    nodes = [
        _hotel("h", _local(10, 14)),
        _node("a", _local(11, 9), -6.10, 39.10),
        _node("b", _local(11, 13, 30), -6.20, 39.20),
        _node("c", _local(11, 18), -6.30, 39.30),
        _node("z", _local(12, 9), -6.40, 39.40),
    ]
    anchor = ask_anchor_for(nodes, _local(11, 15), REGION)
    assert anchor == {"label": "Stop b (your 1:30 PM stop)", "lat": -6.20, "lng": 39.20}
    morning = ask_anchor_for(nodes, _local(11, 9, 5), REGION)
    assert morning["label"] == "Stop a (your 9:00 AM stop)"


def test_ta2_a_started_stop_without_coordinates_is_skipped_for_the_previous_one():
    nodes = [
        _node("a", _local(11, 9), -6.10, 39.10),
        _node("b", _local(11, 13)),
        _node("z", _local(12, 9), -6.40, 39.40),
    ]
    anchor = ask_anchor_for(nodes, _local(11, 15), REGION)
    assert anchor["label"] == "Stop a (your 9:00 AM stop)"
    assert anchor["lat"] == -6.10


def test_ta3_no_started_stop_today_gives_the_latest_hotel_on_or_before_today():
    nodes = [
        _hotel("h1", _local(10, 14), -6.11, 39.11),
        _hotel("h2", _local(11, 14), -6.22, 39.22),
        _hotel("h3", _local(12, 14), -6.33, 39.33),
        _node("a", _local(11, 18), -6.10, 39.10),
    ]
    # h2 checks in later today but is dated today: the latest on or before today.
    anchor = ask_anchor_for(nodes, _local(11, 8), REGION)
    assert anchor == {"label": "Stop h2 (your hotel)", "lat": -6.22, "lng": 39.22}
    last_day = ask_anchor_for(nodes, _local(12, 8), REGION)
    assert last_day["label"] == "Stop h3 (your hotel)"


def test_ta4_before_the_trip_the_anchor_is_the_first_hotel_with_coordinates():
    nodes = [
        _hotel("hx", _local(10, 12), lat=None, lng=None),
        _node("a", _local(10, 9), -6.10, 39.10),
        _hotel("h1", _local(10, 14), -6.11, 39.11),
        _hotel("h2", _local(12, 14), -6.22, 39.22),
    ]
    anchor = ask_anchor_for(nodes, _local(1, 10), REGION)
    assert anchor == {"label": "Stop h1 (your hotel)", "lat": -6.11, "lng": 39.11}
    assert anchor["label"] not in ("Stop h2 (your hotel)", "Stop a (your hotel)")


def test_ta5_after_the_trip_no_coordinates_or_no_nodes_gives_none():
    with_coords = [_hotel("h", _local(10, 14)), _node("a", _local(11, 9), -6.10, 39.10)]
    assert ask_anchor_for(with_coords, _local(20, 10), REGION) is None
    no_coords = [_hotel("h", _local(10, 14), lat=None, lng=None), _node("a", _local(11, 9))]
    assert ask_anchor_for(no_coords, _local(11, 15), REGION) is None
    assert ask_anchor_for(no_coords, _local(1, 0), REGION) is None
    assert ask_anchor_for([], _local(11), REGION) is None


def test_ta6_today_and_stop_days_are_destination_local_not_utc():
    early = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)  # local Dec 10, 11:00
    late = datetime(2026, 12, 10, 23, 30, tzinfo=UTC)  # local Dec 11, 02:30
    nodes = [
        _node("B", early, -6.20, 39.20),
        _node("A", late, -6.30, 39.30),
        _node("Z", _local(12, 9), -6.40, 39.40),
    ]
    now = datetime(2026, 12, 10, 23, 45, tzinfo=UTC)  # UTC Dec 10, local Dec 11 02:45
    anchor = ask_anchor_for(nodes, now, REGION)
    # Local today is Dec 11, so the 23:30 UTC stop is today's started stop.
    # A UTC date (Dec 10) would pick B instead.
    assert anchor == {"label": "Stop A (your 2:30 AM stop)", "lat": -6.30, "lng": 39.30}
    assert anchor["label"] != "Stop B (your 11:00 AM stop)"


def _started_label(local_day, hour, minute):
    nodes = [
        _node("s", _local(local_day, hour, minute), -6.1, 39.1),
        _node("z", _local(12, 9), -6.4, 39.4),
    ]
    return ask_anchor_for(nodes, _local(local_day, hour, minute) + timedelta(minutes=1), REGION)[
        "label"
    ]


def test_ta7_label_length_and_clock_suffix_match_the_dart_file():
    long_name = "Grand " + "X" * 120
    anchor = ask_anchor_for([_hotel("h", _local(10, 14), name=long_name)], _local(1, 10), REGION)
    suffix = " (your hotel)"
    expected = long_name[: 80 - len(suffix) - 3].rstrip() + "..." + suffix
    assert anchor["label"] == expected and len(anchor["label"]) == 80
    assert anchor["label"].endswith("..." + suffix)
    # A cut that ends on a space is trimmed before "...", like trimRight().
    spaced = "A" * 63 + " " + "B" * 50
    cut = ask_anchor_for([_hotel("h", _local(10, 14), name=spaced)], _local(1, 10), REGION)["label"]
    assert cut == "A" * 63 + "..." + suffix and len(cut) <= 80
    short = ask_anchor_for(
        [_hotel("h", _local(10, 14), name="  Short Inn  ")], _local(1, 10), REGION
    )
    assert short["label"] == "Short Inn (your hotel)"
    assert _started_label(11, 9, 5) == "Stop s (your 9:05 AM stop)"
    assert _started_label(11, 13, 30) == "Stop s (your 1:30 PM stop)"
    assert _started_label(11, 12, 0) == "Stop s (your 12:00 PM stop)"
    assert _started_label(11, 0, 0) == "Stop s (your 12:00 AM stop)"
    assert _started_label(11, 0, 7) == "Stop s (your 12:07 AM stop)"


def test_ta8_bad_coordinates_are_ignored_and_never_raise():
    bad = [
        (math.nan, 39.2),
        (-6.2, math.inf),
        (-math.inf, 39.2),
        (91.0, 39.2),
        (-6.2, -181.0),
        ("-6.2", 39.2),
        (True, 39.2),
        (-6.2, None),
    ]
    valid = _node("v", _local(11, 9), -6.10, 39.10)
    nodes = [valid] + [
        _node(f"x{i}", _local(11, 10 + i), lat, lng) for i, (lat, lng) in enumerate(bad)
    ]
    nodes.append({"node_id": "junk", "venue_name": "Junk", "scheduled_start": "not-a-date"})
    nodes.append(_node("z", _local(12, 9), -6.40, 39.40))
    anchor = ask_anchor_for(nodes, _local(11, 23), REGION)
    assert anchor == {"label": "Stop v (your 9:00 AM stop)", "lat": -6.10, "lng": 39.10}
    only_bad = [_node(f"x{i}", _local(11, 10 + i), lat, lng) for i, (lat, lng) in enumerate(bad)]
    assert ask_anchor_for(only_bad, _local(11, 23), REGION) is None
    nan_hotel = [_hotel("h", _local(10, 14), lat=math.nan, lng=39.19)]
    assert ask_anchor_for(nan_hotel, _local(1, 10), REGION) is None


# --- Trip route (harness of tests/test_spec25_grounded_ask.py TestHTTPIntegration) ---

HOTEL = {"name": "Test Harbour Hotel", "lat": -6.1630, "lng": 39.1880}
LABEL = f"{HOTEL['name']} (your hotel)"
CAPTION = f"Closest to {LABEL}, by straight-line distance (not by quality):"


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
    _v("k0", "No Coords Market", "market"),
    _v("k1", "Far Market", "market", -5.7500, 39.3000),
    _v("k2", "Ridge Market", "market", -6.2010, 39.2270),
    _v("k3", "Harbour Market", "market", -6.1612, 39.1925),
    _v("k4", "Spice Market", "market", -6.1586, 39.1866),
    _v("m1", "Hill Museum", "museum", -6.1680, 39.1920),
    _v("m2", "Old Fort Museum", "museum", -6.1597, 39.1889),
]


def _km(name):
    v = next(x for x in VENUES if x["name"] == name)
    return haversine_km(HOTEL["lat"], HOTEL["lng"], v["lat"], v["lng"])


@pytest.fixture
def route(monkeypatch):
    from main import app
    from models.schemas import NodeStatus, TripNode, TripState
    from services.database_service import db_service

    monkeypatch.setattr(
        db_service,
        "list_venues_for_region",
        lambda geo_region: [dict(v) for v in VENUES if v["geo_region"] == geo_region],
    )
    emitted = []
    original = AskService._emit_telemetry

    def _spy(self, record):
        emitted.append(record)
        original(self, record)

    monkeypatch.setattr(AskService, "_emit_telemetry", _spy)
    client = TestClient(app)
    created = []
    start = datetime.now(tz=UTC) + timedelta(days=20)

    def ask(question, *, coords):
        n = len(created) + 1
        trip_id, user = f"ta-trip-{n}", f"ta-user-SENTINEL-{n}"
        where = {"lat": HOTEL["lat"], "lng": HOTEL["lng"]} if coords else {}
        trip = TripState(
            trip_id=trip_id,
            user_id=user,
            geo_region=REGION,
            nodes=[
                TripNode(
                    node_id="h",
                    venue_name=HOTEL["name"],
                    scheduled_start=start,
                    node_kind="booking",
                    booking_type="hotel",
                    is_locked=True,
                    status=NodeStatus.PENDING,
                    geo_region=REGION,
                    **where,
                ),
                TripNode(
                    node_id="a",
                    venue_name="Test Walk",
                    scheduled_start=start + timedelta(days=1),
                    status=NodeStatus.PENDING,
                    geo_region=REGION,
                ),
            ],
        )
        db_service.save_trip(trip)
        created.append(trip_id)
        r = client.post(
            "/api/v1/trip/event",
            json={"trip_id": trip_id, "event_type": "ask_info", "message": question},
            headers={"X-Debug-User-Id": user},
        )
        assert r.status_code == 200, r.text
        return r.json()["ask_response"]

    ask.client = client
    ask.emitted = emitted
    yield ask
    for trip_id in created:
        db_service._trips.pop(trip_id, None)


def _km_items(answer):
    lines = answer.split("\n")
    items = lines[1:]
    kms = []
    for line in items:
        m = KM_LINE.search(line)
        assert m, line
        kms.append(float(m.group(1)))
    return lines[0], items, kms


def test_ta9_trip_chat_closest_market_with_an_anchor_is_the_km_list(route):
    ask = route("closest market", coords=True)
    caption, items, kms = _km_items(ask["answer"])
    assert caption == CAPTION
    assert 1 <= len(items) <= 3
    assert kms == sorted(kms)
    assert items[0].startswith("Spice Market") and items[1].startswith("Harbour Market")
    assert kms[0] == round(_km("Spice Market"), 1)
    assert not any("No Coords Market" in line or "Far Market" in line for line in items)


def test_ta10_trip_chat_closest_market_with_no_anchor_is_the_in_trip_text(route):
    ask = route("closest market", coords=False)
    assert ask["answer"] == IN_TRIP_TEXT == DISTANCE_NO_ANCHOR_IN_TRIP_TEXT
    assert ask["answer"] != OLD_TEXT
    assert ask["intent"] == "nearby_option"
    assert ask["tier"] == "hedge" and ask["path"] == "grounded_deterministic"


def test_ta11_ask_route_without_near_keeps_the_old_exact_text(route):
    r = route.client.post(
        "/api/v1/ask",
        json={"question": "closest market", "geo_region": REGION},
        headers={"X-Debug-User-Id": "ta-user-SENTINEL-ask"},
    )
    assert r.status_code == 200, r.text
    answer = r.json()["ask_response"]["answer"]
    assert answer == OLD_TEXT == DISTANCE_NO_ANCHOR_TEXT


def test_ta12_trip_chat_nearest_beach_with_an_anchor_is_the_retrieval_miss(route):
    ask = route("nearest beach", coords=True)
    assert ask["answer"] == MISS_TEXT
    assert ask["path"] == "retrieval_miss" and ask["tier"] == "refuse"
    assert "km" not in ask["answer"]


def test_ta13_answers_and_telemetry_carry_no_coordinates_rating_or_label(route):
    answers = [
        route("closest market", coords=True)["answer"],
        route("closest market", coords=False)["answer"],
    ]
    coords = [HOTEL["lat"], HOTEL["lng"]] + [
        v[k] for v in VENUES for k in ("lat", "lng") if v[k] is not None
    ]
    for answer in answers:
        low = answer.lower()
        assert "rating" not in low and "stars" not in low
        assert "\u2605" not in answer and "\u2606" not in answer
        assert not re.search(r"-?\d+\.\d{3,}", answer)
        for value in coords:
            assert str(value) not in answer and f"{value:.3f}" not in answer
    assert route.emitted, "no telemetry record emitted"
    for record in route.emitted:
        fields = dict(vars(record))
        assert not {"lat", "lng", "label", "near"} & set(fields)
        text = repr(fields)
        assert HOTEL["name"] not in text and LABEL not in text
        for value in (HOTEL["lat"], HOTEL["lng"]):
            assert str(value) not in text


def test_ta14_trip_chat_best_museum_sorted_with_an_anchor_else_ranking_list(route):
    caption, items, kms = _km_items(route("best museum", coords=True)["answer"])
    assert caption == CAPTION and items and kms == sorted(kms)
    assert items[0].startswith("Old Fort Museum")
    lines = route("best museum", coords=False)["answer"].split("\n")
    assert lines[0] == RANKING_CAPTION
    assert len(lines) > 1 and not any(KM_LINE.search(line) for line in lines)
