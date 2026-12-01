"""SPEC-59 amendment: venue signal curation loader (VL1 to VL7).

Fake client, temp files, no network. The repo ships no real data file.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import scripts.load_venue_signals as loader
from config import interests

REPO_ROOT = Path(__file__).resolve().parents[1]
MODULE = REPO_ROOT / "services" / "venue_signal_curation.py"
ZNZ = "zanzibar_tanzania"
VTE = "vientiane_laos"
CATALOG = [
    {"venue_id": "v-1", "name": "House of Wonders", "geo_region": ZNZ},
    {"venue_id": "v-2", "name": "Forodhani Gardens", "geo_region": ZNZ},
    {"venue_id": "v-3", "name": "Twin Cafe", "geo_region": ZNZ},
    {"venue_id": "v-4", "name": "Twin Cafe", "geo_region": ZNZ},
    {"venue_id": "v-5", "name": "Pha That Luang", "geo_region": VTE},
]


class _Query:
    def __init__(self, client, table):
        self.client, self.table, self.op, self.filters, self.payload = client, table, None, {}, None

    def select(self, columns):
        self.op = "select"
        return self

    def eq(self, column, value):
        self.filters[column] = value
        return self

    def upsert(self, payload, on_conflict=None):
        self.op, self.payload, self.on_conflict = "upsert", payload, on_conflict
        return self

    def execute(self):
        self.client.ops.append((self.table, self.op))
        if self.client.fail_with:
            raise RuntimeError(self.client.fail_with)
        if self.op == "select" and self.table == "venues_rag":
            rows = [v for v in CATALOG if v["geo_region"] == self.filters.get("geo_region")]
            return type("R", (), {"data": rows})()
        if self.op == "upsert":
            assert self.on_conflict == "venue_id,source"
            for row in self.payload:
                self.client.signals[(row["venue_id"], row["source"])] = row
        return type("R", (), {"data": []})()


class FakeClient:
    def __init__(self, fail_with=None):
        self.ops, self.signals, self.fail_with = [], {}, fail_with

    def table(self, name):
        return _Query(self, name)


def _file(tmp_path, data, name="venue_signals_test.json"):
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def _valid(**overrides):
    data = {
        "geo_region": ZNZ,
        "licence_ref": "owner curation, first hand visit, 2026-12",
        "rows": [
            {"name": "House of Wonders", "rating": 4.5, "review_count": None},
            {"name": " forodhani gardens ", "rating": None, "review_count": 12},
        ],
    }
    data.update(overrides)
    return data


def _run(argv, client):
    return loader.main(argv, client_factory=lambda: client)


def _writes(client):
    return [op for op in client.ops if op == ("venue_signal", "upsert")]


def test_vl1_dry_run_writes_nothing_and_reports_the_count(tmp_path, capsys):
    client = FakeClient()
    assert _run([_file(tmp_path, _valid())], client) == 0
    out = capsys.readouterr().out
    assert "DRY RUN: 2 row(s) validated, 0 written" in out
    assert f"{ZNZ}: 2 row(s) validated" in out
    assert _writes(client) == [] and client.signals == {}


def test_vl2_apply_upserts_first_party_curation_once_per_venue(tmp_path, capsys):
    client = FakeClient()
    path = _file(tmp_path, _valid())
    assert _run([path, "--apply"], client) == 0
    assert _run([path, "--apply"], client) == 0
    assert "APPLIED: 2 row(s) written as first_party_curation" in capsys.readouterr().out
    assert set(client.signals) == {("v-1", "first_party_curation"), ("v-2", "first_party_curation")}
    assert client.signals[("v-1", "first_party_curation")]["rating"] == 4.5
    assert client.signals[("v-1", "first_party_curation")]["review_count"] is None
    assert client.signals[("v-2", "first_party_curation")]["rating"] is None
    for row in client.signals.values():
        assert row["licence_ref"] == "owner curation, first hand visit, 2026-12"
        assert row["observed_at"]


_HOW = {"name": "House of Wonders", "rating": 4.0}


@pytest.mark.parametrize(
    "bad, reason",
    [
        ({"source": "google_places", "rows": [_HOW]}, "the file can not set 'source'"),
        ({"rows": [{**_HOW, "source": "google_places"}]}, "a row can not set 'source'"),
        ({"rows": [{"name": "No Such Venue", "rating": 4.0}]}, "matches no venue"),
        ({"rows": [{"name": "Twin Cafe", "rating": 4.0}]}, "matches more than one venue"),
        (
            {"rows": [{"name": "Pha That Luang", "rating": 4.0}]},
            "matches no venue in zanzibar_tanzania",
        ),
    ],
)
def test_vl3_bad_source_or_venue_match_rejects_the_whole_run(tmp_path, capsys, bad, reason):
    client = FakeClient()
    # The good file and the bad file share no venue, so only the named defect rejects.
    good = _file(
        tmp_path, _valid(rows=[{"name": "Forodhani Gardens", "rating": 4.0}]), name="good.json"
    )
    broken = _file(tmp_path, _valid(**bad), name="bad.json")
    assert _run([good, broken, "--apply"], client) == 1
    err = capsys.readouterr().err
    assert "NOTHING WRITTEN" in err
    assert reason in err
    assert "ERRORS (1)" in err
    assert _writes(client) == [] and client.signals == {}


def test_vl3_duplicate_venue_across_files_rejects_the_whole_run(tmp_path, capsys):
    client = FakeClient()
    first = _file(tmp_path, _valid(rows=[_HOW]), name="first.json")
    second = _file(
        tmp_path, _valid(rows=[{"name": "HOUSE OF WONDERS", "rating": 3.0}]), name="second.json"
    )
    assert _run([first, second, "--apply"], client) == 1
    assert "duplicate venue" in capsys.readouterr().err
    assert _writes(client) == []


@pytest.mark.parametrize(
    "row",
    [
        {"name": "House of Wonders", "rating": 5.1},
        {"name": "House of Wonders", "rating": 4.55},
        {"name": "House of Wonders", "review_count": -1},
        {"name": "House of Wonders", "rating": 4.0, "licence_ref": "   "},
        {"name": "House of Wonders", "rating": None, "review_count": None},
    ],
)
def test_vl4_bad_values_are_rejected(tmp_path, capsys, row):
    client = FakeClient()
    assert _run([_file(tmp_path, _valid(rows=[row])), "--apply"], client) == 1
    assert _writes(client) == []
    blank_file = FakeClient()
    assert (
        _run([_file(tmp_path, _valid(licence_ref=" "), name="blank.json"), "--apply"], blank_file)
        == 1
    )
    assert _writes(blank_file) == []


def test_vl5_unknown_geo_region_is_rejected(tmp_path, capsys):
    client = FakeClient()
    assert _run([_file(tmp_path, _valid(geo_region="atlantis_nowhere")), "--apply"], client) == 1
    assert "geo_region is not a registered region code" in capsys.readouterr().err
    assert _writes(client) == []


def test_vl6_output_never_contains_the_service_key_or_url(tmp_path, capsys, monkeypatch):
    url, key = "https://secret-project-ref.supabase.co", "sb-service-key-DO-NOT-PRINT-123"
    monkeypatch.setenv("TB_SUPABASE_URL", url)
    monkeypatch.setenv("TB_SUPABASE_KEY", key)
    path = _file(tmp_path, _valid())
    seen = []
    for client in (FakeClient(), FakeClient(fail_with=f"connect to {url} with {key} failed")):
        for argv in ([path], [path, "--apply"]):
            _run(argv, client)
            captured = capsys.readouterr()
            seen.append(captured.out + captured.err)

    def _boom():
        raise RuntimeError(f"bad credentials {key} for {url}")

    loader.main([path], client_factory=_boom)
    captured = capsys.readouterr()
    seen.append(captured.out + captured.err)
    for text in seen:
        assert url not in text and key not in text
        assert "secret-project-ref" not in text


def test_vl7_module_never_reads_venue_signal_and_flag_is_false(tmp_path):
    text = MODULE.read_text(encoding="utf-8")
    assert not re.search(r"venue_signal[\"']\s*\)\s*\.\s*select\s*\(", text)
    client = FakeClient()
    path = _file(tmp_path, _valid())
    _run([path], client)
    _run([path, "--apply"], client)
    assert ("venue_signal", "select") not in client.ops
    assert {table for table, _op in client.ops} == {"venues_rag", "venue_signal"}
    assert interests.VENUE_SIGNALS_LIVE is False
    assert not list((REPO_ROOT / "data").glob("venue_signals_*.json"))
