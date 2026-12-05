"""SPEC-43 Gap 7: consent grant and withdraw routes (server side).

Signed-in callers only: an anonymous identity gets 403
consent_requires_account on grant and withdraw. Logs carry only the purpose
and the outcome: never the user id, the notice text or the locale. Error
bodies never echo request values.
"""

from __future__ import annotations

import logging
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, field_validator

from config.consent import NOTICE_VERSION
from security import ResolvedIdentity, resolve_identity
from services import consent, consent_deletion, consent_ledger

logger = logging.getLogger("travelbuddy.consent")
router = APIRouter(prefix="/api/v1", tags=["consent"])

_LOCALE_RE = re.compile(r"[\x21-\x7e]{2,16}")
REQUIRES_ACCOUNT = {"error": "consent_requires_account"}
NOTICE_STALE = {"error": "notice_version_stale"}


def _optional_purpose(value: str) -> str:
    if value not in consent.OPTIONAL_PURPOSES:
        raise ValueError("purpose must be an optional purpose")
    return value


class GrantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose: str
    notice_version: str
    locale: str

    @field_validator("purpose")
    @classmethod
    def _purpose(cls, value: str) -> str:
        return _optional_purpose(value)

    @field_validator("locale")
    @classmethod
    def _locale(cls, value: str) -> str:
        if not _LOCALE_RE.fullmatch(value):
            raise ValueError("locale must be 2 to 16 printable ASCII characters")
        return value


class WithdrawRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose: str

    @field_validator("purpose")
    @classmethod
    def _purpose(cls, value: str) -> str:
        return _optional_purpose(value)


def _state(identity: ResolvedIdentity, purpose: str) -> dict:
    grant = consent_ledger.get_ledger().active_grant(identity.user_id, purpose)
    granted = consent.has_consent(identity.user_id, purpose, is_anonymous=identity.is_anonymous)
    expires_at: Optional[str] = None
    if granted and grant is not None:
        value = grant.get("expires_at")
        expires_at = value.isoformat() if hasattr(value, "isoformat") else str(value)
    return {
        "granted": granted,
        "expires_at": expires_at,
        "notice_version_current": bool(grant) and grant.get("notice_version") == NOTICE_VERSION,
    }


def _refuse_anonymous(identity: ResolvedIdentity, action: str, purpose: str) -> None:
    if identity.is_anonymous:
        logger.info("consent_%s", action, extra={"purpose": purpose, "outcome": "requires_account"})
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=REQUIRES_ACCOUNT)


@router.get("/consent")
async def get_consent(identity: ResolvedIdentity = Depends(resolve_identity)) -> dict:
    return {
        "notice_version": NOTICE_VERSION,
        "purposes": {p: _state(identity, p) for p in sorted(consent.OPTIONAL_PURPOSES)},
    }


@router.post("/consent/grant")
async def grant_consent(
    request: GrantRequest, identity: ResolvedIdentity = Depends(resolve_identity)
) -> dict:
    _refuse_anonymous(identity, "grant", request.purpose)
    if request.notice_version != NOTICE_VERSION:
        logger.info(
            "consent_grant", extra={"purpose": request.purpose, "outcome": "notice_version_stale"}
        )
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=NOTICE_STALE)
    consent_ledger.get_ledger().grant(
        identity.user_id, request.purpose, request.notice_version, request.locale
    )
    logger.info("consent_grant", extra={"purpose": request.purpose, "outcome": "granted"})
    return {"purpose": request.purpose, **_state(identity, request.purpose)}


@router.post("/consent/withdraw")
async def withdraw_consent(
    request: WithdrawRequest, identity: ResolvedIdentity = Depends(resolve_identity)
) -> dict:
    _refuse_anonymous(identity, "withdraw", request.purpose)
    withdrawn = consent_ledger.get_ledger().withdraw(identity.user_id, request.purpose)
    outcome = "withdrawn" if withdrawn else "no_grant"
    logger.info("consent_withdraw", extra={"purpose": request.purpose, "outcome": outcome})
    # SPEC-43 Gap 7: execute this user's pending deletion requests (the new one
    # and any left pending by an earlier failure). Never changes the response.
    try:
        consent_deletion.execute_pending(identity.user_id)
    except Exception:
        logger.warning("consent_deletion", extra={"purpose": request.purpose, "outcome": "error"})
    return {"purpose": request.purpose, **_state(identity, request.purpose)}
