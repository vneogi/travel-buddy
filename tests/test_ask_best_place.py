"""SPEC-25 amendment 2026-11-30: ranking questions about places (AB1 to AB6).

Catalog venues carry no ratings. A ranking question lists catalog places with
an honest caption; nothing is ranked, rated or fetched from Google. The Google
place-details call is replaced by a recorder in every test (no network).
"""

from __future__ import annotations

import re

import pytest

from services import google_maps_real as gmr
from services.ask_service import (
    OUT_OF_SCOPE_COPY,
    RANKING_CAPTION,
    AskBudget,
    AskCache,
    AskIntent,
    AskPath,
    AskService,
    TrustTier,
    classify_ask_intent,
    retrieve_nearby_options,
)

REGION = "vientiane_laos"
VENUES = [
    {
        "venue_id": "r1",
        "name": "Khop Chai Deu",
        "category": "restaurant",
        "micro_location": "Nam Phu",
        "description": "Lao and western dishes.",
        "geo_region": REGION,
    },
    {
        "venue_id": "c1",
        "name": "Common Grounds",
        "category": "cafe",
        "micro_location": "Chao Anou",
        "description": "Coffee and breakfast.",
        "geo_region": REGION,
    },
    {
        "venue_id": "s1",
        "name": "Ban Anou Night Market",
        "category": "street_food",
        "micro_location": "Ban Anou",
        "description": "Evening stalls.",
        "geo_region": REGION,
    },
]


class _FakeDB:
    def __init__(self, venues):
        self._venues = venues

    def list_venues_for_region(self, geo_region):
        return [v for v in self._venues if v.get("geo_region") == geo_region]


def _svc(venues=VENUES):
    return AskService(db=_FakeDB(venues), cache=AskCache(), budget=AskBudget())


@pytest.fixture(autouse=True)
def google_calls(monkeypatch):
    calls = []

    async def _details(place_id):
        calls.append(place_id)
        return {"rating": 4.6, "review_count": 120}

    monkeypatch.setattr(gmr.google_maps_real, "get_place_details", _details)
    return calls


async def _ask(question, venues=VENUES):
    return await _svc(venues).handle_ask(question=question, geo_region=REGION, user_id="ab-user")


@pytest.mark.asyncio
async def test_ab1_best_restaurant_lists_catalog_places_not_out_of_scope():
    resp = await _ask("best restaurant")
    assert resp.intent == AskIntent.NEARBY_OPTION
    assert resp.path == AskPath.GROUNDED_DETERMINISTIC
    assert resp.tier == TrustTier.HEDGE
    assert resp.source_class == "curated_catalog"
    assert resp.path != AskPath.OUT_OF_SCOPE
    assert resp.source_ids


def test_ab2_ranking_place_questions_route_to_nearby_option():
    assert classify_ask_intent("top dinner spots") == AskIntent.NEARBY_OPTION
    assert classify_ask_intent("recommend a good cafe") == AskIntent.NEARBY_OPTION


@pytest.mark.asyncio
async def test_ab3_ranking_answer_starts_with_caption_then_catalog_lines():
    question = "top dinner spots"
    resp = await _ask(question)
    expected = [f.text for f in retrieve_nearby_options(question, REGION, _FakeDB(VENUES))]
    assert expected
    lines = resp.answer.split("\n")
    assert lines[0] == RANKING_CAPTION
    assert (
        RANKING_CAPTION
        == "We do not rank places by quality. These are places from our list for this area:"
    )
    assert lines[1 : 1 + len(expected)] == expected
    # A plain nearby question keeps its old answer (no caption).
    plain = await _ask("where can I eat lunch")
    assert not plain.answer.startswith(RANKING_CAPTION)


@pytest.mark.asyncio
async def test_ab4_ranking_question_with_no_catalog_venues_is_a_retrieval_miss():
    resp = await _ask("top dinner spots", venues=[])
    assert resp.tier == TrustTier.REFUSE
    assert resp.path == AskPath.RETRIEVAL_MISS
    assert resp.answer == "I don't have catalog options matching that in this region right now."


@pytest.mark.asyncio
async def test_ab5_compare_and_out_of_scope_keep_their_routes():
    assert classify_ask_intent("which one is best of the two cafes") == AskIntent.COMPARE
    assert classify_ask_intent("best time to visit") == AskIntent.OUT_OF_SCOPE
    assert classify_ask_intent("tell me a joke") == AskIntent.OUT_OF_SCOPE
    joke = await _ask("tell me a joke")
    assert joke.path == AskPath.OUT_OF_SCOPE
    assert joke.answer == OUT_OF_SCOPE_COPY
    assert "local food" not in joke.answer


@pytest.mark.asyncio
async def test_ab6_no_rating_stars_or_reviews_and_no_google_call(google_calls):
    for question in ("best restaurant", "top dinner spots", "recommend a good cafe"):
        resp = await _ask(question)
        lower = resp.answer.lower()
        for word in ("rating", "stars", "reviews"):
            assert word not in lower, (question, word)
        assert not re.search(r"\d(\.\d)?\s*(/\s*5|star)", lower), question
    assert google_calls == []
