import math

import pytest

from orchestrator import dispatch_tool, implied_equity_probability, validate_directional_consistency


def test_bridge_is_one_half_at_the_center():
    for delta in (0.5, 1.0, 1.5):
        assert implied_equity_probability(2.2, delta) == 0.5


def test_bridge_matches_the_formula_and_ignores_sign():
    expected = 1 / (1 + math.exp(-1.5 * 1.5 * (3.0 - 2.2)))
    assert implied_equity_probability(3.0, 1.5) == pytest.approx(expected)
    assert implied_equity_probability(-3.0, 1.5) == pytest.approx(expected)


def test_bridge_rises_with_z_and_delta_sharpens_it():
    values = [implied_equity_probability(z, 1.0) for z in (0, 1, 2, 3, 4)]
    assert values == sorted(values) and 0 < values[0] and values[-1] < 1
    assert implied_equity_probability(3.0, 1.5) > implied_equity_probability(3.0, 0.5)
    assert implied_equity_probability(1.0, 1.5) < implied_equity_probability(1.0, 0.5)


def test_bridge_clamps_the_delta_the_model_supplies():
    assert implied_equity_probability(3.0, 50) == implied_equity_probability(3.0, 1.5)
    assert implied_equity_probability(3.0, -4) == implied_equity_probability(3.0, 0.5)


def test_bridge_tool_rounds_to_four_places():
    out = dispatch_tool("compute_implied_equity_probability", {"z_score": -2.9, "delta": 1.0})
    assert out == {"implied_probability": round(implied_equity_probability(2.9, 1.0), 4)}


def guard(p_poly, p_imp, **extra):
    return validate_directional_consistency({
        "polymarket_probability": p_poly, "implied_equity_probability": p_imp,
        "signal_type": "LONG_SPREAD", "confidence": "HIGH", "rationale": {"risk": "r"}, **extra,
    })


@pytest.mark.parametrize("p_poly, p_imp, flag", [
    (0.7, 0.3, "polymarket above 50%, equity below"),
    (0.3, 0.7, "equity above 50%, polymarket below"),
])
def test_guard_downgrades_and_labels_disagreement(p_poly, p_imp, flag):
    brief = guard(p_poly, p_imp)
    assert brief["confidence"] == "LOW"
    assert brief["signal_type"] == "LONG_SPREAD"
    assert brief["rationale"]["risk"].startswith("r ") and flag in brief["rationale"]["risk"]


def test_guard_leaves_agreement_alone():
    for pair in ((0.7, 0.6), (0.3, 0.4)):
        brief = guard(*pair)
        assert brief["confidence"] == "HIGH" and brief["rationale"]["risk"] == "r"


def test_guard_suppresses_only_when_both_are_below_the_floor():
    assert guard(0.14, 0.14)["signal_type"] == "NO_TRADE"
    assert guard(0.14, 0.15)["signal_type"] == "LONG_SPREAD"
    assert guard(0.15, 0.14)["signal_type"] == "LONG_SPREAD"


def test_guard_accepts_nulls_from_the_model():
    brief = guard(None, None, rationale=None)
    assert brief["signal_type"] == "LONG_SPREAD" and brief["rationale"] == {}
