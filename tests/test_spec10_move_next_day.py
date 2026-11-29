"""SPEC-10 amendment 2026-11-29: move_next_day reflow intent (M1 to M8).

Trips are built in memory (Vientiane, 12 to 14 Oct 2026) and saved to the
in-memory db for the HTTP confirm tests. Known limitation (brief as written):
a chain may move a node into a next-day slot that the same booking squeezes.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from models.schemas import BookingReflow, CreationContext, TripNode, TripState
from services.booking_reflow import (
    apply_booking_reflow,
    build_booking_reflow,
    compute_move_plan,
)
from services.database_service import db_service
from tests.conftest import auth

ICT = ZoneInfo("Asia/Bangkok")
VTE = "vientiane_laos"
LPQ = "luang_prabang_laos"
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
OPEN = {d: [["06:00", "23:00"]] for d in DAYS}
CLOSED_TUESDAY = {d: ([] if d == "tue" else [["06:00", "23:00"]]) for d in DAYS}  # 13 Oct


def _local(day: int, hour: int) -> datetime:
    return datetime(2026, 10, day, hour, tzinfo=ICT).astimezone(timezone.utc)


def _node(nid, day, hour, slot, hours=OPEN, region=VTE):
    return TripNode(
        node_id=nid,
        venue_name=f"Stop {nid}",
        venue_id=f"v-{nid}",
        scheduled_start=_local(day, hour),
        duration_minutes=60,
        slot_name=slot,
        lat=17.9640,
        lng=102.6120,
        geo_region=region,
        opening_hours_structured=hours,
    )


def _flight(day, hour=10):
    return TripNode(
        node_id="fl",
        venue_name="Flight",
        node_kind="booking",
        booking_type="flight",
        is_locked=True,
        scheduled_start=_local(day, hour),
        duration_minutes=120,
        geo_region=VTE,
    )


def _trip(nodes, end="2026-10-14", user_id="mnd-user"):
    return TripState(
        trip_id=str(uuid.uuid4()),
        user_id=user_id,
        geo_region=VTE,
        nodes=sorted(nodes, key=lambda n: n.scheduled_start),
        creation_context=CreationContext(
            destination=VTE, start_date_local="2026-10-12", end_date_local=end
        ),
    )


def _plan(trip):
    plan = compute_move_plan(trip, "fl")
    assert plan is not None
    return plan[0]


def _expected(entries):
    return [
        {"node_id": e["node_id"], "to_date": e["to_date"], "outcome": e["outcome"]} for e in entries
    ]


def _confirm(client, trip, intent, expected=None):
    prefs = {"intent": intent}
    if expected is not None:
        prefs["expected_plan"] = expected
    return client.post(
        "/api/v1/trip/event",
        headers=auth(trip.user_id),
        json={
            "trip_id": trip.trip_id,
            "event_type": "confirm_booking_reflow",
            "message": "Adjust this day",
            "target_node_id": "fl",
            "preferences": prefs,
        },
    )


def _stored(trip_id):
    stored = db_service.get_trip(trip_id)
    return stored, {n.node_id: n for n in stored.nodes}


def _local_date(node):
    return node.scheduled_start.astimezone(ICT).date().isoformat()


def test_m1_next_day_free_moves_stop_and_keeps_slot(client):
    trip = _trip([_node("e", 12, 9, "morning_tour"), _node("l13", 13, 12, "lunch"), _flight(12)])
    proposal = build_booking_reflow(trip.nodes, "fl", VTE, trip=trip)
    assert proposal["intents"][0] == "move_next_day"
    assert proposal["default_intent"] == "move_next_day"
    entries = proposal["move_plan"]
    assert entries == [
        {
            "node_id": "e",
            "from_date": "2026-10-12",
            "to_date": "2026-10-13",
            "slot": "morning_tour",
            "outcome": "move",
            "reason": None,
        }
    ]
    db_service.save_trip(trip)
    version = db_service.get_trip(trip.trip_id).version
    r = _confirm(client, trip, "move_next_day", _expected(entries))
    assert r.status_code == 200, r.text
    stored, nodes = _stored(trip.trip_id)
    assert _local_date(nodes["e"]) == "2026-10-13"
    assert nodes["e"].slot_name == "morning_tour"
    assert nodes["e"].status.value == "pending"
    assert stored.version == version + 1


def test_m1_move_plan_key_absent_when_not_offered(client):
    # Wire level: an evening flight on the last trip day (no following day).
    user = "mnd-absent"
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
    r = client.post(
        "/api/v1/trip/event",
        headers=auth(user),
        json={
            "trip_id": created.json()["trip_id"],
            "event_type": "add_booking",
            "message": "add_booking",
            "preferences": {
                "venue_name": "flight booking",
                "booking_type": "flight",
                "scheduled_start": "2026-12-27T18:00:00",
                "duration_minutes": 120,
            },
        },
    )
    assert r.status_code == 200, r.text
    proposal = r.json()["booking_reflow"]
    assert "move_next_day" not in proposal["intents"]
    assert proposal["default_intent"] == "conservative"
    assert "move_plan" not in proposal
    # Model level: the serializer drops an absent plan, keeps a present one.
    dto = {"booking_node_id": "b", "intents": ["conservative"], "days": []}
    assert "move_plan" not in BookingReflow(**dto).model_dump(mode="json")
    assert BookingReflow(**dto, move_plan=[]).model_dump(mode="json")["move_plan"] == []


def test_m2_holder_is_bumped_one_more_day_and_both_move(client):
    trip = _trip(
        [_node("e", 12, 9, "morning_tour"), _node("x", 13, 9, "morning_tour"), _flight(12)]
    )
    entries = _plan(trip)
    assert [(e["node_id"], e["from_date"], e["to_date"], e["outcome"]) for e in entries] == [
        ("e", "2026-10-12", "2026-10-13", "move"),
        ("x", "2026-10-13", "2026-10-14", "move"),
    ]
    db_service.save_trip(trip)
    r = _confirm(client, trip, "move_next_day", _expected(entries))
    assert r.status_code == 200, r.text
    _stored_trip, nodes = _stored(trip.trip_id)
    assert (_local_date(nodes["e"]), nodes["e"].slot_name) == ("2026-10-13", "morning_tour")
    assert (_local_date(nodes["x"]), nodes["x"].slot_name) == ("2026-10-14", "morning_tour")


def test_m3_chain_past_trip_end_skips_e_and_holder_stays():
    trip = _trip(
        [_node("e", 12, 9, "morning_tour"), _node("x", 13, 9, "morning_tour"), _flight(12)],
        end="2026-10-13",
    )
    plan = compute_move_plan(trip, "fl")
    entries, nodes, skipped = plan
    assert [(e["node_id"], e["outcome"], e["to_date"]) for e in entries] == [("e", "skip", None)]
    assert skipped == ["e"]
    by_id = {n.node_id: n for n in nodes}
    assert _local_date(by_id["x"]) == "2026-10-13"
    assert by_id["x"].status.value == "pending"


def test_m4_closed_target_slot_skips_with_closed_hours():
    trip = _trip([_node("e", 12, 9, "morning_tour", hours=CLOSED_TUESDAY), _flight(12)])
    assert _plan(trip) == [
        {
            "node_id": "e",
            "from_date": "2026-10-12",
            "to_date": None,
            "slot": "morning_tour",
            "outcome": "skip",
            "reason": "closed_hours",
        }
    ]


def test_m5_next_day_in_another_city_is_not_offered():
    trip = _trip(
        [_node("e", 12, 9, "morning_tour"), _node("lp", 13, 12, "lunch", region=LPQ), _flight(12)]
    )
    proposal = build_booking_reflow(trip.nodes, "fl", VTE, trip=trip)
    assert "move_next_day" not in proposal["intents"]
    assert proposal["default_intent"] == "conservative"
    assert "move_plan" not in proposal
    assert compute_move_plan(trip, "fl") is None


def test_m6_booking_on_last_trip_day_is_not_offered():
    trip = _trip([_node("e", 14, 9, "morning_tour"), _flight(14)])
    proposal = build_booking_reflow(trip.nodes, "fl", VTE, trip=trip)
    assert "move_next_day" not in proposal["intents"]
    assert proposal["default_intent"] == "conservative"
    assert "move_plan" not in proposal


def test_m7_stale_expected_plan_is_409_and_changes_nothing(client):
    # One move, no chain, so the check does not depend on bumping.
    trip = _trip([_node("e", 12, 9, "morning_tour"), _flight(12)])
    stale = _expected(_plan(trip))
    stale[0]["to_date"] = "2026-10-14"
    db_service.save_trip(trip)
    before = db_service.get_trip(trip.trip_id)
    r = _confirm(client, trip, "move_next_day", stale)
    assert r.status_code == 409
    assert r.json()["detail"]["error"] == "reflow_plan_changed"
    assert r.json()["detail"]["message"] == "Your trip changed. Review the new plan."
    after = db_service.get_trip(trip.trip_id)
    assert after.version == before.version
    assert [n.model_dump() for n in after.nodes] == [n.model_dump() for n in before.nodes]
    # A missing expected_plan is refused the same way.
    missing = _confirm(client, trip, "move_next_day")
    assert missing.status_code == 409


def test_m8_existing_intents_unchanged(client):
    trip = _trip(
        [_node("e", 12, 9, "morning_tour"), _node("x", 13, 9, "morning_tour"), _flight(12)]
    )
    legacy = build_booking_reflow(trip.nodes, "fl", VTE)
    assert set(legacy) == {"booking_node_id", "intents", "default_intent", "days"}
    assert legacy["default_intent"] == "conservative"
    assert "move_next_day" not in legacy["intents"]
    offered = build_booking_reflow(trip.nodes, "fl", VTE, trip=trip)
    assert offered["intents"][1:] == legacy["intents"]
    assert offered["days"] == legacy["days"]
    nodes = [n.model_copy(deep=True) for n in trip.nodes]
    assert apply_booking_reflow(nodes, "fl", "conservative", VTE) == ["e"]
    db_service.save_trip(trip)
    r = _confirm(client, trip, "conservative")
    assert r.status_code == 200, r.text
    _stored_trip, by_id = _stored(trip.trip_id)
    assert by_id["e"].status.value == "skipped"
    assert _local_date(by_id["e"]) == "2026-10-12"
    assert _local_date(by_id["x"]) == "2026-10-13"
