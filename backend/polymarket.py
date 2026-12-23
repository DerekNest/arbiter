"""
backend/polymarket.py  —  polymarket cache layer for arbiter

two responsibilities:
  1. refresh_cache(): called once at FastAPI startup via main.py @app.on_event("startup").
     uses PolymarketScanner from scan_agent.py to fetch and qualify active markets,
     then builds the TF-IDF semantic index via semantic.build_index().

  2. get_market_odds(query): called by orchestrator.dispatch_tool() when Gemini
     requests the get_market_odds tool. runs semantic search against the index
     built by refresh_cache() and returns the best-matching contract dict.

dependency graph:
  polymarket.py
    → scan_agent.PolymarketScanner  (http fetching, qualification filters)
    → semantic.build_index          (TF-IDF index construction)
    → semantic.get_market_odds      (cosine similarity search)

thread safety:
  refresh_cache() is async and runs once before any tool calls are dispatched.
  get_market_odds() is sync and called from dispatch_tool() inside an executor.
  the semantic index is a module-level list — safe because refresh completes
  before any tool calls are in flight (enforced by FastAPI startup ordering).
"""

import asyncio
import logging
from typing import Optional

import aiohttp

from scan_agent import PolymarketScanner
from semantic import build_index
from semantic import get_market_odds as _semantic_search

SECTOR_MACRO_QUERIES = {
    "financials": ["Will the Fed cut rates in 2026?", "US bank regulation 2026", "financial crisis recession"],
    "utilities":  ["Will the Fed cut rates in 2026?", "US energy regulation 2026", "electricity demand 2026"],
    "realestate": ["Will the Fed cut rates in 2026?", "US housing market crash", "commercial real estate 2026"],
    "healthcare": ["US drug pricing regulation 2026", "Medicare cuts 2026", "healthcare inflation"],
    "technology": ["AI regulation 2026", "tech sector recession", "interest rates tech stocks"],
    "energy":     ["oil price 2026", "OPEC production cut", "US energy policy 2026"],
    "consumer":   ["US recession 2026", "consumer spending decline", "tariffs consumer goods"],
    "industrial": ["US tariffs 2026", "manufacturing recession", "infrastructure spending"],
    "default":    ["Will the Fed cut rates in 2026?", "US recession 2026", "tariffs trade war"],
}

logger = logging.getLogger(__name__)

# module-level cache — populated by refresh_cache(), read by get_contract_cache()
_cached_contracts: list[dict] = []


def get_contract_cache() -> list[dict]:
    """returns the last-built contract list for use by presignal scanner."""
    return _cached_contracts


async def refresh_cache() -> None:
    """
    fetches active polymarket contracts and builds the TF-IDF semantic index.

    called once at startup from main.py. uses PolymarketScanner.fetch_qualified()
    which applies the full filter stack from scan_agent.py:
      - price filter:   [0.15, 0.85]   — excludes near-resolved markets
      - volume filter:  > $5k 24h      — ensures meaningful tape exists
      - expiry filter:  > 24h from now — avoids flash/settlement markets
      - category filter: ALLOWED_TAGS in scan_agent.py, when gamma returns tags

    we do NOT call enrich_with_books() here — book depth enrichment requires
    a yes_token_id per-market CLOB fetch and adds ~10s of latency at startup.
    for semantic matching purposes, question text + yes_price from gamma is enough.

    the resulting contracts list is passed to semantic.build_index(), which
    constructs the TF-IDF matrix used by all subsequent get_market_odds() calls.

    raises: does not raise — logs warning and returns with empty index on failure
            so the rest of the FastAPI startup is not blocked.
    """
    try:
        async with aiohttp.ClientSession() as session:
            scanner = PolymarketScanner(session)

            # fetch_qualified returns List[tuple[MarketSnapshot, float]]
            # where float is volume_24h — not needed for semantic indexing
            pairs = await scanner.fetch_qualified()

        contracts = [
            {
                "id":          snap.market_id,
                "question":    snap.question,
                # yes_price is the market's current implied probability
                "probability": round(snap.yes_price, 4),
            }
            for snap, _volume in pairs
            if snap.question  # guard against rare empty-question markets
        ]

        build_index(contracts)
        _cached_contracts.clear()
        _cached_contracts.extend(contracts)
        logger.info(f"[polymarket] indexed {len(contracts)} active contracts")

    except Exception as exc:
        # startup must not crash if polymarket is unreachable —
        # the semantic index will be empty and get_market_odds will return None
        logger.error(f"[polymarket] refresh_cache failed: {exc}")
        build_index([])


def get_market_odds(query: str, threshold: float = 0.35) -> Optional[dict]:
    """
    finds the polymarket contract most semantically similar to the equity signal context.

    called by orchestrator.dispatch_tool() when Gemini requests the get_market_odds tool.
    delegates entirely to semantic._semantic_search(), which runs TF-IDF cosine similarity
    against the index built by refresh_cache().

    args:
        query:     natural language description of the equity pair signal context.
                   Gemini constructs this from the pair tickers + spread action + news context.
        threshold: minimum cosine similarity to accept a match. 0.35 is the operational
                   floor — below this, the match is noise and the signal should be
                   classified as NO_MARKET_LINK by Gemini.

    returns:
        dict with keys {"id", "question", "probability", "similarity"} if a match
        clears the threshold, or None if no contract matches well enough.
        the orchestrator's dispatch_tool() returns {"error": "no_match"} to Gemini
        when this returns None, which triggers the NO_MARKET_LINK halt path.
    """
    result = _semantic_search(query, threshold=threshold)

    if result is None:
        logger.debug(f"[polymarket] no match above threshold={threshold} for query: {query[:80]}")
        return None

    logger.info(
        f"[polymarket] matched: '{result['question'][:60]}' "
        f"(similarity={result['similarity']:.3f}, prob={result['probability']:.3f})"
    )
    return result
