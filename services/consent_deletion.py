"""SPEC-43 Gap 7: execute consent deletion requests (server side, no UI).

A withdrawal records a consent_deletion_request with completed_at NULL
(services/consent_ledger.py). This module executes those requests: for each
pending request of one user, in requested_at order, it deletes that user's
sent signal rows whose signal type maps to the request's purpose, and only
then sets completed_at. It stops at the first error, so a failed request stays
pending and is retried on the user's next withdrawal. There is no scheduler.

The plan comes from services.consent.SIGNAL_PURPOSE (the authority). Location
and marketing map to no signal type: their requests complete with zero
deletes and make no signal call. Logs carry only the purpose and the outcome,
never the user id or any signal value. ASCII only.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Protocol

from services import consent, consent_ledger

logger = logging.getLogger("travelbuddy.consent")

SIGNAL_TABLE = "signal"
SIGNAL_TYPE_TABLE = "signal_type"
REQUEST_TABLE = "consent_deletion_request"


def plan(purpose: str) -> FrozenSet[str]:
    """Signal type keys whose purpose is [purpose]. Pure. Empty for a purpose
    that is not optional or has no signal types (location, marketing)."""
    if purpose not in consent.OPTIONAL_PURPOSES:
        return frozenset()
    return frozenset(k for k, p in consent.SIGNAL_PURPOSE.items() if p == purpose)


def _now(now: Optional[datetime]) -> datetime:
    return now if now is not None else datetime.now(timezone.utc)


def _requested_at(row: dict) -> str:
    value = row.get("requested_at")
    return value.isoformat() if isinstance(value, datetime) else str(value or "")


class DeletionBackend(Protocol):
    def pending_requests(self, user_id: str) -> List[dict]: ...

    def delete_signals(self, user_id: str, keys: FrozenSet[str]) -> int: ...

    def mark_completed(self, request_id: str, now: datetime) -> None: ...


class InMemoryDeletionBackend:
    """Tests and local runs. Requests are the in-memory ledger's own rows
    (never a second list), so an in-memory withdrawal really completes. Signal
    rows are [signals] when given (a list, or a dict of rows with user_id and
    signal_type), else the in-memory database service's signal store."""

    def __init__(self, signals: Any = None, ledger: Any = None) -> None:
        self._signals = signals
        self._ledger = ledger

    def _ledger_requests(self) -> List[dict]:
        source = self._ledger if self._ledger is not None else consent_ledger.get_ledger()
        rows = getattr(source, "requests", None)
        return rows if isinstance(rows, list) else []

    def _signal_store(self) -> Any:
        if self._signals is not None:
            return self._signals
        import importlib

        provider = importlib.import_module("services.db_provider")
        store = getattr(provider.db_service, "_signals", None)
        return store if isinstance(store, (dict, list)) else {}

    def pending_requests(self, user_id: str) -> List[dict]:
        rows = [
            r
            for r in self._ledger_requests()
            if r.get("user_id") == user_id and r.get("completed_at") is None
        ]
        return sorted(rows, key=_requested_at)

    def delete_signals(self, user_id: str, keys: FrozenSet[str]) -> int:
        if not keys:
            return 0
        store = self._signal_store()

        def doomed(row: dict) -> bool:
            return row.get("user_id") == user_id and row.get("signal_type") in keys

        if isinstance(store, dict):
            gone = [k for k, row in store.items() if doomed(row)]
            for k in gone:
                del store[k]
            return len(gone)
        kept = [row for row in store if not doomed(row)]
        deleted = len(store) - len(kept)
        store[:] = kept
        return deleted

    def mark_completed(self, request_id: str, now: datetime) -> None:
        for row in self._ledger_requests():
            if row.get("request_id") == request_id and row.get("completed_at") is None:
                row["completed_at"] = now


class SupabaseDeletionBackend:
    """Touches only signal_type (select), signal (delete, always filtered by
    user_id) and consent_deletion_request (select pending, update)."""

    def __init__(self, client: Any) -> None:
        self._client = client

    def pending_requests(self, user_id: str) -> List[dict]:
        result = (
            self._client.table(REQUEST_TABLE)
            .select("*")
            .eq("user_id", user_id)
            .is_("completed_at", "null")
            .order("requested_at")
            .execute()
        )
        rows = [dict(r) for r in (getattr(result, "data", None) or [])]
        return sorted((r for r in rows if r.get("completed_at") is None), key=_requested_at)

    def _signal_type_ids(self, keys: Iterable[str]) -> List[str]:
        result = (
            self._client.table(SIGNAL_TYPE_TABLE)
            .select("signal_type_id,key")
            .in_("key", sorted(keys))
            .execute()
        )
        return sorted(str(r["signal_type_id"]) for r in (getattr(result, "data", None) or []))

    def delete_signals(self, user_id: str, keys: FrozenSet[str]) -> int:
        if not keys:
            return 0
        type_ids = self._signal_type_ids(keys)
        if not type_ids:
            return 0
        result = (
            self._client.table(SIGNAL_TABLE)
            .delete()
            .eq("user_id", user_id)
            .in_("signal_type_id", type_ids)
            .execute()
        )
        return len(getattr(result, "data", None) or [])

    def mark_completed(self, request_id: str, now: datetime) -> None:
        (
            self._client.table(REQUEST_TABLE)
            .update({"completed_at": now.isoformat()})
            .eq("request_id", request_id)
            .is_("completed_at", "null")
            .execute()
        )


def execute_requests(
    backend: DeletionBackend, requests: Iterable[dict], *, now: Optional[datetime] = None
) -> Dict[str, Any]:
    """Execute [requests] in order: delete, then mark completed. Stops at the
    first error; that request and every later one stay pending."""
    when = _now(now)
    completed = 0
    deleted = 0
    for request in requests:
        purpose = str(request.get("purpose") or "")
        try:
            deleted += backend.delete_signals(
                str(request["user_id"]),
                plan("analytics" if purpose == "personalization" else purpose),
            )
            backend.mark_completed(str(request["request_id"]), when)
        except Exception:
            logger.warning("consent_deletion", extra={"purpose": purpose, "outcome": "failed"})
            return {"completed": completed, "deleted": deleted, "failed": True}
        completed += 1
        logger.info("consent_deletion", extra={"purpose": purpose, "outcome": "completed"})
    return {"completed": completed, "deleted": deleted, "failed": False}


def execute_pending(
    user_id: str, *, backend: Optional[DeletionBackend] = None, now: Optional[datetime] = None
) -> Dict[str, Any]:
    """Execute every pending request of [user_id], oldest first."""
    chosen = backend if backend is not None else get_deletion_backend()
    return execute_requests(chosen, chosen.pending_requests(user_id), now=now)


backend: Optional[DeletionBackend] = None


def get_deletion_backend() -> DeletionBackend:
    """The process backend, chosen like get_ledger(): Supabase when
    configured, else in memory. An in-memory ledger always pairs with the
    in-memory backend, so its own requests are the ones executed."""
    global backend
    if backend is not None:
        return backend
    if isinstance(consent_ledger.get_ledger(), consent_ledger.InMemoryConsentLedger):
        return InMemoryDeletionBackend()
    import importlib

    provider = importlib.import_module("services.db_provider")
    if getattr(provider, "IS_SUPABASE", False):
        backend = SupabaseDeletionBackend(provider.db_service.client)
    else:
        backend = InMemoryDeletionBackend()
    return backend
