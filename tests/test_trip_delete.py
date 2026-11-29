"""Single-trip delete: DELETE /api/v1/trip/{trip_id} (SPEC-43, owner 2026-11-29).

D1 runs on the in-memory backend (party members live inside the party row,
so seven stores) and on a SupabaseService over a fake client that holds all
eight tables by name. No network, no real database.
"""

from __future__ import annotations

import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app
from services.database_service import DatabaseService
from services.supabase_service import SupabaseService
from tests.conftest import auth

client = TestClient(app)
OWNER = "trip-delete-owner"
OTHER = "trip-delete-other"
EIGHT = (
    "party_member",
    "trip_party",
    "trip_edge",
    "trip_node",
    "trip_command",
    "signal",
    "event_log",
    "trip_states",
)


# --------------------------------------------------------------------- memory


def _seed_memory(db: DatabaseService, user_id: str, trip_id: str) -> None:
    db._trips[trip_id] = {"trip_id": trip_id, "user_id": user_id}
    db._parties[trip_id] = {"trip_id": trip_id, "members": [{"name": "m1"}, {"name": "m2"}]}
    db._trip_nodes[trip_id] = [{"node_id": "n1"}, {"node_id": "n2"}]
    db._trip_edges[trip_id] = [{"from_node_id": "n1", "to_node_id": "n2"}]
    db._trip_commands[(user_id, f"cmd-{trip_id}")] = {
        "command_type": "add_activity",
        "payload_hash": "h",
        "outcome": {"trip_state": {"trip_id": trip_id}},
    }
    db._signals[f"sig-{trip_id}"] = {
        "signal_id": f"sig-{trip_id}",
        "user_id": user_id,
        "trip_id": trip_id,
    }
    db._event_log.append({"event_id": f"ev-{trip_id}", "user_id": user_id, "trip_id": trip_id})


def _memory_rows(db: DatabaseService, trip_id: str) -> dict:
    party = db._parties.get(trip_id)
    return {
        "trip_states": int(trip_id in db._trips),
        "trip_party": int(party is not None),
        "party_member": len((party or {}).get("members") or []),
        "trip_node": len(db._trip_nodes.get(trip_id, [])),
        "trip_edge": len(db._trip_edges.get(trip_id, [])),
        "trip_command": sum(
            1
            for row in db._trip_commands.values()
            if row["outcome"]["trip_state"]["trip_id"] == trip_id
        ),
        "signal": sum(1 for r in db._signals.values() if r["trip_id"] == trip_id),
        "event_log": sum(1 for e in db._event_log if e["trip_id"] == trip_id),
    }


def _delete(trip_id: str, user_id: str = OWNER):
    return client.delete(f"/api/v1/trip/{trip_id}", headers=auth(user_id))


def _fresh_memory():
    db = DatabaseService()
    return db, patch("routers.trip_router.db_service", db)


# ------------------------------------------------------------- supabase fake


class _Result:
    def __init__(self, data):
        self.data = data


class _Query:
    def __init__(self, store: dict, table: str):
        self._store, self._table = store, table
        self._filters, self._delete, self._limit = [], False, None

    def select(self, *_cols):
        return self

    def delete(self):
        self._delete = True
        return self

    def eq(self, col, value):
        self._filters.append(lambda r, c=col, v=value: str(r.get(c)) == str(v))
        return self

    def in_(self, col, values):
        vals = {str(v) for v in values}
        self._filters.append(lambda r, c=col: str(r.get(c)) in vals)
        return self

    def limit(self, n):
        self._limit = n
        return self

    def execute(self):
        rows = self._store.setdefault(self._table, [])
        hit = [r for r in rows if all(f(r) for f in self._filters)]
        if self._delete:
            self._store[self._table] = [r for r in rows if r not in hit]
        return _Result([dict(r) for r in (hit if self._limit is None else hit[: self._limit])])


class _FakeClient:
    def __init__(self):
        self.store: dict = {t: [] for t in EIGHT}

    def table(self, name):
        return _Query(self.store, name)


def _seed_supabase(fake: _FakeClient, user_id: str, trip_id: str) -> None:
    party_id = str(uuid.uuid4())
    s = fake.store
    s["trip_states"].append({"trip_id": trip_id, "user_id": user_id})
    s["trip_party"].append({"party_id": party_id, "trip_id": trip_id})
    s["party_member"].append({"party_id": party_id, "name": "m1"})
    s["trip_node"].append({"trip_id": trip_id, "node_id": "n1"})
    s["trip_edge"].append({"trip_id": trip_id, "from_node_id": "n1"})
    s["trip_command"].append({"trip_id": trip_id, "user_id": user_id, "command_id": "c1"})
    s["signal"].append({"trip_id": trip_id, "user_id": user_id, "signal_id": "s1"})
    s["event_log"].append({"trip_id": trip_id, "user_id": user_id, "event_id": "e1"})


def _supabase_rows(fake: _FakeClient, trip_id: str, party_ids: set) -> dict:
    out = {}
    for table in EIGHT:
        if table == "party_member":
            out[table] = sum(1 for r in fake.store[table] if r["party_id"] in party_ids)
        else:
            out[table] = sum(1 for r in fake.store[table] if str(r.get("trip_id")) == trip_id)
    return out


def _supabase_service(fake: _FakeClient) -> SupabaseService:
    svc = SupabaseService.__new__(SupabaseService)
    svc._client = fake  # same injection as test_spec43_g9_ranking_isolation
    return svc


# ---------------------------------------------------------------------- tests


def test_d1_owner_delete_returns_204_and_leaves_no_rows_in_memory():
    db, patcher = _fresh_memory()
    trip = str(uuid.uuid4())
    _seed_memory(db, OWNER, trip)
    assert all(v > 0 for v in _memory_rows(db, trip).values())
    with patcher:
        resp = _delete(trip)
    assert resp.status_code == 204
    assert resp.content == b""
    assert _memory_rows(db, trip) == {k: 0 for k in _memory_rows(db, trip)}


def test_d1_owner_delete_leaves_no_rows_in_any_of_eight_tables_supabase_fake():
    fake = _FakeClient()
    trip = str(uuid.uuid4())
    _seed_supabase(fake, OWNER, trip)
    party_ids = {r["party_id"] for r in fake.store["trip_party"]}
    assert all(v == 1 for v in _supabase_rows(fake, trip, party_ids).values())
    with patch("routers.trip_router.db_service", _supabase_service(fake)):
        resp = _delete(trip)
    assert resp.status_code == 204
    assert _supabase_rows(fake, trip, party_ids) == {t: 0 for t in EIGHT}


def test_d2_other_users_delete_returns_404_and_trip_is_untouched():
    db, patcher = _fresh_memory()
    trip = str(uuid.uuid4())
    _seed_memory(db, OWNER, trip)
    before = _memory_rows(db, trip)
    with patcher:
        resp = _delete(trip, user_id=OTHER)
    assert resp.status_code == 404
    assert resp.json() == {"detail": "trip_not_found"}
    assert _memory_rows(db, trip) == before


def test_d3_second_delete_of_same_trip_returns_404_with_same_body():
    db, patcher = _fresh_memory()
    trip = str(uuid.uuid4())
    _seed_memory(db, OWNER, trip)
    with patcher:
        assert _delete(trip).status_code == 204
        again = _delete(trip)
        missing = _delete(str(uuid.uuid4()))
    assert again.status_code == 404
    assert again.json() == {"detail": "trip_not_found"}
    assert missing.json() == again.json()


def test_d4_owners_other_trip_is_untouched():
    db, patcher = _fresh_memory()
    gone, kept = str(uuid.uuid4()), str(uuid.uuid4())
    _seed_memory(db, OWNER, gone)
    _seed_memory(db, OWNER, kept)
    before = _memory_rows(db, kept)
    with patcher:
        assert _delete(gone).status_code == 204
    assert _memory_rows(db, kept) == before


def test_d5_event_log_rows_for_deleted_trip_are_gone_other_trip_rows_remain():
    db, patcher = _fresh_memory()
    gone, kept = str(uuid.uuid4()), str(uuid.uuid4())
    _seed_memory(db, OWNER, gone)
    _seed_memory(db, OWNER, kept)
    db.log_event(OWNER, gone, "add_activity")
    db.log_event(OWNER, kept, "add_activity")
    with patcher:
        assert _delete(gone).status_code == 204
    trips = [e["trip_id"] for e in db._event_log]
    assert gone not in trips
    assert trips.count(kept) == 2
    # The delete itself writes no event_log row.
    assert all(e["trip_id"] != gone for e in db._event_log)


def test_d6_failure_on_step_four_stops_later_steps_and_returns_500():
    db, patcher = _fresh_memory()
    trip = str(uuid.uuid4())
    _seed_memory(db, OWNER, trip)
    real = db._delete_trip_rows
    calls = []

    def failing(table, user_id, trip_id):
        calls.append(table)
        if table == "trip_node":
            raise RuntimeError("simulated failure")
        return real(table, user_id, trip_id)

    db._delete_trip_rows = failing
    with patcher:
        resp = _delete(trip)
    assert resp.status_code == 500
    assert resp.json()["detail"] == "Internal server error"
    assert calls == ["party_member", "trip_party", "trip_edge", "trip_node"]
    rows = _memory_rows(db, trip)
    assert rows["trip_states"] == 1
    assert rows["trip_command"] == 1 and rows["signal"] == 1 and rows["event_log"] == 1
