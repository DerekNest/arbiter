import math
import re
from typing import Optional

# ── Pre-fetched contract cache (populate at startup via Polymarket REST API) ──
POLYMARKET_CACHE: list[dict] = []
# each entry: {"id": str, "question": str, "probability": float}


def _tokenize(text: str) -> list[str]:
    """Lowercase, strip punctuation, split on whitespace."""
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]", "", text)
    return text.split()


def _build_tfidf_index(docs: list[str]) -> tuple[list[dict], dict]:
    N = len(docs)
    tokenized = [_tokenize(doc) for doc in docs]

    df: dict[str, int] = {}
    for tokens in tokenized:
        for term in set(tokens):
            df[term] = df.get(term, 0) + 1

    idf = {term: math.log((N + 1) / (count + 1)) + 1 for term, count in df.items()}

    matrix = []
    for tokens in tokenized:
        tf: dict[str, float] = {}
        for term in tokens:
            tf[term] = tf.get(term, 0) + 1
        total = len(tokens) if tokens else 1
        vec = {term: (count / total) * idf.get(term, 1.0) for term, count in tf.items()}
        matrix.append(vec)

    return matrix, idf


def _cosine_similarity(vec_a: dict, vec_b: dict) -> float:
    dot = sum(vec_a.get(t, 0) * vec_b.get(t, 0) for t in vec_b)
    norm_a = math.sqrt(sum(v ** 2 for v in vec_a.values()))
    norm_b = math.sqrt(sum(v ** 2 for v in vec_b.values()))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


# ── Module-level index (rebuilt when cache is refreshed) ─────────
_tfidf_matrix: list[dict] = []
_idf_map: dict = {}


def build_index(contracts: list[dict]) -> None:
    global POLYMARKET_CACHE, _tfidf_matrix, _idf_map
    POLYMARKET_CACHE = contracts
    docs = [c["question"] for c in contracts]
    _tfidf_matrix, _idf_map = _build_tfidf_index(docs)


def _vectorize_query(query: str) -> dict:
    """Shared query vectorization used by both search functions."""
    query_tokens = _tokenize(query)
    tf: dict[str, float] = {}
    for term in query_tokens:
        tf[term] = tf.get(term, 0) + 1
    total = len(query_tokens) if query_tokens else 1
    return {
        term: (count / total) * _idf_map.get(term, 1.0)
        for term, count in tf.items()
    }


def get_market_odds(query: str, threshold: float = 0.30) -> Optional[dict]:
    """
    Finds the Polymarket contract most semantically similar to `query`.
    Returns the best match dict with injected similarity score,
    or None if no contract clears the threshold.
    Threshold lowered to 0.30 — financial queries against geopolitical
    contract text rarely exceed 0.35 due to vocabulary mismatch.
    """
    if not POLYMARKET_CACHE or not _tfidf_matrix:
        return None

    query_vec = _vectorize_query(query)
    scores = [_cosine_similarity(query_vec, doc_vec) for doc_vec in _tfidf_matrix]
    best_idx = max(range(len(scores)), key=lambda i: scores[i])
    best_score = scores[best_idx]

    if best_score < threshold:
        return None

    result = dict(POLYMARKET_CACHE[best_idx])
    result["similarity"] = round(best_score, 4)
    return result


def get_top_candidates(query: str, n: int = 3) -> list[dict]:
    """
    Returns top-n matches regardless of threshold, for diagnostic logging.
    Used by polymarket.get_market_odds to log what's close even on misses.
    """
    if not POLYMARKET_CACHE or not _tfidf_matrix:
        return []

    query_vec = _vectorize_query(query)
    scores = [_cosine_similarity(query_vec, doc_vec) for doc_vec in _tfidf_matrix]

    # Sort descending, take top-n with non-zero score
    ranked = sorted(
        ((i, s) for i, s in enumerate(scores) if s > 0),
        key=lambda x: x[1],
        reverse=True,
    )[:n]

    return [
        {**POLYMARKET_CACHE[i], "similarity": round(s, 4)}
        for i, s in ranked
    ]