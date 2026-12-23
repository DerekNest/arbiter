import pytest

import polymarket
import semantic

CONTRACTS = [
    {"id": "1", "question": "Will the Fed cut rates in March?", "probability": 0.62},
    {"id": "2", "question": "Will crude oil close above $90?", "probability": 0.31},
    {"id": "3", "question": "Will the Lakers win the title?", "probability": 0.2},
]


@pytest.fixture(autouse=True)
def index():
    semantic.build_index(CONTRACTS)
    yield
    semantic.build_index([])


def test_same_words_match_exactly():
    hit = polymarket.get_market_odds("will the fed cut rates in march")
    assert hit["id"] == "1" and hit["similarity"] == 1.0 and hit["probability"] == 0.62


def test_unrelated_query_is_not_matched():
    assert polymarket.get_market_odds("semiconductor export licences") is None


def test_threshold_is_inclusive_and_defaults_to_035():
    query = "fed oil"
    score = semantic.get_top_candidates(query, 1)[0]["similarity"]
    assert 0 < score < 1
    raw = max(semantic._cosine_similarity(semantic._vectorize_query(query), d) for d in semantic._tfidf_matrix)
    assert semantic.get_market_odds(query, threshold=raw) is not None
    assert semantic.get_market_odds(query, threshold=raw + 1e-9) is None
    assert (polymarket.get_market_odds(query) is not None) == (raw >= 0.35)


def test_scores_between_the_two_defaults_are_rejected(monkeypatch):
    monkeypatch.setattr(semantic, "_cosine_similarity", lambda a, b: 0.349)
    assert polymarket.get_market_odds("anything") is None
    monkeypatch.setattr(semantic, "_cosine_similarity", lambda a, b: 0.35)
    assert polymarket.get_market_odds("anything") is not None


def test_empty_index_and_empty_query():
    assert polymarket.get_market_odds("") is None
    semantic.build_index([])
    assert polymarket.get_market_odds("fed") is None


def test_result_is_a_copy():
    polymarket.get_market_odds("will the fed cut rates in march")["question"] = "changed"
    assert semantic.POLYMARKET_CACHE[0]["question"] == CONTRACTS[0]["question"]
    assert "similarity" not in semantic.POLYMARKET_CACHE[0]
