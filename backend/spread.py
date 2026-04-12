# spread.py
import yfinance as yf
import numpy as np
import logging

logger = logging.getLogger(__name__)

def get_spread_metrics(ticker_a: str, ticker_b: str, **kwargs) -> dict:
    """
    rolling OLS z-score over 40-day window.
    hedge_ratio seeded from kwargs if passed from emitter signal.
    falls back to csv spread_std if yfinance is unavailable.
    """
    seed_hedge_ratio = kwargs.get('hedge_ratio', None)
    seed_spread_std = kwargs.get('spread_std', None)

    try:
        data = yf.download(
            [ticker_a, ticker_b], period="60d", progress=False, auto_adjust=True
        )['Close']

        if data.empty or ticker_a not in data.columns or ticker_b not in data.columns:
            raise ValueError("missing price data")

        log_y = np.log(data[ticker_a].dropna())
        log_x = np.log(data[ticker_b].dropna())
        aligned = log_y.align(log_x, join='inner')
        log_y, log_x = aligned

        # use seeded hedge ratio if available (from cointegration output)
        # otherwise compute OLS on available data
        if seed_hedge_ratio is not None:
            beta = seed_hedge_ratio
        else:
            x_dm = log_x.values - log_x.values.mean()
            y_dm = log_y.values - log_y.values.mean()
            beta = float(np.dot(x_dm, y_dm) / np.dot(x_dm, x_dm))

        spread = log_y.values - beta * log_x.values
        window = 40
        if len(spread) < window:
            raise ValueError(f"only {len(spread)} days of data, need {window}")

        rolling_mean = np.array([spread[max(0,i-window):i].mean() for i in range(window, len(spread)+1)])
        rolling_std  = np.array([spread[max(0,i-window):i].std()  for i in range(window, len(spread)+1)])

        current_z = float((spread[-1] - rolling_mean[-1]) / rolling_std[-1])

        return {
            "ticker_a": ticker_a,
            "ticker_b": ticker_b,
            "z_score": round(current_z, 4),
            "spread_mean": round(float(rolling_mean[-1]), 6),
            "spread_std": round(float(rolling_std[-1]), 6),
            "hedge_ratio": round(beta, 4),
            "window_days": window,
            "data_source": "live"
        }

    except Exception as exc:
        # graceful fallback to csv-seeded values — critical for demo stability
        logger.warning(f"yfinance fallback for {ticker_a}/{ticker_b}: {exc}")
        return {
            "ticker_a": ticker_a,
            "ticker_b": ticker_b,
            "z_score": kwargs.get('z_score', 2.5),
            "spread_mean": 0.0,
            "spread_std": seed_spread_std or 0.025,
            "hedge_ratio": seed_hedge_ratio or 1.0,
            "window_days": 40,
            "data_source": "fallback_csv"
        }