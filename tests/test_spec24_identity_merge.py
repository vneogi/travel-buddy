"""SPEC-24 slice 3: identity merge core, in memory (IM1 to IM9) and wiring guard.

Sentinel ids only. No database, no network.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path

import pytest

from config.data_rights import RIGHTS_MAP, strip_sql_comments
from services import identity_merge as merge_module
from services.identity_merge import (
    MERGE_EVENT,
    InMemoryMergeBackend,
    MergeError,
    execute,
    plan,
    rewrite_tables,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
MIGRATION = REPO_ROOT / "supabase" / "migrations" / "0030_spec24_merge_identity.sql"

SOURCE = "00000000-0000-4000-8000-00000000a001"
TARGET = "00000000-0000-4000-8000-00000000b002"
OTHER = "00000000-0000-4000-8000-00000000c003"
MERGE_ID = "00000000-0000-4000-8000-0000000000e1"
MERGE_ID_2 = "00000000-0000-4000-8000-0000000000e2"
TRIP_S = "00000000-0000-4000-8000-0000000000f1"
TRIP_T = "00000000-0000-4000-8000-0000000000f2"


def _tier(user_id, tier="free", used=0, cap=5):
    return {
        "user_id": user_id,
        "tier_status": tier,
        "daily_reroute_count": used,
        "max_daily_reroutes": cap,
    }


def _seed(**tiers):
    """Rows in every direct table for SOURCE, one row for TARGET and OTHER."""
    tables = {
        "user_tiers": [
            _tier(SOURCE, **tiers.get("source", {})),
            _tier(TARGET, **tiers.get("target", {})),
            _tier(OTHER),
        ],
        "trip_states": [
            {"trip_id": TRIP_S, "user_id": SOURCE},
            {"trip_id": TRIP_T, "user_id": TARGET},
        ],
        "event_log": [
            {"user_id": SOURCE, "trip_id": TRIP_S, "event_type": "node_added", "event_payload": {}},
            {"user_id": OTHER, "trip_id": None, "event_type": "node_added", "event_payload": {}},
        ],
        "consent_grant": [{"user_id": SOURCE, "purpose": "analytics"}],
        "consent_deletion_request": [{"user_id": SOURCE, "purpose": "analytics"}],
        "signal": [{"user_id": SOURCE, "signal_id": "s1"}, {"user_id": SOURCE, "signal_id": "s2"}],
        "trip_command": [
            {"user_id": SOURCE, "command_id": "cmd-1", "trip_id": TRIP_S},
            {"user_id": TARGET, "command_id": "cmd-2", "trip_id": TRIP_T},
        ],
        "trip_node": [{"trip_id": TRIP_S, "node_id": "n1"}, {"trip_id": TRIP_T, "node_id": "n2"}],
    }
    return InMemoryMergeBackend(tables)


EXPECTED = {
    "consent_deletion_request": 1,
    "consent_grant": 1,
    "event_log": 1,
    "signal": 2,
    "trip_command": 1,
    "trip_states": 1,
}


def _owner(backend, table, **match):
    return [
        r["user_id"] for r in backend.tables[table] if all(r.get(k) == v for k, v in match.items())
    ]


def _merge_events(backend):
    return [r for r in backend.tables["event_log"] if r.get("event_type") == MERGE_EVENT]


def test_im1_dry_run_moves_nothing_and_reports_counts_per_table():
    backend = _seed()
    before = copy.deepcopy(backend.tables)
    counts = plan(SOURCE, TARGET, backend)
    assert counts == EXPECTED
    assert set(counts) == set(rewrite_tables())
    assert backend.tables == before


def test_im2_execute_moves_every_direct_table_and_trip_children_follow():
    backend = _seed()
    moved = execute(SOURCE, TARGET, MERGE_ID, "owner_script", backend)
    assert moved == EXPECTED
    for table in rewrite_tables():
        assert backend.count_rows(table, SOURCE) == 0, table
    assert _owner(backend, "trip_states", trip_id=TRIP_S) == [TARGET]
    # Trip children are keyed by trip, so they follow it without a rewrite.
    assert {r["trip_id"] for r in backend.tables["trip_node"]} == {TRIP_S, TRIP_T}
    assert _owner(backend, "event_log", event_type="node_added") == [TARGET, OTHER]


def test_im3_retry_with_the_same_merge_id_returns_the_same_counts_and_changes_nothing():
    backend = _seed()
    first = execute(SOURCE, TARGET, MERGE_ID, "owner_script", backend)
    # A late row under the old identity must not move on a retry.
    backend.tables["signal"].append({"user_id": SOURCE, "signal_id": "late"})
    after_first = copy.deepcopy(backend.tables)
    again = execute(SOURCE, TARGET, MERGE_ID, "owner_script", backend)
    assert again == first
    assert backend.tables == after_first
    assert len(_merge_events(backend)) == 1


def test_im4_a_second_merge_of_the_same_source_fails_already_merged():
    backend = _seed()
    execute(SOURCE, TARGET, MERGE_ID, "owner_script", backend)
    before = copy.deepcopy(backend.tables)
    with pytest.raises(MergeError) as err:
        execute(SOURCE, OTHER, MERGE_ID_2, "owner_script", backend)
    assert err.value.code == "already_merged"
    assert backend.tables == before


@pytest.mark.parametrize(
    "source, target, tombstones, code",
    [
        (SOURCE, SOURCE, (), "same_identity"),
        (SOURCE, "00000000-0000-4000-8000-0000000000d4", (), "target_missing"),
        (SOURCE, TARGET, (SOURCE,), "tombstoned"),
        (SOURCE, TARGET, (TARGET,), "tombstoned"),
    ],
)
def test_im5_refusals(source, target, tombstones, code):
    backend = _seed()
    backend.tombstones = set(tombstones)
    before = copy.deepcopy(backend.tables)
    with pytest.raises(MergeError) as err:
        execute(source, target, MERGE_ID, "owner_script", backend)
    assert err.value.code == code
    assert backend.tables == before


def test_im6_tier_and_quota_take_the_maximum_and_the_source_tier_row_stays():
    backend = _seed(
        source={"tier": "pro", "used": 4, "cap": 5},
        target={"tier": "free", "used": 1, "cap": 9},
    )
    execute(SOURCE, TARGET, MERGE_ID, "owner_script", backend)
    tiers = {r["user_id"]: r for r in backend.tables["user_tiers"]}
    assert tiers[TARGET]["tier_status"] == "pro"
    assert tiers[TARGET]["daily_reroute_count"] == 4
    assert tiers[TARGET]["max_daily_reroutes"] == 9
    assert SOURCE in tiers  # the source user_tiers row stays


def test_im7_an_identity_merged_event_is_recorded_under_the_target():
    backend = _seed()
    moved = execute(SOURCE, TARGET, MERGE_ID, "owner_script", backend)
    events = _merge_events(backend)
    assert len(events) == 1
    event = events[0]
    assert event["user_id"] == TARGET
    assert event["trip_id"] is None
    payload = event["event_payload"]
    assert payload["source_user_id"] == SOURCE
    assert payload["target_user_id"] == TARGET
    assert payload["merge_id"] == MERGE_ID
    assert payload["method"] == "owner_script"
    assert payload["moved"] == moved


def _sql_rewrite_tables():
    text = strip_sql_comments(MIGRATION.read_text(encoding="utf-8"))
    return set(re.findall(r"(?i)\bUPDATE\s+(\w+)\s+SET\s+user_id\b", text))


def _registry_direct(rights):
    return {t for t, e in rights.items() if e["identity"] == "direct_user_id"} - {"user_tiers"}


def test_im8_schema_guard_rewrite_set_equals_the_registry_direct_set():
    direct = _registry_direct(RIGHTS_MAP)
    assert set(rewrite_tables()) == direct
    assert _sql_rewrite_tables() == direct
    # A new direct_user_id table that the function does not rewrite fails here.
    added = dict(RIGHTS_MAP, synthetic_new_table={"identity": "direct_user_id"})
    assert set(rewrite_tables(added)) != _sql_rewrite_tables()


def test_im9_a_unique_key_collision_raises_merge_conflict_and_changes_nothing():
    backend = _seed()
    # TARGET already has the same trip_command key as SOURCE.
    backend.tables["trip_command"].append(
        {"user_id": TARGET, "command_id": "cmd-1", "trip_id": TRIP_T}
    )
    before = copy.deepcopy(backend.tables)
    with pytest.raises(MergeError) as err:
        execute(SOURCE, TARGET, MERGE_ID, "owner_script", backend)
    assert err.value.code == "merge_conflict"
    assert backend.tables == before
    assert _merge_events(backend) == []


def test_merge_module_is_not_wired_to_any_route_scheduler_or_main():
    module_path = Path(merge_module.__file__).resolve()
    skip_parts = {"tests", ".git", "node_modules", ".venv", "venv", "build", "mobile"}
    offenders = []
    for path in REPO_ROOT.rglob("*.py"):
        resolved = path.resolve()
        if resolved == module_path:
            continue
        rel = resolved.relative_to(REPO_ROOT.resolve())
        if skip_parts & set(rel.parts) or any(p.startswith(".") for p in rel.parts):
            continue
        if "identity_merge" in path.read_text(encoding="utf-8", errors="ignore"):
            offenders.append(str(rel))
    assert offenders == []
