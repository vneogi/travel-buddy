"""SPEC-10 amendment 2026-11-29: ferry booking type (FT1 to FT4).

A ferry is a travel anchor exactly like a train. It is stored as node type
"train" in the normalised table; its booking_type stays "ferry".
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from models.schemas import CreationContext, TripNode, TripState
from services.booking_reflow import affected_days
from services.database_service import db_service
from services.day_slots import compute_remaining_slots
from services.itinerary_normaliser import decompose_trip
from tests.conftest import auth

ICT = ZoneInfo("Asia/Bangkok")
VTE = "vientiane_laos"


def _booking(btype: str, hour: int) -> TripNode:
    return TripNode(
        node_id=f"b-{btype}-{hour}",
        venue_name=f"{btype} booking",
        node_kind="booking",
        booking_type=btype,
        is_locked=True,
        scheduled_start=datetime(2026, 10, 12, hour, tzinfo=ICT).astimezone(timezone.utc),
        duration_minutes=120,
        geo_region=VTE,
    )


def test_ft1_add_ferry_booking_stores_and_returns_ferry(client):
    user = "ferry-ft1"
    created = client.post(
        "/api/v1/trip/create",
        headers=auth(user),
        json={
            "geo_region": "zanzibar_tanzania",
            "start_date": "2026-12-25",
            "end_date": "2026-12-27",
        },
    )
    assert created.status_code == 200, created.text
    trip_id = created.json()["trip_id"]
    r = client.post(
        "/api/v1/trip/event",
        headers=auth(user),
        json={
            "trip_id": trip_id,
            "event_type": "add_booking",
            "message": "add_booking",
            "preferences": {
                "venue_name": "Ferry to Stone Town",
                "booking_type": "ferry",
                "scheduled_start": "2026-12-26T10:00:00",
                "duration_minutes": 120,
            },
        },
    )
    assert r.status_code == 200, r.text
    returned = [n for n in r.json()["updated_nodes"] if n.get("node_kind") == "booking"]
    assert [n["booking_type"] for n in returned] == ["ferry"]
    stored = [n for n in db_service.get_trip(trip_id).nodes if n.node_kind == "booking"]
    assert [n.booking_type for n in stored] == ["ferry"]


def test_ft2_normaliser_stores_ferry_as_train_node_and_keeps_booking_type():
    trip = TripState(
        trip_id=str(uuid.uuid4()),
        user_id="ferry-ft2",
        geo_region=VTE,
        nodes=[_booking("ferry", 10)],
        creation_context=CreationContext(
            destination=VTE, start_date_local="2026-10-12", end_date_local="2026-10-13"
        ),
    )
    nodes, _edges = decompose_trip(trip.model_dump(mode="json"))
    assert [(n["node_type"], n["booking_type"]) for n in nodes] == [("train", "ferry")]
    db_service.save_trip(trip)
    rows = db_service.get_trip_nodes(trip.trip_id)
    assert [(r["node_type"], r["booking_type"]) for r in rows] == [("train", "ferry")]
    assert db_service.get_trip(trip.trip_id).nodes[0].booking_type == "ferry"


def test_ft3_ferry_reflow_kind_matches_train_at_15_and_09():
    for hour, kind in ((15, "arrival"), (9, "morning")):
        ferry = [(d.kind, d.conservative) for d in affected_days(_booking("ferry", hour), [], VTE)]
        train = [(d.kind, d.conservative) for d in affected_days(_booking("train", hour), [], VTE)]
        assert ferry == train, hour
        assert ferry[0][0] == kind, hour


def test_ft4_morning_ferry_removes_the_morning_tour_like_a_train():
    ferry = compute_remaining_slots(9, "ferry", False)
    assert ferry == compute_remaining_slots(9, "train", False)
    assert "morning_tour" not in ferry
    assert ferry == ["lunch", "afternoon_evening_tour", "dinner"]
