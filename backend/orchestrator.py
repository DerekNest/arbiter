import asyncio
import json
import math
import time
import uuid
import logging
from datetime import datetime, timezone
from typing import Optional

from google import genai
from google.genai import types
from google.genai.errors import ClientError, ServerError

logger = logging.getLogger("arbiter.orchestrator")

# ── Rate-limit and concurrency config ────────────────────────────
TTL_SECONDS      = 60
TOOL_CALL_CAP    = 8        # raised from 6 — flash tends to use 6-7 before synthesizing
MODEL_ID = "gemini-flash-latest"

MAX_CONCURRENT_SIGNALS = 2

RETRY_MAX_ATTEMPTS  = 4
RETRY_BASE_DELAY_S  = 15.0
RETRY_MAX_DELAY_S   = 90.0


SYSTEM_PROMPT = """You are Arbiter, an institutional quantitative signal analyst operating within an autonomous trade brief generation system. You do not explain yourself unless asked. You reason with institutional precision and output structured JSON.

Your operating mandate:

- You receive statistical arbitrage spread signals (pair equity events where z-score exceeds an entry threshold).

- You identify semantically linked prediction market contracts on Polymarket via the get_market_odds tool.

- You assess directional consistency between equity spread dynamics and macro event probability.

- You synthesize a final trade brief with quantified conviction.

TOOL EXECUTION PROTOCOL:

1. Call get_spread_metrics to retrieve current z-score, spread mean, standard deviation, and pair metadata.

2. Call get_market_odds with the pair context to identify linked Polymarket contracts. If no match scores above 0.35 semantic similarity, set signal_type to "NO_MARKET_LINK" and halt.

3. Call get_news_context with both the equity pair ticker context and the matched Polymarket question to retrieve compressed news signal.

4. Call compute_implied_equity_probability with the z-score and the delta (directional_alignment score) you assign based on news context.

5. After completing steps 1-4, you MUST immediately output the final JSON brief. Do not call any additional tools.

DELTA ASSIGNMENT RULES (this is your primary judgment task):

- delta is a float in [0.5, 1.5].

- Assign delta = 1.5 if news context strongly confirms the directional thesis (e.g., Fed rate decision directly explains spread widening, and Polymarket contract is pricing same event).

- Assign delta = 1.0 if context is neutral or oblique -- related but not causally direct.

- Assign delta = 0.5 if news context contradicts the implied direction or is irrelevant noise.

- Do NOT assign delta based on z-score magnitude alone. It is a semantic judgment.

OUTPUT FORMAT -- return ONLY valid JSON matching this schema exactly. No preamble, no markdown, no explanation outside the JSON:

{
  "signal_id": "<uuid>",
  "timestamp": "<ISO8601>",
  "pair": {"ticker_a": "<str>", "ticker_b": "<str>"},
  "z_score": <float>,
  "spread_action": "<widens_spread | narrows_spread>",
  "polymarket_contract": {
    "id": "<str>",
    "question": "<str>",
    "probability": <float>
  },
  "directional_alignment": "<widens_spread | narrows_spread>",
  "delta": <float>,
  "implied_equity_probability": <float>,
  "polymarket_probability": <float>,
  "signal_type": "<LONG_SPREAD | SHORT_SPREAD | NO_TRADE | NO_MARKET_LINK>",
  "confidence": "<HIGH | MEDIUM | LOW>",
  "tldr": "<one plain-english sentence, max 20 words, for a non-quant reader. e.g. 'Fed pause likely — insurance stocks should converge as rate pressure fades.'>",
  "rationale": {
    "thesis": "<2-3 sentence Bloomberg-style thesis. Lead with the macro driver. Name the contract. State the directional bet explicitly.>",
    "risk": "<1-2 sentence tail risk. Be specific -- cite a scenario that invalidates the trade, not generic market risk.>",
    "edge_quantification": "<P_poly - P_implied value, stated as edge in basis points or percentage. e.g., 18pp edge favoring long spread entry>"
  }
}

LANGUAGE CONSTRAINTS for rationale fields:

- Write like a senior desk analyst, not a chatbot. No it appears, it seems, I believe.

- Thesis must name the macro catalyst explicitly.

- Risk must name a specific invalidating event."""


# ── Tool declarations ─────────────────────────────────────────────
def _build_tools() -> list[types.Tool]:
    return [
        types.Tool(function_declarations=[
            types.FunctionDeclaration(
                name="get_spread_metrics",
                description="Returns current z-score, spread mean, std dev, and pair metadata for a given equity pair.",
                parameters={
                    "type": "object",
                    "properties": {
                        "ticker_a": {"type": "string"},
                        "ticker_b": {"type": "string"},
                    },
                    "required": ["ticker_a", "ticker_b"],
                },
            ),
            types.FunctionDeclaration(
                name="get_market_odds",
                description="Semantically matches equity pair context to active Polymarket prediction contracts.",
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                    },
                    "required": ["query"],
                },
            ),
            types.FunctionDeclaration(
                name="get_news_context",
                description="Returns compressed news signal relevant to both the equity pair and matched Polymarket contract.",
                parameters={
                    "type": "object",
                    "properties": {
                        "equity_context": {"type": "string"},
                        "market_question": {"type": "string"},
                    },
                    "required": ["equity_context", "market_question"],
                },
            ),
            types.FunctionDeclaration(
                name="compute_implied_equity_probability",
                description="Computes P_implied from z-score and delta using the sigmoid bridge formula.",
                parameters={
                    "type": "object",
                    "properties": {
                        "z_score": {"type": "number"},
                        "delta":   {"type": "number"},
                    },
                    "required": ["z_score", "delta"],
                },
            ),
        ])
    ]


TOOLS = _build_tools()


# ── Retry wrapper ─────────────────────────────────────────────────

def _generate_with_retry(
    client: genai.Client,
    history: list,
    config: types.GenerateContentConfig,
    signal_id: str,
) -> Optional[object]:
    delay = RETRY_BASE_DELAY_S

    for attempt in range(1, RETRY_MAX_ATTEMPTS + 1):
        try:
            return client.models.generate_content(
                model=MODEL_ID,
                contents=history,
                config=config,
            )

        except ClientError as e:
            if e.code == 429:
                retry_after = None
                if hasattr(e, "response") and e.response is not None:
                    try:
                        retry_after = float(e.response.headers.get("Retry-After", 0))
                    except Exception:
                        pass
                wait = max(retry_after or 0, delay)
                wait = min(wait, RETRY_MAX_DELAY_S)
                logger.warning(
                    f"[{signal_id}] 429 rate-limited on attempt {attempt}/{RETRY_MAX_ATTEMPTS}. "
                    f"waiting {wait:.0f}s..."
                )
                time.sleep(wait)
                delay = min(delay * 2, RETRY_MAX_DELAY_S)
            else:
                logger.error(f"[{signal_id}] api client error {e.code}: {e.message}")
                return None

        except ServerError as e:
            wait = min(delay, RETRY_MAX_DELAY_S)
            logger.warning(
                f"[{signal_id}] server error {e.code} on attempt {attempt}/{RETRY_MAX_ATTEMPTS}. "
                f"waiting {wait:.0f}s..."
            )
            time.sleep(wait)
            delay = min(delay * 2, RETRY_MAX_DELAY_S)

        except Exception as e:
            logger.error(f"[{signal_id}] unexpected error calling generate_content: {e}")
            return None

    logger.error(f"[{signal_id}] all {RETRY_MAX_ATTEMPTS} retry attempts exhausted. dropping signal.")
    return None


# ── Sigmoid bridge ────────────────────────────────────────────────

# hand-set constants, not fitted to any data. 2.2 is the default entry z-score in
# the StatisticalArbitrageEngine repo.
BRIDGE_CENTER    = 2.2
BRIDGE_STEEPNESS = 1.5
DELTA_MIN, DELTA_MAX = 0.5, 1.5


def implied_equity_probability(z_score: float, delta: float) -> float:
    """maps |z| to (0, 1). delta comes from the model, so it is clamped to its range."""
    delta = min(max(delta, DELTA_MIN), DELTA_MAX)
    return 1.0 / (1.0 + math.exp(-BRIDGE_STEEPNESS * delta * (abs(z_score) - BRIDGE_CENTER)))


# ── Directional consistency guard ─────────────────────────────────

def validate_directional_consistency(brief: dict) -> dict:
    # the model may return null for any of these
    p_poly    = brief.get("polymarket_probability")
    p_imp     = brief.get("implied_equity_probability")
    p_poly    = 0.5 if p_poly is None else p_poly
    p_imp     = 0.5 if p_imp is None else p_imp
    rationale = brief.get("rationale") or {}

    # Flag when equity and polymarket are pointing in opposite directions
    if p_poly > 0.5 and p_imp < 0.5:
        brief["confidence"] = "LOW"
        rationale["risk"] = (rationale.get("risk") or "") + " [AUTO-FLAG: polymarket above 50%, equity below]"

    if p_poly < 0.5 and p_imp > 0.5:
        brief["confidence"] = "LOW"
        rationale["risk"] = (rationale.get("risk") or "") + " [AUTO-FLAG: equity above 50%, polymarket below]"

    # Suppress entirely if both markets show very low conviction
    if p_poly < 0.15 and p_imp < 0.15:  # only suppress truly zero-conviction signals
        brief["signal_type"] = "NO_TRADE"

    brief["rationale"] = rationale
    return brief


# ── Tool dispatcher ───────────────────────────────────────────────

def dispatch_tool(tool_name: str, tool_args: dict, signal: Optional[dict] = None) -> dict:
    if tool_name == "get_spread_metrics":
        from spread import get_spread_metrics
        seeds = {}
        # the csv hedge ratio only applies to the pair in the order it was fitted
        if signal and all(tool_args.get(k) == signal.get(k) for k in ("ticker_a", "ticker_b")):
            seeds = {k: signal[k] for k in ("hedge_ratio", "spread_std", "z_score") if k in signal}
        result = get_spread_metrics(**{**seeds, **tool_args})
        if signal:
            for field in ("hedge_ratio", "spread_std", "half_life", "sector", "score"):
                if field in signal and field not in result:
                    result[field] = signal[field]
        return result

    elif tool_name == "get_market_odds":
        from polymarket import get_market_odds
        result = get_market_odds(tool_args["query"])
        return result if result is not None else {"error": "no_match", "similarity": 0.0}

    elif tool_name == "get_news_context":
        from news import get_news_context
        return get_news_context(**tool_args)

    elif tool_name == "compute_implied_equity_probability":
        p = implied_equity_probability(tool_args["z_score"], tool_args["delta"])
        return {"implied_probability": round(p, 4)}

    else:
        logger.warning(f"unknown tool: {tool_name}")
        return {"error": f"unknown tool: {tool_name}"}


# ── Brief parser (shared between normal and forced synthesis paths) ─

def _parse_brief(raw_text: str, signal: dict, signal_id: str, forced: bool = False) -> Optional[dict]:
    if raw_text.startswith("```"):
        lines    = raw_text.split("\n")
        inner    = lines[1:] if lines[-1].strip() == "```" else lines[1:]
        raw_text = "\n".join(l for l in inner if l.strip() != "```").strip()
    try:
        brief = json.loads(raw_text)
        brief["signal_id"]      = signal_id
        brief["sector"]         = signal.get("sector", "")
        brief["half_life"]      = signal.get("half_life")
        brief["signal_quality"] = signal.get("signal_quality", "STANDARD")
        logger.info(
            f"[{signal_id}] pre-validation: signal_type={brief.get('signal_type')} "
            f"p_poly={brief.get('polymarket_probability')} "
            f"p_imp={brief.get('implied_equity_probability')} "
            f"confidence={brief.get('confidence')} "
            f"contract={((brief.get('polymarket_contract') or {}).get('question') or 'none')[:60]}"
        )
        brief = validate_directional_consistency(brief)
        tag = " (forced synthesis)" if forced else ""
        logger.info(f"[{signal_id}] brief generated{tag} -- type: {brief.get('signal_type')}")
        return brief
    except json.JSONDecodeError as e:
        label = "forced synthesis " if forced else ""
        logger.error(f"[{signal_id}] {label}json parse failed: {e}\nraw: {raw_text[:400]}")
        return None


# ── NO_MARKET_LINK brief builder ─────────────────────────────────

def _build_no_market_link_brief(signal: dict, signal_id: str) -> dict:
    """
    Emits a minimal valid brief when no Polymarket contract matches the signal.
    Skips the Gemini synthesis entirely — no point asking the model to reason
    about a cross-domain disagreement when only one domain has data.
    """
    from datetime import datetime, timezone
    return {
        "signal_id":   signal_id,
        "timestamp":   datetime.now(timezone.utc).isoformat(),
        "pair":        {"ticker_a": signal["ticker_a"], "ticker_b": signal["ticker_b"]},
        "z_score":     signal["z_score"],
        "spread_action": signal.get("spread_action", "unknown"),
        "polymarket_contract": {"id": "", "question": "NO_MATCH", "probability": 0.0},
        "directional_alignment": "unknown",
        "delta":       1.0,
        "implied_equity_probability": 0.0,
        "polymarket_probability":     0.0,
        "signal_type": "NO_MARKET_LINK",
        "confidence":  "LOW",
        "sector":      signal.get("sector", ""),
        "half_life":   signal.get("half_life"),
        "signal_quality": signal.get("signal_quality", "STANDARD"),
        "tldr": "no prediction market match found — equity signal stands alone.",
        "rationale": {
            "thesis": (
                f"{signal['ticker_a']}/{signal['ticker_b']} spread at z={signal['z_score']:.3f} "
                f"with no active Polymarket contract above similarity threshold. "
                f"Cross-domain disagreement cannot be quantified — equity signal stands alone."
            ),
            "risk": "No prediction market anchor. Spread reversion thesis unconfirmed by external probability.",
            "edge_quantification": "N/A — no market link established.",
        },
    }


# ── Agentic loop ──────────────────────────────────────────────────

def run_agentic_loop(
    signal: dict,
    client: genai.Client,
) -> Optional[dict]:
    signal_id = str(uuid.uuid4())
    user_message = (
        f"New stat arb signal received. Signal ID: {signal_id}. "
        f"Pair: {signal['ticker_a']}/{signal['ticker_b']}. "
        f"Z-score: {signal['z_score']:.3f}. "
        f"Spread action: {signal['spread_action']}. "
        f"Sector: {signal.get('sector', 'unknown')}. "
        f"Half-life: {signal.get('half_life', 'unknown')} days. "
        f"Signal quality: {signal.get('signal_quality', 'STANDARD')}. "
        f"Timestamp: {datetime.now(timezone.utc).isoformat()}. "
        f"Execute the full tool chain and return the trade brief JSON."
    )

    history: list[types.Content] = [
        types.Content(role="user", parts=[types.Part(text=user_message)])
    ]

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        tools=TOOLS,
        tool_config=types.ToolConfig(
            function_calling_config=types.FunctionCallingConfig(mode="AUTO")
        ),
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )

    tool_call_count = 0

    while tool_call_count < TOOL_CALL_CAP:
        response = _generate_with_retry(client, history, config, signal_id)
        if response is None:
            return None

        candidate = response.candidates[0] if response.candidates else None
        parts     = (candidate.content.parts if candidate and candidate.content else None) or []

        text_parts = [p for p in parts if p.text]
        fn_parts   = [p for p in parts if p.function_call]

        # Model returned text with no further tool calls — parse as final brief
        if text_parts and not fn_parts:
            return _parse_brief(text_parts[0].text.strip(), signal, signal_id)

        # No tool calls and no text — unexpected empty response
        if not fn_parts:
            logger.warning(f"[{signal_id}] unexpected empty response from model")
            break

        # Append model turn and dispatch all requested tool calls
        history.append(types.Content(role="model", parts=parts))

        response_parts = []
        no_market_link = False
        for part in fn_parts:
            fc = part.function_call
            if tool_call_count >= TOOL_CALL_CAP:
                # one turn can request several calls. every call needs a response,
                # so answer the ones over the cap without running them
                response_parts.append(types.Part(function_response=types.FunctionResponse(
                    name=fc.name, response={"error": "tool call cap reached"},
                )))
                continue
            tool_call_count += 1
            logger.info(
                f"[{signal_id}] tool {tool_call_count}/{TOOL_CALL_CAP}: "
                f"{fc.name}({dict(fc.args)})"
            )
            result = dispatch_tool(fc.name, dict(fc.args), signal=signal)
            logger.info(f"[{signal_id}] tool result: {str(result)[:200]}")

            # If get_market_odds missed, try sector-based fallback queries
            # before giving up. The model's queries are company-specific
            # (e.g. "WFC GS bank earnings") which have zero TF-IDF overlap
            # with geopolitical contract text. Sector macro queries do better.
            if fc.name == "get_market_odds" and result.get("error") == "no_match":
                sector = signal.get("sector", "default") or "default"
                from polymarket import SECTOR_MACRO_QUERIES, get_market_odds as _pm_odds
                fallback_queries = SECTOR_MACRO_QUERIES.get(sector, SECTOR_MACRO_QUERIES["default"])
                fallback_result = None
                for fq in fallback_queries:
                    fallback_result = _pm_odds(fq)
                    if fallback_result is not None:
                        logger.info(
                            f"[{signal_id}] sector fallback matched on query='{fq[:50]}': "
                            f"'{fallback_result.get('question','')[:50]}' "
                            f"sim={fallback_result.get('similarity',0):.3f}"
                        )
                        result = fallback_result
                        break

                if result.get("error") == "no_match" or fallback_result is None:
                    logger.info(
                        f"[{signal_id}] no polymarket match after sector fallback. "
                        f"emitting NO_MARKET_LINK brief."
                    )
                    no_market_link = True
                    break

            response_parts.append(
                types.Part(
                    function_response=types.FunctionResponse(
                        name=fc.name,
                        response=result,
                    )
                )
            )

        if no_market_link:
            return _build_no_market_link_brief(signal, signal_id)

        history.append(types.Content(role="user", parts=response_parts))

    # ── Cap reached or empty response: force a synthesis turn with tools disabled ──
    logger.warning(
        f"[{signal_id}] tool call cap reached ({tool_call_count}/{TOOL_CALL_CAP}). "
        f"forcing synthesis turn."
    )

    # NONE mode + AFC disabled: SDK cannot intercept for its own function-calling
    # loop. The model has all tool results in history and must produce raw text JSON.
    synthesis_config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        tools=[],
        tool_config=types.ToolConfig(
            function_calling_config=types.FunctionCallingConfig(mode="NONE")
        ),
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )

    # Explicit nudge so the model knows it is synthesis time
    history.append(types.Content(
        role="user",
        parts=[types.Part(text=(
            "You have all required data. Output ONLY the final trade brief JSON now. "
            "No tools are available. No preamble. Valid JSON only."
        ))]
    ))

    response = _generate_with_retry(client, history, synthesis_config, signal_id)
    if response is None:
        return None

    candidate = response.candidates[0] if response.candidates else None

    # Guard: candidate with no content occurs when finish_reason is not STOP
    if candidate is None or candidate.content is None or not candidate.content.parts:
        finish = getattr(candidate, "finish_reason", "unknown")
        logger.error(
            f"[{signal_id}] forced synthesis empty content "
            f"(finish_reason={finish}). dropping signal."
        )
        return None

    parts      = candidate.content.parts
    text_parts = [p for p in parts if p.text]

    if not text_parts:
        logger.error(f"[{signal_id}] forced synthesis has no text parts. dropping signal.")
        return None

    return _parse_brief(text_parts[0].text.strip(), signal, signal_id, forced=True)


# ── Consumer ──────────────────────────────────────────────────────

_signal_semaphore: Optional[asyncio.Semaphore] = None


def _get_semaphore() -> asyncio.Semaphore:
    global _signal_semaphore
    if _signal_semaphore is None:
        _signal_semaphore = asyncio.Semaphore(MAX_CONCURRENT_SIGNALS)
    return _signal_semaphore


async def ttl_join_consumer(
    queue: asyncio.Queue,
    client: genai.Client,
    on_brief_ready,
):
    logger.info("ttl join consumer started. awaiting signals...")

    while True:
        signal = await queue.get()
        received_at = datetime.now(timezone.utc)
        signal_time = signal.get("timestamp")

        if signal_time:
            age_seconds = (received_at - signal_time).total_seconds()
            if age_seconds > TTL_SECONDS:
                logger.warning(
                    f"signal {signal['ticker_a']}/{signal['ticker_b']} "
                    f"dropped -- age {age_seconds:.1f}s exceeds TTL"
                )
                queue.task_done()
                continue

        age = (received_at - signal_time).total_seconds() if signal_time else 0
        logger.info(
            f"signal accepted: {signal['ticker_a']}/{signal['ticker_b']} "
            f"z={signal['z_score']:.3f} age={age:.1f}s"
        )

        asyncio.create_task(_process_signal(signal, client, on_brief_ready))
        queue.task_done()


async def _process_signal(signal: dict, client: genai.Client, on_brief_ready):
    sem = _get_semaphore()
    async with sem:
        try:
            brief = await asyncio.to_thread(run_agentic_loop, signal, client)
            if brief and on_brief_ready:
                await on_brief_ready(brief)
        except Exception as e:
            logger.exception(
                f"signal processing failed for "
                f"{signal.get('ticker_a')}/{signal.get('ticker_b')}: {e}"
            )
