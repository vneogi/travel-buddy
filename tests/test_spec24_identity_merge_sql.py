"""SPEC-24 slice 3: static checks on migration 0030 (merge_identity).

The function rewrites user_id in every direct_user_id table from the registry
except user_tiers, writes no other traveller table, and the migration has no
DROP and no DELETE. Reads the SQL file only.
"""

from __future__ import annotations

import re
from pathlib import Path

from config.data_rights import RIGHTS_MAP, strip_sql_comments

MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "supabase"
    / "migrations"
    / "0030_spec24_merge_identity.sql"
)


def _body():
    text = strip_sql_comments(MIGRATION.read_text(encoding="utf-8"))
    match = re.search(r"(?is)CREATE OR REPLACE FUNCTION merge_identity\(.*?AS \$\$(.*?)\$\$;", text)
    assert match, "merge_identity function body not found"
    return match.group(1)


def _identity(kind):
    return {t for t, e in RIGHTS_MAP.items() if e["identity"] == kind}


def test_function_rewrites_every_direct_table_except_user_tiers():
    rewritten = set(re.findall(r"(?i)\bUPDATE\s+(\w+)\s+SET\s+user_id\b", _body()))
    assert rewritten == _identity("direct_user_id") - {"user_tiers"}


def test_function_names_no_other_traveller_table():
    body = _body()
    named = {t for t in RIGHTS_MAP if re.search(r"\b" + re.escape(t) + r"\b", body)}
    traveller = {t for t, e in RIGHTS_MAP.items() if e["identity"] != "none"}
    # Direct tables, plus the tombstone it reads for the refusal; trip
    # children (via_trip_states, via_party) follow their trip and are not named.
    assert named & traveller == _identity("direct_user_id") | {"data_rights_tombstone"}
    written = set(re.findall(r"(?i)\b(?:UPDATE|INSERT\s+INTO)\s+(\w+)", body))
    assert written <= _identity("direct_user_id")


def test_migration_has_no_drop_and_no_delete():
    raw = MIGRATION.read_text(encoding="utf-8")
    assert not re.search(r"(?i)\bDROP\b", raw)
    assert not re.search(r"(?i)\bDELETE\b", raw)


def test_function_is_service_role_only_in_the_0025_style():
    text = strip_sql_comments(MIGRATION.read_text(encoding="utf-8"))
    assert re.search(r"(?i)SECURITY DEFINER", text)
    assert re.search(r"(?i)SET search_path = public, pg_temp", text)
    assert re.search(
        r"(?is)REVOKE ALL ON FUNCTION merge_identity\(TEXT, UUID, UUID, TEXT\)\s+FROM PUBLIC, anon, authenticated",
        text,
    )
    assert re.search(
        r"(?i)GRANT EXECUTE ON FUNCTION merge_identity\(TEXT, UUID, UUID, TEXT\) TO service_role",
        text,
    )
    assert "requires service_role" in text
