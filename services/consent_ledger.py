"""SPEC-43 Gap 7: consent grant ledger (server side).

Stores grants of optional purposes and the deletion requests a withdrawal
queues. necessary_operation is always on and is never stored. Anonymous
callers can not grant or withdraw (ConsentRequiresAccount).

Two implementations of one protocol: InMemoryConsentLedger (tests, local)
and SupabaseConsentLedger over an injected client, which writes only to
consent_grant and consent_deletion_request. The app reads the ledger through
get_ledger() so one patch of the module attribute ``ledger`` covers every
caller. Whether a grant counts is decided in services/consent.py.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, List, Optional, Protocol

from config.consent import GRANT_TTL_DAYS
from services.consent import OPTIONAL_PURPOSES

GRANT_TABLE = "consent_grant"
REQUEST_TABLE = "consent_deletion_request"


class ConsentRequiresAccount(Exception):
    """An anonymous identity tried to grant or withdraw consent."""


def _now(now: Optional[datetime]) -> datetime:
    return now if now is not None else datetime.now(timezone.utc)


def _check(user_id: Any, purpose: Any, is_anonymous: bool) -> None:
    if is_anonymous:
        raise ConsentRequiresAccount()
    if not isinstance(user_id, str) or not user_id.strip() or user_id != user_id.strip():
        raise ValueError("user_id is required")
    if purpose not in OPTIONAL_PURPOSES:
        raise ValueError("purpose must be an optional purpose")


def _non_blank(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} is required")
    return value


class ConsentLedger(Protocol):
    def grant(
        self,
        user_id: str,
        purpose: str,
        notice_version: str,
        locale: str,
        *,
        is_anonymous: bool = False,
        now: Optional[datetime] = None,
    ) -> dict: ...

    def withdraw(
        self,
        user_id: str,
        purpose: str,
        *,
        is_anonymous: bool = False,
        now: Optional[datetime] = None,
    ) -> bool: ...

    def active_grant(self, user_id: str, purpose: str) -> Optional[dict]: ...

    def record_deletion_request(
        self, user_id: str, purpose: str, *, now: Optional[datetime] = None
    ) -> dict: ...


def _grant_row(user_id, purpose, notice_version, locale, now) -> dict:
    return {
        "grant_id": str(uuid.uuid4()),
        "user_id": user_id,
        "purpose": purpose,
        "notice_version": _non_blank(notice_version, "notice_version"),
        "locale": _non_blank(locale, "locale"),
        "lawful_basis": "consent",
        "granted_at": now,
        "expires_at": now + timedelta(days=GRANT_TTL_DAYS),
        "withdrawn_at": None,
    }


def _request_row(user_id, purpose, now) -> dict:
    return {
        "request_id": str(uuid.uuid4()),
        "user_id": user_id,
        "purpose": purpose,
        "requested_at": now,
        "completed_at": None,
    }


class InMemoryConsentLedger:
    def __init__(self) -> None:
        self.grants: List[dict] = []
        self.requests: List[dict] = []

    def grant(self, user_id, purpose, notice_version, locale, *, is_anonymous=False, now=None):
        _check(user_id, purpose, is_anonymous)
        row = _grant_row(user_id, purpose, notice_version, locale, _now(now))
        self.grants.append(row)
        return dict(row)

    def active_grant(self, user_id, purpose):
        rows = [g for g in self.grants if g["user_id"] == user_id and g["purpose"] == purpose]
        if not rows:
            return None
        return dict(max(rows, key=lambda g: g["granted_at"]))

    def withdraw(self, user_id, purpose, *, is_anonymous=False, now=None):
        _check(user_id, purpose, is_anonymous)
        active = self.active_grant(user_id, purpose)
        if active is None or active["withdrawn_at"] is not None:
            return False
        when = _now(now)
        for g in self.grants:
            if g["grant_id"] == active["grant_id"]:
                g["withdrawn_at"] = when
        self.record_deletion_request(user_id, purpose, now=when)
        return True

    def record_deletion_request(self, user_id, purpose, *, now=None):
        _check(user_id, purpose, False)
        row = _request_row(user_id, purpose, _now(now))
        self.requests.append(row)
        return dict(row)


def _iso(value: datetime) -> str:
    return value.isoformat()


class SupabaseConsentLedger:
    """Writes only to consent_grant and consent_deletion_request."""

    def __init__(self, client: Any) -> None:
        self._client = client

    def grant(self, user_id, purpose, notice_version, locale, *, is_anonymous=False, now=None):
        _check(user_id, purpose, is_anonymous)
        row = _grant_row(user_id, purpose, notice_version, locale, _now(now))
        payload = dict(row, granted_at=_iso(row["granted_at"]), expires_at=_iso(row["expires_at"]))
        self._client.table(GRANT_TABLE).insert(payload).execute()
        return row

    def active_grant(self, user_id, purpose):
        result = (
            self._client.table(GRANT_TABLE)
            .select("*")
            .eq("user_id", user_id)
            .eq("purpose", purpose)
            .order("granted_at", desc=True)
            .limit(1)
            .execute()
        )
        rows = list(getattr(result, "data", None) or [])
        return dict(rows[0]) if rows else None

    def withdraw(self, user_id, purpose, *, is_anonymous=False, now=None):
        _check(user_id, purpose, is_anonymous)
        active = self.active_grant(user_id, purpose)
        if active is None or active.get("withdrawn_at") is not None:
            return False
        when = _now(now)
        (
            self._client.table(GRANT_TABLE)
            .update({"withdrawn_at": _iso(when)})
            .eq("grant_id", active["grant_id"])
            .execute()
        )
        self.record_deletion_request(user_id, purpose, now=when)
        return True

    def record_deletion_request(self, user_id, purpose, *, now=None):
        _check(user_id, purpose, False)
        row = _request_row(user_id, purpose, _now(now))
        self._client.table(REQUEST_TABLE).insert(
            dict(row, requested_at=_iso(row["requested_at"]))
        ).execute()
        return row


ledger: Optional[ConsentLedger] = None


def get_ledger() -> ConsentLedger:
    """The process ledger: Supabase when configured, else in memory."""
    global ledger
    if ledger is None:
        import importlib

        provider = importlib.import_module("services.db_provider")
        if getattr(provider, "IS_SUPABASE", False):
            ledger = SupabaseConsentLedger(provider.db_service.client)
        else:
            ledger = InMemoryConsentLedger()
    return ledger
