# arbiter
### stat arb × prediction market signal engine

> an agentic system that exploits the information lag between decentralized prediction markets and equity spread pricing, using gemini flash as the core reasoning layer.

---

## what it does

traditional statistical arbitrage asks: *will this spread revert?*

arbiter asks: *does the prediction market agree?*

when an equity pair spread crosses a z-score threshold, arbiter fires a gemini flash agent that searches polymarket for a semantically linked macro contract, computes the implied probability from both markets, and synthesizes a bloomberg-style trade brief quantifying the exact disagreement between what equity markets and prediction markets are pricing.

**the core insight:** polymarket aggregates informed macro opinion faster than equity prices fully adjust. the gap between `P_poly` and `P_implied` is the alpha.

---

## how it works

### 1. the pair universe

the 32 cointegrated pairs in `live_ranked_pairs.csv` were produced by a full statistical screen across the S&P 500 universe. see the [cointegration screening repo →](https://github.com/yourusername/your-statarb-repo) for the full methodology.

**screening pipeline:**
- **engle-granger cointegration test** — `coint_pvalue < 0.05` required
- **hurst exponent** — `hurst_exp < 0.5` confirms mean reversion. below `0.20` = HIGH quality tier
- **half-life of mean reversion** — fit from ornstein-uhlenbeck process. determines position holding window and pre-signal time-to-dislocation estimate. if a spread hasn't reverted within the half-life window, the agent triggers a thesis invalidation flag
- **hedge ratio** — OLS regression β from `log(P_y) = β·log(P_x) + ε`
- **correlation filter** — pearson > 0.70 required
- **composite score** — weighted combination of all above, normalized to [0,1]

result: 32 sector-diversified pairs across utilities, financials, insurance, real estate, homebuilders, and energy.

---

### 2. the agentic loop

each signal triggers a gemini flash tool-calling loop, manually managed with a hard cap of 8 iterations:

```
signal (z-score breach)
        │
        ▼
get_spread_metrics(ticker_a, ticker_b)
→ live z-score, spread mean, std, hedge ratio, half-life
        │
        ▼
get_market_odds(query)
→ TF-IDF cosine similarity across 200 active polymarket contracts
→ similarity < 0.30: sector macro fallbacks fire
→ no match: NO_MARKET_LINK brief built in python, gemini skipped
        │
        ▼
get_news_context(equity_context, market_question)
→ newsapi.org fetch (5 headlines)
→ gemini flash summarization → sentiment + key_themes
        │
        ▼
compute_implied_equity_probability(z_score, delta)
→ sigmoid bridge formula (see below)
→ delta assigned by gemini based on news context
        │
        ▼
synthesize trade brief JSON
→ signal_type: LONG_SPREAD | SHORT_SPREAD | NO_TRADE | NO_MARKET_LINK
→ confidence: HIGH | MEDIUM | LOW
→ thesis + edge_quantification + risk + plain-english tldr
```

**forced synthesis fallback:** when the 8-call cap is hit, a final `generate_content` call fires with `tools=[]` — a brief is always produced.

---

### 3. the sigmoid bridge

the core mathematical claim: polymarket probability and equity spread z-scores can be bridged through a context-weighted sigmoid.

$$P_{implied} = \frac{1}{1 + e^{-1.5 \cdot \delta \cdot (|z| - 2.2)}}$$

| parameter | meaning |
|---|---|
| `\|z\|` | absolute z-score of the spread |
| `δ ∈ [0.5, 1.5]` | directional alignment score assigned by gemini |
| `2.2` | centering constant — aligns with standard significance threshold |
| `1.5` | steepness — controls how sharply conviction rises with z-score |

**the edge:**

$$\text{edge} = P_{poly} - P_{implied}$$

positive edge → polymarket is more confident than equity → trade in the direction polymarket implies.

**delta assignment (gemini's primary judgment task):**

| delta | condition |
|---|---|
| `1.5` | news strongly confirms the directional thesis |
| `1.0` | news is related but not causally direct |
| `0.5` | news contradicts the direction or is noise |

---

## system architecture

```
┌─────────────────────────────────────────────────────────┐
│                     frontend (react)                      │
│  signal feed · disagreement scatter · pre-signal panel   │
│  gemini vision panel · SSE live stream                   │
└───────────────────────┬─────────────────────────────────┘
                        │ SSE / REST
┌───────────────────────▼─────────────────────────────────┐
│                  fastapi backend                          │
│  /briefs (SSE)  /presignals  /analyze-image  /health     │
└───────┬───────────────┬─────────────────────────────────┘
        │               │
┌───────▼──────┐ ┌──────▼───────────┐
│ stat arb     │ │  presignal       │
│ emitter      │ │  scanner         │
│              │ │                  │
│ samples from │ │ scans polymarket │
│ 32 ranked    │ │ contracts for    │
│ pairs at 45s │ │ high-prob moves  │
│ intervals    │ │ before equity    │
│              │ │ fires            │
└───────┬──────┘ └──────────────────┘
        │
┌───────▼──────────────────────────────────────────────────┐
│              gemini flash orchestrator                     │
│                                                           │
│  TTL join consumer (asyncio.Queue)                        │
│  semaphore-gated concurrency (max 2 concurrent signals)   │
│  exponential backoff retry (max 4 attempts, 15s base)     │
│  hard tool-call cap (8 iterations per signal)             │
│  forced synthesis fallback on cap hit                     │
└───────┬──────────────────────────────────────────────────┘
        │
┌───────▼──────────────────────────────────────────────────┐
│                     tool layer                            │
├──────────────┬───────────────┬───────────────────────────┤
│ spread.py    │ polymarket.py │ news.py                   │
│              │               │                           │
│ yfinance     │ gamma API     │ newsapi.org               │
│ live spread  │ TF-IDF cosine │ gemini flash              │
│ computation  │ similarity    │ summarization             │
│ z-score      │ semantic      │ sentiment +               │
│ hedge ratio  │ contract      │ key themes                │
│ half-life    │ matching      │                           │
└──────────────┴───────────────┴───────────────────────────┘
```

---

## novel features

### pre-signal panel — poly leads equity

the architectural inversion that differentiates arbiter. instead of waiting for equity z-scores to fire, the pre-signal scanner continuously monitors polymarket contracts and surfaces pairs where:

- polymarket conviction is high (`probability ≥ 0.55`)
- the contract maps to the pair's sector
- the equity z-score hasn't triggered yet (`|z| < 1.8`)

estimated time-to-dislocation: `est_days = half_life / 2`

pre-signal strength score:
```
strength = 0.4 × P_poly + 0.4 × pair_score + 0.2 × z_headroom
```

### gemini multimodal vision

the `/analyze-image` endpoint accepts chart screenshots, earnings slides, or news images. gemini's vision model extracts:

- `sentiment` — bullish | bearish | neutral
- `catalyst` — specific macro event identified
- `affected_sectors` — list of impacted sectors
- `suggested_delta` — 0.5 | 1.0 | 1.5
- `confidence` — HIGH | MEDIUM | LOW

the suggested delta maps directly to the orchestrator's delta assignment scale, allowing visual market data to inform conviction scoring without manual intervention.

### sector-based macro fallbacks

when no polymarket contract clears the similarity threshold, the orchestrator pivots to pre-baked sector queries:

```python
SECTOR_MACRO_QUERIES = {
    "financials":  ["Will the Fed cut rates in 2026?", "US bank regulation 2026", ...],
    "utilities":   ["Will the Fed cut rates in 2026?", "US energy regulation 2026", ...],
    "realestate":  ["Will the Fed cut rates in 2026?", "US housing market crash", ...],
    "energy":      ["oil price 2026", "OPEC production cut", ...],
}
```

### forced synthesis fallback

when the 8-iteration tool-call cap is hit, rather than returning null, the orchestrator fires a final `generate_content` call with `tools=[]` and an explicit synthesis prompt — a brief is always produced, even under adversarial tool-loop conditions.

---

## suppression logic

two layers prevent low-quality signals from reaching the desk:

**quantitative guard** (`validate_directional_consistency()`):
- `p_poly < 0.3` and `p_imp < 0.3` → forced `NO_TRADE`
- sigmoid saturation (`p_imp < 0.05` or `> 0.95`) → confidence forced to `LOW`
- directional disagreement between markets → confidence downgraded

**threshold suppression:**
- emitter only fires signals with `|z| > 1.8`
- below this threshold the dislocation is not statistically significant

**half-life defense:**
- if a spread hasn't reverted within the half-life window, the agent triggers a thesis invalidation flag
- the half-life is the empirically derived exit clock — not an arbitrary timeout

---

## concurrency and rate limiting

designed to operate within gemini free-tier limits (15 RPM):

| setting | value |
|---|---|
| max concurrent signals | 2 (semaphore-gated) |
| emit interval | 45s ± 5s jitter |
| retry attempts | 4 with exponential backoff |
| base retry delay | 15s, capped at 90s |
| brief history buffer | 50 briefs (replayed to new SSE connections) |

---

## stack

| layer | technology |
|---|---|
| frontend | react, vite, tailwind css |
| backend | python, fastapi, uvicorn |
| streaming | server-sent events (SSE) |
| ai | google gemini flash (google-genai SDK) |
| equity data | yfinance |
| prediction markets | polymarket gamma API |
| semantic search | TF-IDF cosine similarity |
| news | newsapi.org + gemini flash summarization |
| pair screening | engle-granger, hurst exponent, ornstein-uhlenbeck |

---

## running locally

```bash
# backend
cd backend
pip install -r requirements.txt
python -m uvicorn main:app --reload --port 8000

# frontend
npm install
npm run dev
```

**.env:**
```
GOOGLE_API_KEY=your_gemini_key
NEWS_API_KEY=your_newsapi_key
```

---

## project structure

```
arbiter/
├── backend/
│   ├── main.py              # fastapi app, SSE streaming, startup
│   ├── orchestrator.py      # gemini agentic loop, tool dispatch, retry logic
│   ├── emitter.py           # stat arb signal emitter from ranked pairs
│   ├── polymarket.py        # gamma API client, TF-IDF semantic search
│   ├── presignal.py         # polymarket-first pre-signal scanner
│   ├── spread.py            # live spread computation via yfinance
│   ├── news.py              # newsapi fetch + gemini summarization
│   ├── semantic.py          # TF-IDF vectorizer, cosine similarity
│   ├── scan_agent.py        # polymarket market discovery and filtering
│   ├── data_pipeline.py     # welford online normalization, feature windowing
│   ├── tcn_model.py         # temporal convolutional network (TCN)
│   └── live_ranked_pairs.csv
├── src/
│   ├── app.jsx              # root layout, SSE connection, state management
│   ├── SignalFeed.jsx        # left panel signal list
│   ├── TradeBrief.jsx       # main brief display
│   ├── AlphaScatter.jsx     # disagreement scatter plot
│   ├── PreSignalPanel.jsx   # pre-signal queue
│   └── ImageAnalysis.jsx    # gemini vision upload panel
└── README.md
```

---

## pair universe source

the 32 cointegrated pairs were generated by a separate statistical arbitrage screening pipeline. full methodology including the engle-granger implementation, hurst exponent calculation, and ornstein-uhlenbeck half-life fitting available at:

**[→ cointegration screening repo](https://github.com/DerekNest/StatisticalArbitrageEngine)**

---

## built for devfest washu 2026 · fintech track