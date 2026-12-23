import json

import pytest
from google.genai import types

import orchestrator
import semantic

SIGNAL = {
    "ticker_a": "DUK", "ticker_b": "PPL", "z_score": 2.6, "spread_action": "widens_spread",
    "sector": "utilities", "half_life": 6.0, "hedge_ratio": 1.01, "spread_std": 0.0176,
}
BRIEF = {
    "polymarket_probability": 0.6, "implied_equity_probability": 0.7, "signal_type": "LONG_SPREAD",
    "confidence": "HIGH", "rationale": {"risk": ""}, "polymarket_contract": {"question": "q"},
}


def calls(*names):
    args = {
        "get_market_odds": {"query": "nothing matches this"},
        "compute_implied_equity_probability": {"z_score": 2.6, "delta": 1.0},
    }
    return [types.Part(function_call=types.FunctionCall(name=n, args=args.get(n, {}))) for n in names]


def text(value):
    return [types.Part(text=value if isinstance(value, str) else json.dumps(value))]


class FakeClient:
    """returns scripted turns in order, repeating the last, and records each request."""

    def __init__(self, *turns):
        self.turns, self.requests, self.models = list(turns), [], self

    def generate_content(self, model, contents, config):
        self.requests.append((list(contents), config))
        parts = self.turns.pop(0) if len(self.turns) > 1 else self.turns[0]
        content = types.Content(role="model", parts=parts)
        return types.GenerateContentResponse(candidates=[types.Candidate(content=content)])


@pytest.fixture
def executed(monkeypatch):
    ran = []
    original = orchestrator.dispatch_tool

    def record(name, args, signal=None):
        ran.append(name)
        return original(name, args, signal=signal)
    monkeypatch.setattr(orchestrator, "dispatch_tool", record)
    return ran


BRIDGE = "compute_implied_equity_probability"


def test_brief_is_returned_and_tagged_with_signal_metadata(executed):
    client = FakeClient(calls(BRIDGE), text("```json\n" + json.dumps(BRIEF) + "\n```"))
    brief = orchestrator.run_agentic_loop(SIGNAL, client)
    assert executed == [BRIDGE]
    assert (brief["signal_type"], brief["sector"], brief["half_life"]) == ("LONG_SPREAD", "utilities", 6.0)


@pytest.mark.parametrize("per_turn", [1, 3, 8, 11])
def test_never_runs_more_than_eight_tools(executed, per_turn):
    tool_turn = calls(*[BRIDGE] * per_turn)
    turns_needed = -(-8 // per_turn)
    client = FakeClient(*[tool_turn] * turns_needed, text(BRIEF))
    brief = orchestrator.run_agentic_loop(SIGNAL, client)
    assert len(executed) == orchestrator.TOOL_CALL_CAP == 8
    assert brief["signal_type"] == "LONG_SPREAD"

    history, config = client.requests[-1]
    assert config.tools == [] and config.tool_config.function_calling_config.mode == "NONE"
    # gemini rejects a history in which a function call has no matching response
    parts = [p for c in history for p in c.parts]
    asked = sum(p.function_call is not None for p in parts)
    assert asked == sum(p.function_response is not None for p in parts) == per_turn * turns_needed


def test_model_that_never_answers_yields_no_brief(executed):
    client = FakeClient(calls(BRIDGE))
    assert orchestrator.run_agentic_loop(SIGNAL, client) is None
    assert len(executed) == 8 and len(client.requests) == 9


def test_no_contract_match_skips_the_model(executed):
    semantic.build_index([])
    client = FakeClient(calls("get_market_odds"))
    brief = orchestrator.run_agentic_loop(SIGNAL, client)
    assert brief["signal_type"] == "NO_MARKET_LINK"
    assert len(client.requests) == 1


def test_empty_and_malformed_answers_do_not_crash():
    assert orchestrator.run_agentic_loop(SIGNAL, FakeClient([])) is None
    assert orchestrator.run_agentic_loop(SIGNAL, FakeClient(text("not json"))) is None


def test_spread_tool_uses_the_screened_hedge_ratio(monkeypatch):
    import spread
    seen = {}
    monkeypatch.setattr(spread, "get_spread_metrics", lambda **kw: seen.update(kw) or {})
    orchestrator.dispatch_tool("get_spread_metrics", {"ticker_a": "DUK", "ticker_b": "PPL"}, SIGNAL)
    assert seen["hedge_ratio"] == 1.01
    seen.clear()
    orchestrator.dispatch_tool("get_spread_metrics", {"ticker_a": "PPL", "ticker_b": "DUK"}, SIGNAL)
    assert "hedge_ratio" not in seen
