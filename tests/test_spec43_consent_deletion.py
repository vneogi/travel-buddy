"""SPEC-43 Gap 7: executing consent deletion requests, server side (X1 to X10).

In-memory ledger and backends, a fixed clock, and a fake Supabase client that
stores rows and applies the eq / is_ / in_ filters it is given. No network and
no real database.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from config.consent import NOTICE_VERSION
from main import app
from services import consent, consent_deletion, consent_ledger
from services.consent_deletion import (
    InMemoryDeletionBackend,
    SupabaseDeletionBackend,
    execute_pending,
    plan,
)
from services.consent_ledger import InMemoryConsentLedger
from tests.conftest import auth

pytestmark = pytest.mark.real_consent

client = TestClient(app)
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
EARLIER = NOW - timedelta(days=1)
PERSONALIZATION = {
    "user_loved",
    "dish_loved",
    "dish_ordered",
    "reroute_accepted",
    "reroute_rejected",
}
ALLOWED_TABLES = {"signal_type", "signal", "consent_deletion_request"}


@pytest.fixture(autouse=True)
def world(monkeypatch):
    ledger = InMemoryConsentLedger()
    signals: list = []
    monkeypatch.setattr(consent_ledger, "ledger", ledger)
    monkeypatch.setattr(consent_deletion, "backend", InMemoryDeletionBackend(signals=signals))
    return {"ledger": ledger, "signals": signals}


def _user() -> str:
    return f"x-{uuid.uuid4().hex[:12]}"


def _sig(user: str, key: str, value: str = "v") -> dict:
    return {
        "signal_id": str(uuid.uuid4()),
        "user_id": user,
        "signal_type": key,
        "value_text": value,
    }


def _grant(user: str, purpose: str) -> None:
    body = {"purpose": purpose, "notice_version": NOTICE_VERSION, "locale": "en-GB"}
    resp = client.post("/api/v1/consent/grant", headers=auth(user), json=body)
    assert resp.status_code == 200, resp.text


def _withdraw(user: str, purpose: str):
    return client.post("/api/v1/consent/withdraw", headers=auth(user), json={"purpose": purpose})


def _left(signals: list) -> list:
    return sorted((s["user_id"], s["signal_type"]) for s in signals)


def _requests(ledger, user: str) -> list:
    return [
        (r["purpose"], r["completed_at"] is not None)
        for r in ledger.requests
        if r["user_id"] == user
    ]


class _RaisingBackend(InMemoryDeletionBackend):
    def delete_signals(self, user_id, keys):
        raise RuntimeError("signal delete unavailable")


class _FailingMarkBackend(InMemoryDeletionBackend):
    def mark_completed(self, request_id, now):
        raise RuntimeError("request update unavailable")


class _OrderBackend(InMemoryDeletionBackend):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.calls: list = []

    def delete_signals(self, user_id, keys):
        self.calls.append("delete")
        return super().delete_signals(user_id, keys)

    def mark_completed(self, request_id, now):
        self.calls.append("mark")
        super().mark_completed(request_id, now)


class _Result:
    def __init__(self, data):
        self.data = data


class _Query:
    def __init__(self, fake, table):
        self.fake, self.table, self.op, self.filters, self.payload = fake, table, "select", [], None

    def select(self, *args, **kwargs):
        self.op = "select"
        return self

    def delete(self):
        self.op = "delete"
        return self

    def update(self, payload):
        self.op, self.payload = "update", payload
        return self

    def eq(self, column, value):
        self.filters.append(("eq", column, value))
        return self

    def is_(self, column, value):
        self.filters.append(("is", column, value))
        return self

    def in_(self, column, values):
        self.filters.append(("in", column, list(values)))
        return self

    def order(self, *args, **kwargs):
        return self

    def _match(self, row) -> bool:
        for kind, column, value in self.filters:
            if kind == "eq" and row.get(column) != value:
                return False
            if kind == "is" and value == "null" and row.get(column) is not None:
                return False
            if kind == "in" and row.get(column) not in value:
                return False
        return True

    def execute(self):
        self.fake.calls.append((self.table, self.op, list(self.filters)))
        rows = self.fake.tables.setdefault(self.table, [])
        hit = [r for r in rows if self._match(r)]
        if self.op == "delete":
            gone = {id(r) for r in hit}
            self.fake.tables[self.table] = [r for r in rows if id(r) not in gone]
        if self.op == "update":
            for r in hit:
                r.update(self.payload)
        return _Result([dict(r) for r in hit])


class _FakeSupabase:
    def __init__(self):
        self.calls: list = []
        self.tables = {
            "signal_type": [
                {"signal_type_id": f"st-{k}", "key": k} for k in sorted(consent.SIGNAL_PURPOSE)
            ],
            "signal": [],
            "consent_deletion_request": [],
        }

    def table(self, name):
        return _Query(self, name)

    def add_signal(self, user, key):
        self.tables["signal"].append(
            {"signal_id": str(uuid.uuid4()), "user_id": user, "signal_type_id": f"st-{key}"}
        )

    def add_request(self, user, purpose, when=EARLIER):
        self.tables["consent_deletion_request"].append(
            {
                "request_id": str(uuid.uuid4()),
                "user_id": user,
                "purpose": purpose,
                "requested_at": when.isoformat(),
                "completed_at": None,
            }
        )

    def signal_owners(self):
        return sorted(r["user_id"] for r in self.tables["signal"])


def test_x1_plan_maps_each_purpose_to_its_signal_keys():
    assert plan("personalization") == frozenset(PERSONALIZATION)
    assert plan("analytics") == frozenset({"arrival_delta"})
    assert plan("location") == frozenset()
    assert plan("marketing") == frozenset()
    assert plan(consent.PURPOSE_NECESSARY) == frozenset()


def test_x2_personalization_withdraw_deletes_only_that_users_personalization_rows(world):
    user, other = _user(), _user()
    world["signals"].extend(_sig(user, k) for k in sorted(PERSONALIZATION))
    world["signals"].extend([_sig(user, "session_start"), _sig(user, "arrival_delta")])
    world["signals"].append(_sig(other, "user_loved"))
    _grant(user, "personalization")
    assert _withdraw(user, "personalization").status_code == 200
    assert _left(world["signals"]) == sorted(
        [(user, "session_start"), (user, "arrival_delta"), (other, "user_loved")]
    )
    assert _requests(world["ledger"], user) == [("personalization", True)]


def test_x3_analytics_withdraw_deletes_arrival_delta_only(world):
    user = _user()
    world["signals"].extend([_sig(user, "arrival_delta"), _sig(user, "arrival_delta")])
    world["signals"].extend([_sig(user, "user_loved"), _sig(user, "visited_confirmed")])
    _grant(user, "analytics")
    assert _withdraw(user, "analytics").status_code == 200
    assert _left(world["signals"]) == sorted([(user, "user_loved"), (user, "visited_confirmed")])
    assert _requests(world["ledger"], user) == [("analytics", True)]


def test_x4_completed_at_is_set_only_after_the_delete_succeeds(world, monkeypatch):
    control = _user()
    _grant(control, "analytics")
    normal = _withdraw(control, "analytics")
    assert normal.status_code == 200
    user = _user()
    world["signals"].append(_sig(user, "arrival_delta"))
    monkeypatch.setattr(consent_deletion, "backend", _RaisingBackend(signals=world["signals"]))
    _grant(user, "analytics")
    failed = _withdraw(user, "analytics")
    assert failed.status_code == 200, failed.text
    assert sorted(failed.json()) == sorted(normal.json())
    assert failed.json()["purpose"] == "analytics" and failed.json()["granted"] is False
    assert _requests(world["ledger"], user) == [("analytics", False)]
    assert _left(world["signals"]) == [(user, "arrival_delta")]
    ordered = _OrderBackend(signals=world["signals"])
    result = execute_pending(user, backend=ordered, now=NOW)
    assert ordered.calls == ["delete", "mark"]
    assert result == {"completed": 1, "deleted": 1, "failed": False}
    assert _requests(world["ledger"], user) == [("analytics", True)]


def test_x5_a_later_withdrawal_runs_a_request_left_pending_by_an_earlier_failure(
    world, monkeypatch
):
    user, other = _user(), _user()
    ledger = world["ledger"]
    working = consent_deletion.backend
    world["signals"].extend([_sig(user, "arrival_delta"), _sig(other, "arrival_delta")])
    ledger.record_deletion_request(other, "analytics", now=EARLIER)
    monkeypatch.setattr(consent_deletion, "backend", _FailingMarkBackend(signals=world["signals"]))
    _grant(user, "analytics")
    assert _withdraw(user, "analytics").status_code == 200
    assert _requests(ledger, user) == [("analytics", False)]
    assert client.get("/api/v1/consent", headers=auth(user)).status_code == 200
    assert _requests(ledger, user) == [("analytics", False)]
    monkeypatch.setattr(consent_deletion, "backend", working)
    _grant(user, "marketing")
    assert _withdraw(user, "marketing").status_code == 200
    assert _requests(ledger, user) == [("analytics", True), ("marketing", True)]
    assert _left(world["signals"]) == [(other, "arrival_delta")]
    assert _requests(ledger, other) == [("analytics", False)]


def test_x6_running_the_executor_twice_is_safe(world):
    user = _user()
    world["ledger"].record_deletion_request(user, "analytics", now=EARLIER)
    world["signals"].append(_sig(user, "arrival_delta"))
    first = execute_pending(user, now=NOW)
    assert first == {"completed": 1, "deleted": 1, "failed": False}
    second = execute_pending(user, now=NOW + timedelta(hours=1))
    assert second == {"completed": 0, "deleted": 0, "failed": False}
    [row] = [r for r in world["ledger"].requests if r["user_id"] == user]
    assert row["completed_at"] == NOW


def test_x7_a_request_for_user_a_never_deletes_rows_of_user_b(world):
    user_a, user_b = _user(), _user()
    fake = _FakeSupabase()
    fake.add_request(user_a, "analytics")
    for owner in (user_a, user_b):
        fake.add_signal(owner, "arrival_delta")
        fake.add_signal(owner, "session_start")
    result = execute_pending(user_a, backend=SupabaseDeletionBackend(fake), now=NOW)
    assert result == {"completed": 1, "deleted": 1, "failed": False}
    assert fake.signal_owners() == sorted([user_a, user_b, user_b])
    world["signals"].extend([_sig(user_a, "arrival_delta"), _sig(user_b, "arrival_delta")])
    world["ledger"].record_deletion_request(user_a, "analytics", now=EARLIER)
    execute_pending(user_a, now=NOW)
    assert _left(world["signals"]) == [(user_b, "arrival_delta")]


def test_x8_supabase_backend_filters_by_user_and_touches_only_three_tables():
    user, other = _user(), _user()
    fake = _FakeSupabase()
    fake.add_request(user, "analytics")
    for owner in (user, other):
        fake.add_signal(owner, "arrival_delta")
    result = execute_pending(user, backend=SupabaseDeletionBackend(fake), now=NOW)
    assert result == {"completed": 1, "deleted": 1, "failed": False}
    assert {table for table, _, _ in fake.calls} <= ALLOWED_TABLES
    deletes = [filters for table, op, filters in fake.calls if table == "signal"]
    assert deletes and all(op == "delete" for t, op, _ in fake.calls if t == "signal")
    assert all(("eq", "user_id", user) in filters for filters in deletes)
    assert fake.signal_owners() == [other]
    empty = _FakeSupabase()
    empty.add_request(user, "location")
    empty.add_signal(user, "arrival_delta")
    run = execute_pending(user, backend=SupabaseDeletionBackend(empty), now=NOW)
    assert run == {"completed": 1, "deleted": 0, "failed": False}
    assert [t for t, _, _ in empty.calls if t in {"signal", "signal_type"}] == []
    assert empty.signal_owners() == [user]


def test_x9_location_and_marketing_withdrawals_complete_with_zero_deletes(world):
    user = _user()
    world["signals"].extend(_sig(user, k) for k in sorted(consent.SIGNAL_PURPOSE))
    before = _left(world["signals"])
    for purpose in ("location", "marketing"):
        _grant(user, purpose)
        assert _withdraw(user, purpose).status_code == 200
    assert _requests(world["ledger"], user) == [("location", True), ("marketing", True)]
    assert _left(world["signals"]) == before


def test_x10_withdraw_and_execution_logs_carry_no_user_id_or_signal_value(
    world, monkeypatch, caplog
):
    user = _user()
    secret = "SECRET-VALUE-X10"
    world["signals"].extend([_sig(user, "user_loved", secret), _sig(user, "arrival_delta", secret)])
    caplog.set_level(logging.DEBUG)
    _grant(user, "personalization")
    _withdraw(user, "personalization")
    monkeypatch.setattr(consent_deletion, "backend", _RaisingBackend(signals=world["signals"]))
    _grant(user, "analytics")
    _withdraw(user, "analytics")
    mine = [r for r in caplog.records if r.name.startswith("travelbuddy.consent")]
    outcomes = {getattr(r, "outcome", None) for r in mine if r.getMessage() == "consent_deletion"}
    assert {"completed", "failed"} <= outcomes
    for record in mine:
        text = record.getMessage() + " " + " ".join(str(v) for v in vars(record).values())
        assert user not in text, record.getMessage()
        assert secret not in text, record.getMessage()
