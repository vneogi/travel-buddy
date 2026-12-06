"""SPEC-24 slice 3: merge_identity on real PostgreSQL (migration 0030).

Same pattern and skip rule as tests/test_spec44_pg_transaction.py: runs only
when TB_SPEC44_PG_DSN points to a database with every migration applied.
Sentinel ids only.
"""

from __future__ import annotations

import os
import uuid

import pytest

PG_DSN = os.environ.get("TB_SPEC44_PG_DSN")
pytestmark = pytest.mark.skipif(
    not PG_DSN,
    reason="TB_SPEC44_PG_DSN not set; ephemeral PostgreSQL proofs skipped",
)

HASH = "0" * 64


def _connect():
    import psycopg2
    import psycopg2.extras

    conn = psycopg2.connect(PG_DSN)
    conn.autocommit = False
    psycopg2.extras.register_default_jsonb(conn)
    return conn


def _service_role(cur):
    cur.execute("SELECT set_config('request.jwt.claims', %s, true)", ('{"role":"service_role"}',))


def _seed(conn, *, conflict=False):
    source, target = str(uuid.uuid4()), str(uuid.uuid4())
    trip_s, trip_t = str(uuid.uuid4()), str(uuid.uuid4())
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO user_tiers (user_id, tier_status, daily_reroute_count, max_daily_reroutes)"
            " VALUES (%s, 'pro', 3, 5), (%s, 'free', 1, 7)",
            (source, target),
        )
        cur.execute(
            "INSERT INTO trip_states (trip_id, user_id, state_json) VALUES (%s, %s, '{}'), (%s, %s, '{}')",
            (trip_s, source, trip_t, target),
        )
        cur.execute(
            "INSERT INTO event_log (user_id, trip_id, event_type) VALUES (%s, %s, 'node_added')",
            (source, trip_s),
        )
        cur.execute(
            "INSERT INTO trip_command (command_id, user_id, trip_id, command_type, payload_hash, outcome)"
            " VALUES ('cmd-s', %s, %s, 'add', %s, '{}')",
            (source, trip_s, HASH),
        )
        if conflict:
            cur.execute(
                "INSERT INTO trip_command (command_id, user_id, trip_id, command_type, payload_hash, outcome)"
                " VALUES ('cmd-s', %s, %s, 'add', %s, '{}')",
                (target, trip_t, HASH),
            )
    conn.commit()
    return source, target, trip_s


def _merge(conn, source, target, merge_id):
    with conn.cursor() as cur:
        _service_role(cur)
        cur.execute("SELECT merge_identity(%s, %s, %s, 'owner_script')", (source, target, merge_id))
        moved = cur.fetchone()[0]
    conn.commit()
    return moved


def _scalar(conn, sql, params):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()[0]


def _merge_events(conn, merge_id):
    return _scalar(
        conn,
        "SELECT count(*) FROM event_log WHERE event_type = 'identity_merged'"
        " AND event_payload->>'merge_id' = %s",
        (merge_id,),
    )


def test_apply_runs_the_function_end_to_end_on_seeded_rows():
    conn = _connect()
    try:
        source, target, trip_s = _seed(conn)
        merge_id = str(uuid.uuid4())
        moved = _merge(conn, source, target, merge_id)
        assert moved["trip_states"] == 1
        assert moved["event_log"] == 1
        assert moved["trip_command"] == 1
        assert (
            _scalar(conn, "SELECT user_id::TEXT FROM trip_states WHERE trip_id = %s", (trip_s,))
            == target
        )
        assert (
            _scalar(conn, "SELECT tier_status FROM user_tiers WHERE user_id = %s", (target,))
            == "pro"
        )
        assert (
            _scalar(conn, "SELECT max_daily_reroutes FROM user_tiers WHERE user_id = %s", (target,))
            == 7
        )
        assert _scalar(conn, "SELECT count(*) FROM user_tiers WHERE user_id = %s", (source,)) == 1
        assert _merge_events(conn, merge_id) == 1
        assert (
            _scalar(
                conn,
                "SELECT user_id::TEXT FROM event_log WHERE event_type = 'identity_merged'"
                " AND event_payload->>'merge_id' = %s",
                (merge_id,),
            )
            == target
        )
    finally:
        conn.close()


def test_retry_with_the_same_merge_id_is_idempotent():
    conn = _connect()
    try:
        source, target, _ = _seed(conn)
        merge_id = str(uuid.uuid4())
        first = _merge(conn, source, target, merge_id)
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO event_log (user_id, trip_id, event_type) VALUES (%s, NULL, 'late')",
                (source,),
            )
        conn.commit()
        again = _merge(conn, source, target, merge_id)
        assert again == first
        assert _merge_events(conn, merge_id) == 1
        # The late row under the old identity was not moved by the retry.
        assert _scalar(conn, "SELECT count(*) FROM event_log WHERE user_id = %s", (source,)) == 1
    finally:
        conn.close()


def test_a_conflict_mid_merge_raises_merge_conflict_and_leaves_no_partial_rewrite():
    import psycopg2

    conn = _connect()
    try:
        source, target, trip_s = _seed(conn, conflict=True)
        merge_id = str(uuid.uuid4())
        with pytest.raises(psycopg2.Error) as err:
            _merge(conn, source, target, merge_id)
        assert "merge_conflict" in str(err.value)
        conn.rollback()
        # event_log is rewritten before trip_command; it must have rolled back.
        assert _scalar(conn, "SELECT count(*) FROM event_log WHERE user_id = %s", (source,)) == 1
        assert (
            _scalar(conn, "SELECT user_id::TEXT FROM trip_states WHERE trip_id = %s", (trip_s,))
            == source
        )
        assert (
            _scalar(conn, "SELECT tier_status FROM user_tiers WHERE user_id = %s", (target,))
            == "free"
        )
        assert _merge_events(conn, merge_id) == 0
    finally:
        conn.close()
