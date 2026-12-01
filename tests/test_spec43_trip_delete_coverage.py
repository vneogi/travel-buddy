"""SPEC-43 / SPEC-16: single-trip delete covers every trip-scoped table (TDC1-TDC5).

Test-only guard. Reads the schema from supabase/migrations/*.sql on disk (no
database, no network) and checks it against TRIP_DELETE_STEPS, so a future
migration that adds a trip_id table without a delete step fails CI.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from services.trip_delete import TRIP_DELETE_STEPS, run_trip_delete

REPO_ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = REPO_ROOT / "supabase" / "migrations"

# Trip-scoped tables deliberately not deleted by TRIP_DELETE_STEPS. Empty today.
TRIP_DELETE_EXEMPT: frozenset = frozenset()
# The one known step keyed by party, not by trip_id.
KEYED_BY_PARTY = "party_member"

_CREATE_RE = re.compile(r"^\s*CREATE TABLE IF NOT EXISTS\s+(\w+)\s*\(", re.IGNORECASE)
_TRIP_ID_RE = re.compile(r"^\s*trip_id\b", re.IGNORECASE)


def trip_id_tables(migrations_dir: Path) -> set:
    """Tables whose CREATE TABLE IF NOT EXISTS block has a trip_id column line."""
    tables: set = set()
    for path in sorted(Path(migrations_dir).glob("*.sql")):
        current = None
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.lstrip().startswith("--"):
                continue
            created = _CREATE_RE.match(line)
            if created:
                current = created.group(1).lower()
                continue
            if current is None:
                continue
            if line.lstrip().startswith(");"):
                current = None
            elif _TRIP_ID_RE.match(line):
                tables.add(current)
    return tables


@pytest.fixture
def migrations_dir(tmp_path) -> Path:
    # R17c sabotage: a throw-away fixture adds a trip_id table in a temp dir only.
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        (tmp_path / path.name).write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "9999_r17c_fake.sql").write_text(
        "CREATE TABLE IF NOT EXISTS trip_r17c_fake (\n    id UUID PRIMARY KEY,\n    trip_id TEXT\n);\n",
        encoding="utf-8",
    )
    return tmp_path


def test_parser_finds_the_known_trip_scoped_tables():
    assert trip_id_tables(MIGRATIONS_DIR) >= {
        "event_log",
        "signal",
        "trip_party",
        "trip_edge",
        "trip_node",
        "trip_command",
        "trip_states",
    }


def test_tdc1_every_trip_id_table_has_a_delete_step(migrations_dir):
    uncovered = sorted(trip_id_tables(migrations_dir) - set(TRIP_DELETE_STEPS) - TRIP_DELETE_EXEMPT)
    assert not uncovered, f"trip_id tables with no delete step: {uncovered}"


def test_tdc2_every_delete_step_is_a_trip_id_table_or_party_member(migrations_dir):
    allowed = trip_id_tables(migrations_dir) | {KEYED_BY_PARTY}
    unexpected = [step for step in TRIP_DELETE_STEPS if step not in allowed]
    assert not unexpected, f"unexpected delete steps: {unexpected}"


def test_tdc3_children_are_deleted_before_their_parents():
    order = list(TRIP_DELETE_STEPS)
    pos = {table: order.index(table) for table in order}
    for child, parent in (
        ("party_member", "trip_party"),
        ("trip_edge", "trip_states"),
        ("trip_node", "trip_states"),
        ("trip_command", "trip_states"),
        ("signal", "trip_states"),
        ("event_log", "trip_states"),
    ):
        assert child in pos and parent in pos, (child, parent)
        assert pos[child] < pos[parent], f"{child} must be deleted before {parent}"
    assert order[-1] == "trip_states", "trip_states must be the last step"


class _FakeStore:
    """In-memory rows per step table; party_member rows are keyed by party_id."""

    def __init__(self):
        self.rows = {table: [] for table in TRIP_DELETE_STEPS}
        self.calls = []

    def seed(self, user_id, trip_id):
        party_id = f"party-{trip_id}"
        for table in TRIP_DELETE_STEPS:
            if table == KEYED_BY_PARTY:
                self.rows[table] += [
                    {"party_id": party_id, "name": "m1"},
                    {"party_id": party_id, "name": "m2"},
                ]
            elif table == "trip_party":
                self.rows[table].append({"party_id": party_id, "trip_id": trip_id})
            else:
                self.rows[table].append({"trip_id": trip_id, "user_id": user_id})

    def owner_of(self, trip_id):
        for row in self.rows["trip_states"]:
            if row["trip_id"] == trip_id:
                return row["user_id"]
        return None

    def _party_ids(self, trip_id):
        return {r["party_id"] for r in self.rows["trip_party"] if r["trip_id"] == trip_id}

    def delete_rows(self, table, user_id, trip_id):
        self.calls.append(table)
        before = len(self.rows[table])
        if table == KEYED_BY_PARTY:
            parties = self._party_ids(trip_id)
            self.rows[table] = [r for r in self.rows[table] if r["party_id"] not in parties]
        else:
            self.rows[table] = [r for r in self.rows[table] if r["trip_id"] != trip_id]
        return before - len(self.rows[table])

    def count(self, table, trip_id):
        if table == KEYED_BY_PARTY:
            return sum(1 for r in self.rows[table] if r["party_id"] == f"party-{trip_id}")
        return sum(1 for r in self.rows[table] if r["trip_id"] == trip_id)


def test_tdc4_deleting_trip_a_leaves_no_a_rows_and_every_b_row():
    store = _FakeStore()
    store.seed("user-1", "trip-A")
    store.seed("user-1", "trip-B")
    b_before = {table: store.count(table, "trip-B") for table in TRIP_DELETE_STEPS}
    assert all(store.count(table, "trip-A") > 0 for table in TRIP_DELETE_STEPS)
    assert run_trip_delete(store.owner_of, store.delete_rows, "user-1", "trip-A") is True
    assert {t: store.count(t, "trip-A") for t in TRIP_DELETE_STEPS} == {
        t: 0 for t in TRIP_DELETE_STEPS
    }
    assert {t: store.count(t, "trip-B") for t in TRIP_DELETE_STEPS} == b_before
    assert store.calls == list(TRIP_DELETE_STEPS)


@pytest.mark.parametrize("failing_step", list(TRIP_DELETE_STEPS))
def test_tdc5_a_step_that_raises_stops_the_later_steps(failing_step):
    store = _FakeStore()
    store.seed("user-1", "trip-A")
    real = store.delete_rows

    def delete_rows(table, user_id, trip_id):
        if table == failing_step:
            store.calls.append(table)
            raise RuntimeError("simulated failure")
        return real(table, user_id, trip_id)

    with pytest.raises(RuntimeError, match="simulated failure"):
        run_trip_delete(store.owner_of, delete_rows, "user-1", "trip-A")
    index = TRIP_DELETE_STEPS.index(failing_step)
    assert store.calls == list(TRIP_DELETE_STEPS[: index + 1])
    for later in TRIP_DELETE_STEPS[index:]:
        assert store.count(later, "trip-A") > 0, f"{later} was deleted after {failing_step} failed"
