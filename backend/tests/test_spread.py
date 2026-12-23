import numpy as np
import pandas as pd
import pytest

import spread


def test_live_zscore_uses_the_last_40_days(monkeypatch):
    rng = np.random.default_rng(0)
    x = 4 + np.cumsum(rng.normal(0, 0.01, 60))
    y = 0.8 * x + rng.normal(0, 0.02, 60)
    close = pd.DataFrame({"A": np.exp(y), "B": np.exp(x)})
    monkeypatch.setattr(spread.yf, "download", lambda *a, **k: {"Close": close})
    out = spread.get_spread_metrics("A", "B", hedge_ratio=0.8)
    window = (y - 0.8 * x)[-40:]
    assert out["data_source"] == "live"
    assert out["z_score"] == pytest.approx((window[-1] - window.mean()) / window.std(), abs=1e-3)


def test_falls_back_to_the_signal_when_prices_are_missing(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("offline")
    monkeypatch.setattr(spread.yf, "download", fail)
    out = spread.get_spread_metrics("A", "B", hedge_ratio=0.8, spread_std=0.02, z_score=-2.1)
    assert (out["z_score"], out["hedge_ratio"], out["data_source"]) == (-2.1, 0.8, "fallback_csv")
