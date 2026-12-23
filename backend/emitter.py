"""
emitter.py — seeds stat arb signals from live_ranked_pairs.csv

the pairs and their half-lives, hedge ratios and sectors come from the cointegration
scan. the z-scores and spread_action are random: this is a demo feed that exercises
the agent, and it does not watch live spreads. signal_quality is tiered by hurst exponent
and coint_pvalue so the orchestrator can pass quality context to gemini.
"""

import asyncio
import random
import logging
import os
from datetime import datetime, timezone

import pandas as pd

logger = logging.getLogger("arbiter.emitter")

# Gemini free tier is 15 RPM. Each signal can fire up to 5 generate_content
# calls. At 45s spacing + semaphore cap of 2, peak API usage stays under 10 RPM.
# Jitter of ±5s prevents burst collisions if two signals happen to align.
EMIT_INTERVAL_SECONDS = 45
EMIT_JITTER_SECONDS   = 5

# Hurst threshold for HIGH quality tier (lower = stronger mean reversion)
HURST_HIGH_THRESHOLD = 0.20
COINT_HIGH_THRESHOLD = 0.01


def _load_pairs(csv_path: str) -> list[dict]:
    """
    Loads cointegrated pairs from the ranked CSV.
    Returns list of dicts with all pair metadata attached.
    """
    try:
        df = pd.read_csv(csv_path)
        pairs = []
        for _, row in df.iterrows():
            # Determine signal quality tier from statistical properties
            is_high_quality = (
                row["hurst_exp"] < HURST_HIGH_THRESHOLD
                and row["coint_pvalue"] < COINT_HIGH_THRESHOLD
            )
            pairs.append({
                "ticker_a":      row["ticker_y"],   # ticker_y is the 'y' leg (long/short)
                "ticker_b":      row["ticker_x"],   # ticker_x is the 'x' leg (hedge)
                "pair":          row["pair"],
                "sector":        row["sector"],
                "score":         round(float(row["score"]), 4),
                "coint_pvalue":  round(float(row["coint_pvalue"]), 4),
                "half_life":     round(float(row["half_life"]), 1),
                "hedge_ratio":   round(float(row["hedge_ratio"]), 4),
                "hurst_exp":     round(float(row["hurst_exp"]), 3),
                "correlation":   round(float(row["correlation"]), 3),
                "spread_std":    round(float(row["spread_std"]), 4),
                "signal_quality": "HIGH" if is_high_quality else "CONDITIONAL",
            })
        logger.info(f"[emitter] loaded {len(pairs)} pairs from {csv_path}")
        return pairs
    except Exception as e:
        logger.error(f"[emitter] failed to load pairs csv: {e}. falling back to hardcoded pairs.")
        return _fallback_pairs()


def _fallback_pairs() -> list[dict]:
    """Minimal fallback if CSV is missing at runtime."""
    return [
        {"ticker_a": "GS", "ticker_b": "C", "pair": "GS/C", "sector": "financials",
         "score": 0.74, "coint_pvalue": 0.024, "half_life": 8.6, "hedge_ratio": 0.917,
         "hurst_exp": 0.146, "correlation": 0.833, "spread_std": 0.0275, "signal_quality": "HIGH"},
        {"ticker_a": "DUK", "ticker_b": "PPL", "pair": "DUK/PPL", "sector": "utilities",
         "score": 0.79, "coint_pvalue": 0.0001, "half_life": 6.0, "hedge_ratio": 1.010,
         "hurst_exp": 0.087, "correlation": 0.758, "spread_std": 0.0176, "signal_quality": "HIGH"},
    ]


# Z-score sampling: weighted toward realistic entry zone [1.8, 3.2]
# with occasional extremes to test the high-conviction path
def _sample_zscore() -> float:
    sign = 1 if random.random() > 0.5 else -1
    if random.random() < 0.15:
        return round(sign * random.uniform(3.2, 3.8), 3)
    return round(sign * random.uniform(1.8, 3.2), 3)


class StatArbEmitter:
    def __init__(self, queue: asyncio.Queue, csv_path: str = "live_ranked_pairs.csv"):
        self.queue = queue
        # Resolve path relative to this file's directory so it works regardless of cwd
        base_dir = os.path.dirname(os.path.abspath(__file__))
        self._pairs = _load_pairs(os.path.join(base_dir, csv_path))

    async def run(self):
        logger.info(f"[emitter] running with {len(self._pairs)} pairs, interval={EMIT_INTERVAL_SECONDS}s")
        # Wait one full quota window before first signal. This prevents the
        # first emit from hitting a rate-limit leftover from a previous run
        # or from the startup cache-refresh requests that just fired.
        
        while True:
            pair = random.choice(self._pairs)
            z_score = _sample_zscore()
            signal = {
                **pair,  # carries all CSV metadata through to orchestrator
                "z_score":       z_score,
                "spread_action": "widens_spread" if random.random() > 0.5 else "narrows_spread",
                "timestamp":     datetime.now(timezone.utc),
            }
            await self.queue.put(signal)
            logger.debug(
                f"[emitter] emitted {pair['ticker_a']}/{pair['ticker_b']} "
                f"z={z_score} quality={pair['signal_quality']}"
            )
            jitter = random.uniform(-EMIT_JITTER_SECONDS, EMIT_JITTER_SECONDS)
            await asyncio.sleep(EMIT_INTERVAL_SECONDS + jitter)
