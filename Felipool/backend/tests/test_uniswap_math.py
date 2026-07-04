"""Tests para core/uniswap_math (IL concentrado + hedge)."""
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.uniswap_math import (
    lp_amounts, liquidity_from_amounts, lp_value, il_vs_hold, hedge_projection,
)


def test_lp_amounts_below_range_all_token0():
    amt0, amt1 = lp_amounts(price=50.0, lower=100.0, upper=200.0, liquidity=1000.0)
    assert amt0 > 0
    assert amt1 == 0.0


def test_lp_amounts_above_range_all_token1():
    amt0, amt1 = lp_amounts(price=300.0, lower=100.0, upper=200.0, liquidity=1000.0)
    assert amt0 == 0.0
    assert amt1 > 0


def test_lp_amounts_in_range_both_tokens():
    amt0, amt1 = lp_amounts(price=150.0, lower=100.0, upper=200.0, liquidity=1000.0)
    assert amt0 > 0 and amt1 > 0


def test_liquidity_roundtrip():
    """amounts → L → amounts reproduz os valores originais."""
    L = 5000.0
    P, Pa, Pb = 65000.0, 60000.0, 70000.0
    amt0, amt1 = lp_amounts(P, Pa, Pb, L)
    L2 = liquidity_from_amounts(P, Pa, Pb, amt0, amt1)
    assert L2 == pytest.approx(L, rel=1e-9)
    amt0b, amt1b = lp_amounts(P, Pa, Pb, L2)
    assert amt0b == pytest.approx(amt0, rel=1e-9)
    assert amt1b == pytest.approx(amt1, rel=1e-9)


def test_lp_value_continuous_at_range_edges():
    """Valor da LP é contínuo ao cruzar as bordas do range."""
    L, Pa, Pb = 1000.0, 100.0, 200.0
    eps = 1e-6
    v_below = lp_value(Pa - eps, Pa, Pb, L)
    v_at_lower = lp_value(Pa + eps, Pa, Pb, L)
    assert v_below == pytest.approx(v_at_lower, rel=1e-3)
    v_above = lp_value(Pb + eps, Pa, Pb, L)
    v_at_upper = lp_value(Pb - eps, Pa, Pb, L)
    assert v_above == pytest.approx(v_at_upper, rel=1e-3)


def test_il_zero_at_entry_price():
    assert il_vs_hold(150.0, 150.0, 100.0, 200.0) == pytest.approx(0.0, abs=1e-12)


def test_il_negative_for_any_move():
    """IL de LP (sem fees) é sempre <= 0 vs hold."""
    for p1 in (110.0, 130.0, 170.0, 190.0, 90.0, 250.0):
        il = il_vs_hold(150.0, p1, 100.0, 200.0)
        assert il <= 1e-12, f"IL positivo em P={p1}: {il}"


def test_il_concentrated_worse_than_full_range():
    """Range apertado amplifica IL vs range largo (mesmo movimento)."""
    il_tight = il_vs_hold(150.0, 190.0, 140.0, 160.0)
    il_wide = il_vs_hold(150.0, 190.0, 15.0, 1500.0)
    assert il_tight < il_wide  # mais negativo


def test_il_full_range_matches_classic_formula():
    """Range ~infinito converge pra fórmula clássica 2√r/(1+r) − 1."""
    P0, P1 = 100.0, 150.0
    r = P1 / P0
    classic = 2 * math.sqrt(r) / (1 + r) - 1
    il = il_vs_hold(P0, P1, P0 * 1e-8, P0 * 1e8)
    assert il == pytest.approx(classic, rel=1e-3)


def test_hedge_projection_shape_and_zero_point():
    proj = hedge_projection(amt0=0.001, amt1=95.0,
                            current_price=100_000.0,
                            lower=80_000.0, upper=120_000.0)
    assert len(proj) == 7
    zero = next(p for p in proj if p.price_move_pct == 0)
    assert zero.il_pct == pytest.approx(0.0, abs=1e-9)
    assert zero.lp_value_usd == pytest.approx(0.001 * 100_000 + 95.0)
    # movimentos maiores → IL mais negativo (monotônico pra cima)
    ups = [p for p in proj if p.price_move_pct >= 0]
    ils = [p.il_pct for p in ups]
    assert ils == sorted(ils, reverse=True)


def test_hedge_projection_without_valid_range_degenerates_to_hold():
    proj = hedge_projection(amt0=0.001, amt1=95.0,
                            current_price=100_000.0, lower=0.0, upper=0.0)
    for p in proj:
        assert p.il_pct == pytest.approx(0.0, abs=1e-9)
        assert p.lp_value_usd == pytest.approx(p.hold_value_usd)
