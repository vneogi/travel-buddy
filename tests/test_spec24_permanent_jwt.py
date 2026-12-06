"""SPEC-24 slice 1 server check: a permanent (non-anonymous) Supabase token.

A verified JWKS token with is_anonymous false and a non-empty sub is accepted,
and its sub becomes the request's user_id. No change to security.py.
"""

from __future__ import annotations

import asyncio
import uuid

from fastapi.security import HTTPAuthorizationCredentials

import security
from tests.test_spec43_g1_anon_jwt import bearer, jwks, make_token  # noqa: F401 (fixture)


def test_spec24_permanent_jwt_is_accepted(client, jwks):  # noqa: F811
    sub = str(uuid.uuid4())
    token = make_token(sub=sub, is_anonymous=False)

    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    identity = asyncio.run(
        security.resolve_identity(
            credentials=creds, authorization=f"Bearer {token}", x_debug_user_id=None
        )
    )
    assert identity.is_anonymous is False
    assert identity.user_id == sub
    assert identity.identity_kind == "supabase"

    r = client.get("/api/v1/user/status", headers=bearer(token))
    assert r.status_code == 200, r.text
    assert r.json()["user_id"] == sub
