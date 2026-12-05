"""SPEC-43 Gap 4: retention dry-run report script (RP1 to RP8).

The script reports only. Tests use the in-memory retention backend or the
fake Supabase client from tests/test_spec43_g4_retention_supabase.py, a fixed
clock, and no network.
"""

from __future__ import annotations

import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

from services.data_rights_retention import POLICIES, InMemoryRetentionBackend, cutoff_for
from tests.test_spec43_g4_retention_supabase import SECRET, FakeClient

REPO_ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "retention_report", REPO_ROOT / "scripts" / "retention_report.py"
)
report = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(report)

NOW = datetime(2026, 12, 5, 9, 30, 0, tzinfo=timezone.utc)
OLD = NOW - timedelta(days=400)
FRESH = NOW - timedelta(days=10)
URL_SENTINEL = "https://sentinel-rp.supabase.co"
KEY_SENTINEL = "key-SENTINEL-RP-9d1e"


def _clock():
    return NOW


def _seed_rows():
    return {
        "signal": [
            {"signal_id": "sig-ID-SENTINEL-1", "captured_at": OLD, "user_id": "user-SENTINEL-1"},
            {"signal_id": "sig-ID-SENTINEL-2", "captured_at": OLD, "user_id": "user-SENTINEL-2"},
            {"signal_id": "sig-ID-SENTINEL-3", "captured_at": FRESH, "user_id": "user-SENTINEL-3"},
            {"signal_id": "sig-ID-SENTINEL-4", "captured_at": None, "user_id": "user-SENTINEL-4"},
        ],
        "cached_responses": [
            {
                "cache_id": "cache-ID-SENTINEL-1",
                "expires_at": NOW - timedelta(hours=1),
                "query_text": "TEXT-SENTINEL private question",
            },
            {
                "cache_id": "cache-ID-SENTINEL-2",
                "expires_at": NOW + timedelta(hours=5),
                "query_text": "TEXT-SENTINEL another question",
            },
        ],
    }


def _fake_client():
    client = FakeClient()
    for table, rows in _seed_rows().items():
        for row in rows:
            client.seed(table, row)
    return client


def _run_memory(backend, capsys, argv=None):
    code = report.main(
        argv or [], client_factory=lambda: None, clock=_clock, backend_factory=lambda c: backend
    )
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _line(out, table):
    [line] = [x for x in out.splitlines() if x.startswith(f"{table}: ")]
    return line


def test_rp1_report_counts_per_table_and_deletes_nothing(capsys):
    backend = InMemoryRetentionBackend(_seed_rows())
    before = {t: [dict(r) for r in rows] for t, rows in backend.tables.items()}
    code, out, _ = _run_memory(backend, capsys)
    assert code == 0
    assert "candidates 2 invalid 1 deleted 0" in _line(out, "signal")
    assert "candidates 1 invalid 0 deleted 0" in _line(out, "cached_responses")
    assert out.splitlines()[-1] == "DRY RUN: nothing was deleted."
    assert backend.tables == before


class _DeleteRaises(InMemoryRetentionBackend):
    def delete_expired(self, policy, cutoff, limit):
        raise RuntimeError("delete must never be called by the report")


def test_rp2_report_never_calls_delete(capsys):
    code, out, err = _run_memory(_DeleteRaises(_seed_rows()), capsys)
    assert code == 0, err
    assert "candidates 2" in _line(out, "signal")
    assert out.splitlines()[-1] == "DRY RUN: nothing was deleted."


def test_rp3_apply_and_delete_flags_are_usage_errors(capsys):
    for flag in ("--apply", "--delete"):
        code = report.main(
            [flag],
            client_factory=lambda: None,
            clock=_clock,
            backend_factory=lambda c: InMemoryRetentionBackend(),
        )
        err = capsys.readouterr().err
        assert code == 2, flag
        assert "unrecognized arguments" in err, flag


def test_rp4_missing_env_exits_2_names_variables_and_shows_no_value(monkeypatch, capsys):
    for missing, present, value in (
        ("TB_SUPABASE_URL", "TB_SUPABASE_KEY", KEY_SENTINEL),
        ("TB_SUPABASE_KEY", "TB_SUPABASE_URL", URL_SENTINEL),
    ):
        monkeypatch.delenv(missing, raising=False)
        monkeypatch.setenv(present, value)
        code = report.main([], clock=_clock)
        captured = capsys.readouterr()
        text = captured.out + captured.err
        assert code == 2, missing
        assert "TB_SUPABASE_URL" in text and "TB_SUPABASE_KEY" in text
        assert value not in text


def test_rp5_output_carries_no_user_id_row_id_text_url_or_key(monkeypatch, capsys):
    monkeypatch.setenv("TB_SUPABASE_URL", URL_SENTINEL)
    monkeypatch.setenv("TB_SUPABASE_KEY", KEY_SENTINEL)
    client = _fake_client()
    code = report.main([], client_factory=lambda: client, clock=_clock)
    captured = capsys.readouterr()
    text = captured.out + captured.err
    assert code == 0, text
    assert "candidates 2" in _line(captured.out, "signal")
    for sentinel in ("SENTINEL", URL_SENTINEL, KEY_SENTINEL, "sig-ID", "cache-ID", "user-"):
        assert sentinel not in text, sentinel


def test_rp6_supabase_path_issues_count_queries_only(capsys):
    client = _fake_client()
    code = report.main([], client_factory=lambda: client, clock=_clock)
    capsys.readouterr()
    assert code == 0
    assert client.ops, "the report made no query"
    assert all(op["op"] == "select" and op["count"] == "exact" for op in client.ops)
    assert [op for op in client.ops if op["op"] == "delete"] == []
    assert len(client.store["signal"]) == 4 and len(client.store["cached_responses"]) == 2


def test_rp7_printed_cutoffs_match_cutoff_for_with_a_fixed_clock(capsys):
    code, out, _ = _run_memory(InMemoryRetentionBackend(), capsys)
    assert code == 0
    for policy in POLICIES:
        assert f"cutoff {cutoff_for(policy, NOW).isoformat()} " in _line(out, policy.table)
    assert f"cutoff {(NOW - timedelta(days=365)).isoformat()} " in _line(out, "signal")
    assert f"cutoff {NOW.isoformat()} " in _line(out, "cached_responses")


def test_rp8_backend_error_prints_only_the_code_and_exits_1(capsys):
    client = FakeClient(fail_on={"select"})
    code = report.main([], client_factory=lambda: client, clock=_clock)
    captured = capsys.readouterr()
    assert code == 1
    assert captured.err.strip() == "retention report failed: retention_count_failed"
    assert captured.out == ""
    assert SECRET not in captured.out + captured.err
