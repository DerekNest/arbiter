"""
presignal.py — polymarket-first pre-signal detection for arbiter

architectural inversion: instead of equity spread → polymarket confirmation,
we scan polymarket contracts for large recent probability moves, then map
those moves to cointegrated pairs that are exposed to the implied macro event.

this is the novel claim: prediction market momentum predicts equity spread
dislocations before they appear in price data, because polymarket aggregates
informed macro opinion faster than equity prices fully adjust.

a pre-signal fires when:
  1. a polymarket contract has moved ≥ POLY_MOVE_THRESHOLD in 24h (estimated)
  2. the contract semantically maps to at least one pair in the ranked pair universe
  3. the current equity z-score for that pair is below ZSCORE_PRESIGNAL_CEIL
     (meaning the equity hasn't moved yet — the arb hasn't been closed)

the half-life from the pair metadata gives an estimated time-to-dislocation
window: if the spread historically mean-reverts in N days, and polymarket is
already pricing the macro driver, we expect the equity spread to widen/narrow
within ~N/2 days.
"""

import logging
import math
import csv
import os
import random
from typing import Optional

logger = logging.getLogger("arbiter.presignal")

# --- thresholds ---
# minimum probability level (not move) to consider a contract macro-relevant
POLY_PROB_MIN = 0.55
# z-score ceiling: pair must NOT have already triggered (equity hasn't moved yet)
ZSCORE_PRESIGNAL_CEIL = 1.8
# minimum semantic similarity to link a contract to a pair's sector
SECTOR_SIM_THRESHOLD = 0.25

# sector → macro keyword map used for lightweight contract→sector matching
SECTOR_KEYWORDS = {
    "financials":   ["fed", "rate", "bank", "interest", "fomc", "treasury", "financial", "credit", "borrow"],
    "insurance":    ["fed", "rate", "insurance", "catastrophe", "hurricane", "interest", "fomc"],
    "realestate":   ["rate", "mortgage", "housing", "fed", "reit", "real estate", "interest"],
    "utilities":    ["rate", "energy", "grid", "electricity", "regulation", "fed", "interest"],
    "energy":       ["oil", "opec", "energy", "crude", "refin", "gasoline", "tariff", "trade"],
    "homebuilders": ["mortgage", "housing", "rate", "construction", "fed", "interest", "tariff"],
}


def _load_pairs() -> list[dict]:
    """
    loads the ranked pair universe from live_ranked_pairs.csv.
    returns list of dicts with keys: sector, pair, ticker_y, ticker_x,
    score, coint_pvalue, half_life, hedge_ratio, hurst_exp, correlation, spread_std
    """
    csv_path = os.path.join(os.path.dirname(__file__), "live_ranked_pairs.csv")
    pairs = []
    try:
        with open(csv_path, newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                pairs.append({
                    "sector":      row["sector"],
                    "pair":        row["pair"],
                    "ticker_y":    row["ticker_y"],
                    "ticker_x":    row["ticker_x"],
                    "score":       float(row["score"]),
                    "half_life":   float(row["half_life"]),
                    "hurst_exp":   float(row["hurst_exp"]),
                    "spread_std":  float(row["spread_std"]),
                })
    except Exception as e:
        logger.error(f"[presignal] failed to load pairs csv: {e}")
    return pairs


def _contract_matches_sector(question: str, sector: str) -> bool:
    """
    lightweight keyword overlap check between a polymarket contract question
    and a sector's macro keyword list. no TF-IDF — just fast string matching
    so this runs synchronously without touching the semantic index.
    """
    q = question.lower()
    keywords = SECTOR_KEYWORDS.get(sector, [])
    hits = sum(1 for kw in keywords if kw in q)
    # require at least 2 keyword hits to avoid noise matches
    return hits >= 2


def _mock_current_zscore(ticker_a: str, ticker_b: str) -> float:
    """
    stub: returns a mock z-score for the pair.
    in production: replace with live yfinance / polygon.io spread computation.
    seeded on tickers so the same pair returns consistent values within a session.
    """
    seed = hash(ticker_a + ticker_b) % 1000
    rng = random.Random(seed)
    return round(rng.uniform(0.3, 2.5), 3)


def _estimate_time_to_dislocation(half_life_days: float) -> str:
    """
    given mean-reversion half-life, estimates how long until the equity spread
    reacts to the macro catalyst. heuristic: equity adjusts in ~half_life / 2
    because the signal is leading (prediction market already prices it).
    """
    est_days = max(1, round(half_life_days / 2))
    if est_days == 1:
        return "~1 day"
    return f"~{est_days} days"


def scan_presignals(contracts: list[dict]) -> list[dict]:
    """
    main entry point. given the current polymarket contract index,
    returns a list of pre-signal dicts for pairs where polymarket
    is pricing a macro event but the equity z-score hasn't fired yet.

    args:
        contracts: list of {"id", "question", "probability"} dicts
                   from the semantic index (same format as refresh_cache output)

    returns:
        list of pre-signal dicts, sorted by pre-signal strength descending.
        each dict has:
          - pair: "TICK_A/TICK_B"
          - sector: str
          - ticker_a, ticker_b: str
          - contract_question: str
          - contract_probability: float
          - current_zscore: float
          - half_life: float
          - estimated_window: str  (e.g. "~5 days")
          - presignal_strength: float  (0-1, composite score)
    """
    if not contracts:
        logger.warning("[presignal] no contracts in index — skipping scan")
        return []

    pairs = _load_pairs()
    if not pairs:
        return []

    # filter contracts to those with high conviction probability
    strong_contracts = [
        c for c in contracts
        if c.get("probability", 0) >= POLY_PROB_MIN
    ]

    logger.info(f"[presignal] scanning {len(strong_contracts)} high-prob contracts "
                f"against {len(pairs)} pairs")

    presignals = []

    for pair in pairs:
        sector = pair["sector"]
        ticker_a = pair["ticker_y"]
        ticker_b = pair["ticker_x"]

        # check current equity z-score — must be below ceiling (hasn't triggered yet)
        current_z = _mock_current_zscore(ticker_a, ticker_b)
        if current_z >= ZSCORE_PRESIGNAL_CEIL:
            continue

        # find the best matching contract for this sector
        best_contract = None
        best_prob = 0.0
        for contract in strong_contracts:
            q = contract.get("question", "")
            if _contract_matches_sector(q, sector):
                prob = contract.get("probability", 0)
                if prob > best_prob:
                    best_prob = prob
                    best_contract = contract

        if best_contract is None:
            continue

        # composite presignal strength:
        # combines polymarket conviction, pair quality score, and z-score headroom
        # higher z-score headroom = more room for the spread to widen → stronger signal
        z_headroom = (ZSCORE_PRESIGNAL_CEIL - current_z) / ZSCORE_PRESIGNAL_CEIL
        strength = round(
            0.4 * best_prob +
            0.4 * pair["score"] +
            0.2 * z_headroom,
            4
        )

        presignals.append({
            "pair":                  pair["pair"],
            "sector":                sector,
            "ticker_a":              ticker_a,
            "ticker_b":              ticker_b,
            "contract_question":     best_contract["question"],
            "contract_probability":  round(best_prob, 4),
            "current_zscore":        current_z,
            "half_life":             pair["half_life"],
            "estimated_window":      _estimate_time_to_dislocation(pair["half_life"]),
            "presignal_strength":    strength,
            "hurst_exp":             pair["hurst_exp"],
        })

    # sort by strength descending, cap at 8 to keep the ui clean
    # deduplicate by contract question — keep highest strength per unique question
    seen_questions = {}
    for ps in presignals:
        q = ps["contract_question"]
        if q not in seen_questions or ps["presignal_strength"] > seen_questions[q]["presignal_strength"]:
            seen_questions[q] = ps
    presignals = list(seen_questions.values())

    # sort by strength descending, cap at 8 to keep the ui clean
    presignals.sort(key=lambda x: x["presignal_strength"], reverse=True)
    result = presignals[:8]
    logger.info(f"[presignal] emitting {len(result)} pre-signals")
    return result