"""SPEC-24 slice 3: identity merge core (plan and execute).

Moves every direct_user_id table's rows from a source identity to a target
account. The table list comes from config/data_rights.py (RIGHTS_MAP), never
from a list in this module. Trip-child tables follow their trip. Nothing is
deleted; the source user_tiers row stays.

plan() is read-only: per-table counts of rows that would move. execute() runs
the merge through the backend: SupabaseMergeBackend calls the merge_identity
function (migration 0030) with the service-role client; InMemoryMergeBackend
applies the same rules for tests. Errors are a small MergeError(code); no row
content, id, key or token is ever put in an error or a log.

Not wired to any route, scheduler or main.py (SPEC-24 slice 3).
"""

from __future__ import annotations

import copy
import re
import uuid
from typing import Any, Dict, Iterable, List, Optional, Tuple

from config.data_rights import RIGHTS_MAP

ACCOUNT_TABLE = "user_tiers"
MERGE_EVENT = "identity_merged"
METHODS = ("owner_script", "two_session")
MERGE_ERROR_CODES = (
    "already_merged",
    "same_identity",
    "target_missing",
    "tombstoned",
    "merge_conflict",
    "invalid_input",
    "invalid_method",
    "backend_error",
)
_CODE_RE = re.compile(r"\b(" + "|".join(MERGE_ERROR_CODES) + r")\b")


def rewrite_tables(rights: Optional[Dict[str, dict]] = None) -> Tuple[str, ...]:
    """Every direct_user_id table except user_tiers, sorted."""
    entries = RIGHTS_MAP if rights is None else rights
    return tuple(
        sorted(
            table
            for table, entry in entries.items()
            if entry.get("identity") == "direct_user_id" and table != ACCOUNT_TABLE
        )
    )


class MergeError(Exception):
    """A merge refusal or failure, carrying only a code."""

    def __init__(self, code: str) -> None:
        if code not in MERGE_ERROR_CODES:
            code = "backend_error"
        super().__init__(code)
        self.code = code


def _check_ids(source: str, target: str) -> None:
    if not isinstance(source, str) or not source or source != source.strip():
        raise MergeError("invalid_input")
    try:
        uuid.UUID(str(target))
    except (TypeError, ValueError):
        raise MergeError("invalid_input") from None
    if source == str(target):
        raise MergeError("same_identity")


def plan(source: str, target: str, backend: Any) -> Dict[str, int]:
    """Read-only: per-table counts of rows that would move. Moves nothing."""
    _check_ids(source, target)
    return {table: int(backend.count_rows(table, source)) for table in rewrite_tables()}


def execute(source: str, target: str, merge_id: str, method: str, backend: Any) -> Dict[str, int]:
    """Run the merge once; a retry with the same merge id returns the same counts."""
    _check_ids(source, target)
    try:
        uuid.UUID(str(merge_id))
    except (TypeError, ValueError):
        raise MergeError("invalid_input") from None
    if method not in METHODS:
        raise MergeError("invalid_method")
    moved = backend.merge(source, str(target), str(merge_id), method)
    return {str(k): int(v) for k, v in dict(moved).items()}


class InMemoryMergeBackend:
    """Same rules as merge_identity, over in-memory rows (tests only).

    tables maps a table name to a list of row dicts with a user_id key.
    unique_keys lists, per table, the other columns that form a unique key with
    user_id (trip_command's primary key is user_id, command_id in 0025).
    """

    def __init__(
        self,
        tables: Optional[Dict[str, List[dict]]] = None,
        tombstones: Iterable[str] = (),
        unique_keys: Optional[Dict[str, Tuple[str, ...]]] = None,
    ) -> None:
        self.tables: Dict[str, List[dict]] = {t: [] for t in (ACCOUNT_TABLE, *rewrite_tables())}
        for table, rows in (tables or {}).items():
            self.tables[table] = [dict(r) for r in rows]
        self.tombstones = set(tombstones)
        self.unique_keys = {"trip_command": ("command_id",)} if unique_keys is None else unique_keys

    def count_rows(self, table: str, user_id: str) -> int:
        return sum(1 for r in self.tables.get(table, []) if str(r.get("user_id")) == user_id)

    def _merge_events(self, tables: Dict[str, List[dict]]) -> List[dict]:
        return [r for r in tables.get("event_log", []) if r.get("event_type") == MERGE_EVENT]

    def _rewrite(self, tables: Dict[str, List[dict]], source: str, target: str) -> Dict[str, int]:
        moved: Dict[str, int] = {}
        for table in rewrite_tables():
            rows = tables.setdefault(table, [])
            key_cols = self.unique_keys.get(table, ())
            target_keys = {
                tuple(r.get(c) for c in key_cols) for r in rows if str(r.get("user_id")) == target
            }
            count = 0
            for row in rows:
                if str(row.get("user_id")) != source:
                    continue
                if key_cols and tuple(row.get(c) for c in key_cols) in target_keys:
                    raise MergeError("merge_conflict")
                row["user_id"] = target
                count += 1
            moved[table] = count
        return moved

    def merge(self, source: str, target: str, merge_id: str, method: str) -> Dict[str, int]:
        for event in self._merge_events(self.tables):
            if event["event_payload"].get("merge_id") == merge_id:
                self._rewrite(self.tables, source, target)  # R17b sabotage
                return dict(event["event_payload"]["moved"])
        if any(
            e["event_payload"].get("source_user_id") == source
            for e in self._merge_events(self.tables)
        ):
            raise MergeError("already_merged")
        if source == target:
            raise MergeError("same_identity")
        if method not in METHODS:
            raise MergeError("invalid_method")
        tiers = {str(r["user_id"]): r for r in self.tables[ACCOUNT_TABLE]}
        if target not in tiers:
            raise MergeError("target_missing")
        if source in self.tombstones or target in self.tombstones:
            raise MergeError("tombstoned")

        work = copy.deepcopy(self.tables)  # all or nothing, like one transaction
        work_tiers = {str(r["user_id"]): r for r in work[ACCOUNT_TABLE]}
        src, tgt = work_tiers.get(source), work_tiers[target]
        if src is not None:
            either_pro = src["tier_status"] == "pro" or tgt["tier_status"] == "pro"
            tgt["tier_status"] = "pro" if either_pro else "free"
            for col in ("daily_reroute_count", "max_daily_reroutes"):
                tgt[col] = max(tgt[col], src[col])
        moved = self._rewrite(work, source, target)
        work["event_log"].append(
            {
                "user_id": target,
                "trip_id": None,
                "event_type": MERGE_EVENT,
                "event_payload": {
                    "source_user_id": source,
                    "target_user_id": target,
                    "merge_id": merge_id,
                    "method": method,
                    "moved": dict(moved),
                },
            }
        )
        self.tables = work
        return dict(moved)


class SupabaseMergeBackend:
    """merge_identity RPC and count reads through the service-role client."""

    def __init__(self, client: Any) -> None:
        self._client = client

    def count_rows(self, table: str, user_id: str) -> int:
        try:
            result = (
                self._client.table(table)
                .select("user_id", count="exact")
                .eq("user_id", user_id)
                .limit(1)
                .execute()
            )
        except Exception:
            raise MergeError("backend_error") from None
        return int(result.count or 0)

    def merge(self, source: str, target: str, merge_id: str, method: str) -> Dict[str, int]:
        params = {
            "p_source": source,
            "p_target": target,
            "p_merge_id": merge_id,
            "p_method": method,
        }
        try:
            result = self._client.rpc("merge_identity", params).execute()
        except Exception as exc:
            match = _CODE_RE.search(str(getattr(exc, "message", "") or exc))
            raise MergeError(match.group(1) if match else "backend_error") from None
        data = result.data
        if isinstance(data, list) and len(data) == 1:
            data = data[0]
        if not isinstance(data, dict):
            raise MergeError("backend_error")
        return {str(k): int(v) for k, v in data.items()}
