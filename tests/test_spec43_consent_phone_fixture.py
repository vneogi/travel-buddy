"""SPEC-43 Gap 7: the phone's signal-to-purpose fixture matches the server (TP1).

mobile/test/fixtures/consent/signal_purposes.json is the shared copy of
services.consent.SIGNAL_PURPOSE. The Dart test (DT1) checks the Dart constant
against the same file, so the three can not drift apart.
"""

from __future__ import annotations

import json
from pathlib import Path

from services.consent import SIGNAL_PURPOSE

FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "mobile"
    / "test"
    / "fixtures"
    / "consent"
    / "signal_purposes.json"
)


def test_tp1_phone_fixture_equals_server_signal_purpose_map():
    text = FIXTURE.read_text(encoding="utf-8")
    assert text.isascii()
    assert json.loads(text) == SIGNAL_PURPOSE
