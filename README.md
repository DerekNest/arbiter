# arbiter
### stat arb × prediction market signal engine

[![ci](https://github.com/DerekNest/arbiter/actions/workflows/ci.yml/badge.svg)](https://github.com/DerekNest/arbiter/actions/workflows/ci.yml)

> a hackathon prototype in which a gemini flash agent compares equity pair signals with related polymarket contracts and writes a short trade brief about where they disagree.

built solo in april 2026 for the devfest washu fintech track.

---

## status and limitations

this is a prototype. it has never been backtested, and nothing in this repo shows that it makes money.

- **the main idea is an untested hypothesis.** the project asks whether prediction markets react to macro news before equity spreads do. nothing here measures that.
- **the signal feed is simulated.** the emitter picks a random pair from the csv every 45 seconds or so and draws a random z-score with `|z|` between 1.8 and 3.8. the widen or narrow label is a coin flip. the agent then looks up the real 40-day z-score from yahoo finance prices, which is often much smaller than the simulated one.
- **the pre-signal panel uses placeholder z-scores.** `_mock_current_zscore()` returns a random number for each pair. the polymarket contracts and probabilities in the panel are real.
- **the pairs come from an early screen.** the [StatisticalArbitrageEngine](https://github.com/DerekNest/StatisticalArbitrageEngine) repo that produced them has since withdrawn its published backtest results and now reports no demonstrated edge. 7 of the 32 pairs have a cointegration p-value above 0.05, and one has a negative hedge ratio.
- **the sigmoid constants are set by hand.** the center of 2.2 matches the default entry z-score in the screening repo. the steepness of 1.5 was picked by hand. neither was fitted to outcomes, so `P_implied` is a score between 0 and 1 and has not been calibrated as a probability.
- **the two probabilities describe different events.** `P_poly` is the chance that a contract resolves yes. `P_implied` is a rescaled z-score. their difference is a way to rank disagreement, and it is not an expected return.
- **contract matching is word overlap.** tf-idf can link a question about rate cuts to a contract about rate increases. it also makes weak matches when no relevant contract is open.
- **gemini writes the final json.** the probabilities, signal type and edge text in a brief are the model's own output. the code checks them with a few simple rules and does not recompute them.

---

## what it does

traditional statistical arbitrage asks: *will this spread revert?*

arbiter asks: *does the prediction market agree?*

for each pair signal, arbiter runs a gemini flash agent that searches polymarket for a related macro contract, scores the spread with a sigmoid, and writes a trade brief that describes the gap between the two.

**the hypothesis:** polymarket may absorb macro news faster than equity spreads do. if so, a gap between `P_poly` and `P_implied` could carry information about where the spread goes next.

---

## how it works

### 1. the pair universe

`backend/live_ranked_pairs.csv` holds 32 pairs in utilities, financials, insurance, real estate, homebuilders and energy. they were exported from the [StatisticalArbitrageEngine](https://github.com/DerekNest/StatisticalArbitrageEngine) repo, which documents the current screening method.

each row has a score, an engle-granger p-value, a half-life, a hedge ratio, a hurst exponent, a correlation and a spread standard deviation. arbiter tags a pair `HIGH` quality when its hurst exponent is below 0.20 and its p-value is below 0.01, and `CONDITIONAL` otherwise.

---

### 2. the agentic loop

each signal starts a gemini flash tool-calling loop that runs at most 8 tools:

```
signal (simulated z-score)
        │
        ▼
get_spread_metrics(ticker_a, ticker_b)
→ live z-score, spread mean, std, hedge ratio, half-life
        │
        ▼
get_market_odds(query)
→ TF-IDF cosine similarity across up to 200 active polymarket contracts
→ similarity < 0.35: sector macro fallback queries are tried
→ still no match: a NO_MARKET_LINK brief is built in python and gemini is skipped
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

when the cap is reached, one last `generate_content` call with tools turned off asks for the brief. if that answer is empty or is not valid json, the signal is dropped and logged.

---

### 3. the sigmoid bridge

$$P_{implied} = \frac{1}{1 + e^{-1.5 \cdot \delta \cdot (|z| - 2.2)}}$$

| parameter | meaning |
|---|---|
| `\|z\|` | absolute z-score of the spread |
| `δ ∈ [0.5, 1.5]` | directional alignment score assigned by gemini, clamped in code |
| `2.2` | center, where the output is 0.5 |
| `1.5` | steepness |

the brief reports the gap between the two numbers:

$$\text{edge} = P_{poly} - P_{implied}$$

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
│ random pair  │ │ links likely     │
│ and random   │ │ polymarket       │
│ z-score at   │ │ contracts to     │
│ 45s          │ │ pairs by sector  │
│ intervals    │ │ keyword          │
└───────┬──────┘ └──────────────────┘
        │
┌───────▼──────────────────────────────────────────────────┐
│              gemini flash orchestrator                     │
│                                                           │
│  TTL consumer (asyncio.Queue, drops signals over 60s old) │
│  semaphore-gated concurrency (max 2 concurrent signals)   │
│  exponential backoff retry (max 4 attempts, 15s base)     │
│  hard tool-call cap (8 per signal)                        │
│  forced synthesis call on cap hit                         │
└───────┬──────────────────────────────────────────────────┘
        │
┌───────▼──────────────────────────────────────────────────┐
│                     tool layer                            │
├──────────────┬───────────────┬───────────────────────────┤
│ spread.py    │ polymarket.py │ news.py                   │
│              │               │                           │
│ yfinance     │ gamma API     │ newsapi.org               │
│ live spread  │ TF-IDF cosine │ gemini flash              │
│ z-score      │ similarity    │ summarization             │
│              │ contract      │ sentiment +               │
│              │ matching      │ key themes                │
└──────────────┴───────────────┴───────────────────────────┘
```

---

## other features

### pre-signal panel

the panel turns the usual order around. it starts from polymarket contracts and lists pairs where:

- the contract is priced at 0.55 or higher
- the question contains at least two keywords for the pair's sector
- the pair's z-score is below 1.8 (this z-score is a random placeholder today)

the time estimate shown is `half_life / 2`, which is a rule of thumb. the list is sorted by

```
strength = 0.4 × P_poly + 0.4 × pair_score + 0.2 × z_headroom
```

and these weights were also chosen by hand.

### gemini multimodal vision

the `/analyze-image` endpoint accepts chart screenshots, earnings slides, or news images. gemini returns a sentiment, a catalyst, the affected sectors, a suggested delta (0.5, 1.0 or 1.5) and a confidence level. the result is shown in the ui and is not fed back into the agent.

### sector-based macro fallbacks

when no polymarket contract clears the similarity threshold, the orchestrator tries a short list of queries for the pair's sector from `SECTOR_MACRO_QUERIES` in `polymarket.py`, for example "Will the Fed cut rates in 2026?" for financials.

### checks on the model's output

`validate_directional_consistency()` runs on every brief gemini writes:

- `P_poly` and `P_implied` both below 0.15: the signal is forced to `NO_TRADE`
- one above 0.5 and the other below 0.5: confidence is set to `LOW` and a note is added to the risk text

---

## concurrency and rate limiting

the defaults were chosen for the gemini free tier, which allowed 15 requests per minute when this was written:

| setting | value |
|---|---|
| max concurrent signals | 2 (semaphore-gated) |
| emit interval | 45s ± 5s jitter |
| attempts per gemini call | 4 with exponential backoff |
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
| contract matching | TF-IDF cosine similarity |
| news | newsapi.org + gemini flash summarization |

---

## running locally

you need python 3.12 or later, node 22 or later, and a gemini api key. a newsapi key is optional, and without one the news tool returns a neutral placeholder.

```bash
cp .env.example .env      # then add your keys

# backend, in one terminal
cd backend
pip install -r requirements.txt
python -m uvicorn main:app --reload --port 8000

# frontend, in another terminal, then open http://localhost:5173
cd frontend
npm ci
npm run dev
```

**tests** use a fake gemini client and need no network or keys:

```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest
```

---

## project structure

```
arbiter/
├── .env.example
├── .github/workflows/ci.yml # backend tests and frontend build
├── backend/
│   ├── main.py              # fastapi app, SSE streaming, startup
│   ├── orchestrator.py      # gemini agentic loop, tool dispatch, retry logic
│   ├── emitter.py           # simulated signal feed from the ranked pairs
│   ├── polymarket.py        # contract cache and lookup, sector fallback queries
│   ├── presignal.py         # polymarket-first pre-signal scanner
│   ├── spread.py            # live spread z-score via yfinance
│   ├── news.py              # newsapi fetch + gemini summarization
│   ├── semantic.py          # TF-IDF vectorizer, cosine similarity
│   ├── scan_agent.py        # gamma API client and market filters
│   ├── live_ranked_pairs.csv
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   └── tests/
└── frontend/
    ├── index.html
    ├── package.json
    ├── vite.config.js       # dev server, proxies api calls to :8000
    └── src/
        ├── app.jsx          # the whole ui: feed, brief, scatter, pre-signals, vision
        ├── main.jsx
        └── index.css
```
