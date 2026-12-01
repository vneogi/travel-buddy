"""SPEC-59: venue signal table, provisioned and switched off (VS1 to VS4).

Static checks on migration 0028 and the config. No live Postgres here; the
CI postgres-proof job applies every migration to a real Postgres.
"""

from __future__ import annotations

import re
from pathlib import Path

from config import interests
from config.data_rights import RIGHTS_MAP, stale, unclassified, walk_created_tables

REPO_ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = REPO_ROOT / "supabase" / "migrations"
MIGRATION_0028 = MIGRATIONS_DIR / "0028_spec59_venue_signal.sql"


def _sql() -> str:
    text = MIGRATION_0028.read_text(encoding="utf-8")
    text = "\n".join(line.split("--", 1)[0] for line in text.splitlines())
    return re.sub(r"\s+", " ", text).strip().lower()


def test_vs1_rls_enabled_forced_revoked_and_service_role_granted():
    sql = _sql()
    assert "alter table venue_signal enable row level security;" in sql
    assert "alter table venue_signal force row level security;" in sql
    assert "revoke all on table venue_signal from public, anon, authenticated;" in sql
    assert "grant all on table venue_signal to service_role;" in sql
    assert not re.search(
        r"grant [^;]* on table venue_signal to [^;]*(anon|authenticated|public)", sql
    )
    assert "create policy" not in sql
    assert MIGRATION_0028.read_text(encoding="utf-8").isascii()


def test_vs2_source_is_first_party_only_and_licence_ref_required():
    sql = _sql()
    m = re.search(r"source text not null check \(source in \(([^)]*)\)\)", sql)
    assert m, "source CHECK not found"
    assert set(re.findall(r"'([^']+)'", m.group(1))) == {
        "first_party_curation",
        "first_party_users",
    }
    assert "google" not in sql
    assert "licence_ref text not null check (length(btrim(licence_ref)) > 0)" in sql
    for column in ("user_id", "party_id", "identity_id", "owner_id"):
        assert column not in sql, column


def test_vs3_venue_signal_classified_like_venues_rag_and_rights_checks_pass():
    entry = RIGHTS_MAP["venue_signal"]
    assert entry["identity"] == "none"
    assert entry["retention"] == "not_applicable"
    assert entry["note"] == "Venue signal aggregate; no traveller column."
    assert set(entry) == set(RIGHTS_MAP["venues_rag"])
    created = walk_created_tables(MIGRATIONS_DIR)
    assert "venue_signal" in created
    assert unclassified(created, RIGHTS_MAP) == set()
    assert stale(created, RIGHTS_MAP) == set()


CURATION_MODULE = "services/venue_signal_curation.py"


def test_vs4_flag_is_false_and_no_service_or_router_mentions_venue_signal():
    assert interests.VENUE_SIGNALS_LIVE is False
    offenders = [
        path.relative_to(REPO_ROOT).as_posix()
        for folder in ("services", "routers")
        for path in (REPO_ROOT / folder).rglob("*.py")
        if "venue_signal" in path.read_text(encoding="utf-8")
    ]
    # Loader amendment: only the curation writer may mention it, and it never reads it.
    assert [p for p in offenders if p != CURATION_MODULE] == []
    module = (REPO_ROOT / CURATION_MODULE).read_text(encoding="utf-8")
    assert not re.search(r"venue_signal[\"']\s*\)\s*\.\s*select\s*\(", module)
