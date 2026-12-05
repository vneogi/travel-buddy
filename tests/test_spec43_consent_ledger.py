"""SPEC-43 Gap 7: consent grant ledger, server side (CS1 to CS13).

In-memory ledger and fake backends only: no network, no real database. Every
test runs the production has_consent (real_consent marker), not the
suite-wide grant patch in tests/conftest.py.
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient

import security
from config.consent import GRANT_TTL_DAYS, NOTICE_VERSION
from main import app
from services import consent, consent_ledger
from services.consent_ledger import ConsentRequiresAccount, InMemoryConsentLedger
from services.data_rights_erase import (
    ERASE_STEPS,
    execute_erase,
    extra_erase_steps,
    missing_erase_steps,
)
from services.data_rights_erase_memory import InMemoryEraseBackend
from services.data_rights_export import (
    EXPORT_STEPS,
    execute_export,
    extra_export_steps,
    missing_export_steps,
)
from services.data_rights_export_document import build_export_document
from services.data_rights_export_memory import InMemoryExportBackend
from tests.conftest import auth
from tests.test_spec43_g1_anon_jwt import bearer, jwks, make_token  # noqa: F401 (fixture)

pytestmark = pytest.mark.real_consent

REPO_ROOT = Path(__file__).resolve().parents[1]
MIGRATION_0029 = REPO_ROOT / "supabase" / "migrations" / "0029_spec43_consent_ledger.sql"
OPTIONAL = sorted(consent.OPTIONAL_PURPOSES)
client = TestClient(app)


@pytest.fixture(autouse=True)
def ledger(monkeypatch):
    fresh = InMemoryConsentLedger()
    monkeypatch.setattr(consent_ledger, "ledger", fresh)
    return fresh


def _user() -> str:
    return f"cs-{uuid.uuid4().hex[:12]}"


def _grant_http(user, purpose="analytics", **over):
    body = {"purpose": purpose, "notice_version": NOTICE_VERSION, "locale": "en-GB", **over}
    return client.post("/api/v1/consent/grant", headers=auth(user), json=body)


def test_cs1_no_grant_denies_every_optional_purpose():
    user = _user()
    for purpose in OPTIONAL:
        assert consent.has_consent(user, purpose) is False, purpose
    assert consent.has_consent(user, consent.PURPOSE_NECESSARY) is True
    state = client.get("/api/v1/consent", headers=auth(user)).json()
    assert state["notice_version"] == NOTICE_VERSION
    assert all(state["purposes"][p]["granted"] is False for p in OPTIONAL)


def test_cs2_current_grant_allows_only_that_purpose(ledger):
    user = _user()
    resp = _grant_http(user, "personalization")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["purpose"] == "personalization" and body["granted"] is True
    assert body["notice_version_current"] is True and body["expires_at"]
    assert consent.has_consent(user, "personalization") is True
    for purpose in OPTIONAL:
        if purpose != "personalization":
            assert consent.has_consent(user, purpose) is False, purpose
    grant = ledger.active_grant(user, "personalization")
    expected = grant["granted_at"] + timedelta(days=GRANT_TTL_DAYS)
    assert grant["expires_at"] == expected and grant["lawful_basis"] == "consent"


def test_cs3_older_notice_version_does_not_count(ledger):
    user = _user()
    ledger.grant(user, "analytics", "2026-01-01-0", "en")
    assert consent.has_consent(user, "analytics") is False
    assert ledger.active_grant(user, "analytics")["notice_version"] == "2026-01-01-0"
    state = client.get("/api/v1/consent", headers=auth(user)).json()["purposes"]["analytics"]
    assert state == {"granted": False, "expires_at": None, "notice_version_current": False}


def test_cs4_expired_grant_does_not_count(ledger):
    user = _user()
    old = datetime.now(timezone.utc) - timedelta(days=GRANT_TTL_DAYS + 1)
    ledger.grant(user, "analytics", NOTICE_VERSION, "en", now=old)
    assert ledger.active_grant(user, "analytics")["expires_at"] < datetime.now(timezone.utc)
    assert consent.has_consent(user, "analytics") is False
    fresh_user = _user()
    ledger.grant(fresh_user, "analytics", NOTICE_VERSION, "en")
    assert consent.has_consent(fresh_user, "analytics") is True


def test_cs5_withdraw_denies_immediately_and_queues_one_request(ledger):
    user = _user()
    assert _grant_http(user, "analytics").status_code == 200
    assert consent.has_consent(user, "analytics") is True
    resp = client.post(
        "/api/v1/consent/withdraw", headers=auth(user), json={"purpose": "analytics"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["granted"] is False
    assert consent.has_consent(user, "analytics") is False
    assert ledger.active_grant(user, "analytics")["withdrawn_at"] is not None
    mine = [r for r in ledger.requests if r["user_id"] == user]
    assert [(r["purpose"], r["completed_at"] is not None) for r in mine] == [("analytics", True)]
    again = client.post(
        "/api/v1/consent/withdraw", headers=auth(user), json={"purpose": "analytics"}
    )
    assert again.status_code == 200
    none_user = _user()
    empty = client.post(
        "/api/v1/consent/withdraw", headers=auth(none_user), json={"purpose": "marketing"}
    )
    assert empty.status_code == 200 and empty.json()["granted"] is False
    assert len([r for r in ledger.requests if r["user_id"] == user]) == 1
    assert [r for r in ledger.requests if r["user_id"] == none_user] == []


def test_cs6_purposes_are_independent(ledger):
    user = _user()
    ledger.grant(user, "analytics", NOTICE_VERSION, "en")
    assert consent.has_consent(user, "analytics") is True
    assert consent.has_consent(user, "personalization") is False
    state = client.get("/api/v1/consent", headers=auth(user)).json()["purposes"]
    assert state["analytics"]["granted"] is True and state["personalization"]["granted"] is False


def test_cs7_anonymous_is_refused_and_never_has_consent(jwks, ledger):  # noqa: F811
    anon_sub = str(uuid.uuid4())
    anon = bearer(make_token(sub=anon_sub, is_anonymous=True))
    grant = client.post(
        "/api/v1/consent/grant",
        headers=anon,
        json={"purpose": "analytics", "notice_version": NOTICE_VERSION, "locale": "en"},
    )
    assert grant.status_code == 403 and grant.json()["detail"] == {
        "error": "consent_requires_account"
    }
    withdraw = client.post("/api/v1/consent/withdraw", headers=anon, json={"purpose": "analytics"})
    assert withdraw.status_code == 403 and withdraw.json()["detail"] == {
        "error": "consent_requires_account"
    }
    assert ledger.grants == [] and ledger.requests == []
    with pytest.raises(ConsentRequiresAccount):
        ledger.grant(anon_sub, "analytics", NOTICE_VERSION, "en", is_anonymous=True)
    ledger.grant(anon_sub, "analytics", NOTICE_VERSION, "en")  # a row exists regardless
    assert consent.has_consent(anon_sub, "analytics", is_anonymous=True) is False
    assert consent.has_consent(anon_sub, consent.PURPOSE_NECESSARY, is_anonymous=True) is True
    signed_in = bearer(make_token(is_anonymous=False))
    ok = client.post(
        "/api/v1/consent/grant",
        headers=signed_in,
        json={"purpose": "analytics", "notice_version": NOTICE_VERSION, "locale": "en"},
    )
    assert ok.status_code == 200, ok.text


@pytest.mark.parametrize(
    "body",
    [
        {"purpose": "necessary_operation", "notice_version": NOTICE_VERSION, "locale": "en"},
        {"purpose": "advertising", "notice_version": NOTICE_VERSION, "locale": "en"},
        {"purpose": "analytics", "notice_version": NOTICE_VERSION, "locale": "en", "ip": "1.2.3.4"},
        {"purpose": "analytics", "notice_version": NOTICE_VERSION, "locale": "e"},
        {"purpose": "analytics", "notice_version": NOTICE_VERSION, "locale": "x" * 17},
        {"purpose": "analytics", "notice_version": NOTICE_VERSION, "locale": "fr FR"},
        {"purpose": "analytics", "notice_version": NOTICE_VERSION, "locale": "fr-\u00e9"},
        {"purpose": "analytics", "locale": "en"},
    ],
)
def test_cs8_invalid_grant_is_422(body, ledger):
    resp = client.post("/api/v1/consent/grant", headers=auth(_user()), json=body)
    assert resp.status_code == 422, resp.text
    assert ledger.grants == []


def test_cs8_stale_notice_is_409_and_withdraw_extra_keys_are_422(ledger):
    user = _user()
    resp = _grant_http(user, notice_version="1999-01-01-STALE")
    assert resp.status_code == 409
    assert resp.json()["detail"] == {"error": "notice_version_stale"}
    assert "1999-01-01-STALE" not in resp.text
    assert ledger.grants == []
    for body in ({"purpose": "analytics", "extra": 1}, {"purpose": "necessary_operation"}, {}):
        r = client.post("/api/v1/consent/withdraw", headers=auth(user), json=body)
        assert r.status_code == 422, body


def _sql() -> str:
    text = MIGRATION_0029.read_text(encoding="utf-8")
    text = "\n".join(line.split("--", 1)[0] for line in text.splitlines())
    return re.sub(r"\s+", " ", text).strip().lower()


@pytest.mark.parametrize("table", ["consent_grant", "consent_deletion_request"])
def test_cs9_migration_rls_forced_revoked_service_role_only(table):
    sql = _sql()
    assert f"alter table {table} enable row level security;" in sql
    assert f"alter table {table} force row level security;" in sql
    assert f"revoke all on table {table} from public, anon, authenticated;" in sql
    assert f"grant all on table {table} to service_role;" in sql
    assert not re.search(rf"grant [^;]* on table {table} to [^;]*(anon|authenticated|public)", sql)
    assert "create policy" not in sql
    m = re.search(rf"create table if not exists {table} \((.*?)\);", sql)
    assert m, table
    checks = re.findall(r"purpose in \(([^)]*)\)", m.group(1))
    assert [set(re.findall(r"'([^']+)'", c)) for c in checks] == [set(consent.OPTIONAL_PURPOSES)]
    assert MIGRATION_0029.read_text(encoding="utf-8").isascii()


def test_cs10_route_logs_carry_no_user_id_and_no_locale(caplog):
    caplog.set_level(logging.DEBUG)
    user = "cs10-user-UNIQUE-7f3a"
    locale = "zz-CS10q"
    assert _grant_http(user, "analytics", locale=locale).status_code == 200
    client.get("/api/v1/consent", headers=auth(user))
    client.post("/api/v1/consent/withdraw", headers=auth(user), json={"purpose": "analytics"})
    _grant_http(user, "analytics", locale=locale, notice_version="old")
    client.post(
        "/api/v1/consent/grant", headers=auth(user), json={"purpose": "analytics", "locale": locale}
    )
    consent_records = [r for r in caplog.records if r.name == "travelbuddy.consent"]
    assert {getattr(r, "outcome", None) for r in consent_records} >= {
        "granted",
        "withdrawn",
        "notice_version_stale",
    }
    for record in caplog.records:
        text = record.getMessage() + " " + repr(record.__dict__)
        assert user not in text, record.name
        assert locale not in text, record.name


def _resolve(token):
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    return asyncio.run(
        security.resolve_identity(
            credentials=creds, authorization=f"Bearer {token}", x_debug_user_id=None
        )
    )


def test_cs11_jwks_claim_parses_to_is_anonymous(jwks):  # noqa: F811
    assert _resolve(make_token(is_anonymous=True)).is_anonymous is True
    assert _resolve(make_token(is_anonymous=False)).is_anonymous is False
    assert _resolve(make_token(drop=("is_anonymous",))).is_anonymous is False
    with pytest.raises(HTTPException) as exc:
        _resolve(make_token(is_anonymous="yes"))
    assert exc.value.status_code == 401


def test_cs11_legacy_hs256_claim_parses_to_is_anonymous(monkeypatch):
    secret = "cs11-hs256-secret-value-long-enough-0123456789"
    monkeypatch.setattr(security.settings, "supabase_jwks_url", "")
    monkeypatch.setattr(security.settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(security.settings, "jwt_audience", "authenticated")

    def token(**claims):
        base = {
            "sub": str(uuid.uuid4()),
            "aud": "authenticated",
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        }
        base.update(claims)
        return jwt.encode(base, secret, algorithm="HS256")

    assert _resolve(token(is_anonymous=True)).is_anonymous is True
    assert _resolve(token(is_anonymous=False)).is_anonymous is False
    assert _resolve(token()).is_anonymous is False
    assert _resolve(token(is_anonymous="yes")).is_anonymous is False


def test_cs11_default_and_debug_identity_are_not_anonymous():
    assert security.ResolvedIdentity(user_id="u", identity_kind="debug").is_anonymous is False
    body = client.get("/api/v1/consent", headers=auth(_user()))
    assert body.status_code == 200


def test_cs12_erase_removes_and_export_includes_consent_rows():
    user, other = _user(), _user()
    erase = InMemoryEraseBackend()
    export = InMemoryExportBackend()
    for backend in (erase, export):
        for owner in (user, other):
            backend.seed("consent_grant", {"user_id": owner, "purpose": "analytics"})
            backend.seed("consent_deletion_request", {"user_id": owner, "purpose": "analytics"})
    exported = execute_export(user, export)
    document = build_export_document(exported)
    assert [r["user_id"] for r in document["account"]["consent_grant"]] == [user]
    assert [r["user_id"] for r in document["account"]["consent_deletion_request"]] == [user]
    execute_erase(user, erase)
    for table in ("consent_grant", "consent_deletion_request"):
        assert [r["user_id"] for r in erase.rows(table)] == [other], table


def test_cs13_step_lists_cover_both_tables_in_the_approved_positions():
    assert missing_erase_steps() == set() and extra_erase_steps() == set()
    assert missing_export_steps() == set() and extra_export_steps() == set()
    erase = [s["table"] for s in ERASE_STEPS]
    assert erase[-4:] == ["trip_states", "consent_deletion_request", "consent_grant", "user_tiers"]
    export = [s["table"] for s in EXPORT_STEPS]
    assert export[:2] == ["user_tiers", "trip_states"]
    assert export[-3:] == ["event_log", "consent_grant", "consent_deletion_request"]
    for steps in (ERASE_STEPS, EXPORT_STEPS):
        for step in steps:
            if step["table"].startswith("consent_"):
                assert step["via"] is None and step["method"].endswith("where_user_id")
