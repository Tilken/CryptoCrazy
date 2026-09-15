"""Tests do LVR — validados contra a DEFINIÇÃO, não contra números de memória.

A validação forte é o Monte Carlo: simula GBM, constrói a "rebalancing
strategy" do paper (mesma carteira, negociada no mercado) e mede o gap para
o LP. Esse gap É o LVR por definição, e tem que convergir para σ²E/8.
"""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.simulator.dlmm_math import DlmmPosition
from core.simulator.engine import concentration_factor, open_position
from core.simulator.lvr import (
    breakeven_concentration, fees_vs_lvr, lvr_annual_usd, lvr_rate_concentrated,
    lvr_rate_cpmm, lvr_rate_numeric, realized_vol_annual, width_for_concentration,
)
from core.uniswap_math import lp_amounts, lp_value


# ───────── ground truth: LVR pela definição, via Monte Carlo ─────────

def _mc_lvr(x_of_p, v_of_p, p0, sigma, years, n_steps, n_paths, seed=0):
    """LVR médio = (carteira rebalanceada no mercado) − (valor do LP).

    Passo a passo: a carteira rebalanceada negocia ao preço NOVO para manter
    x(P). Telescopando, o resultado é Σ x(P_t)·ΔP − [V(P_T) − V(P_0)], que no
    limite contínuo é −½∫V''σ²P²dt = ∫ℓ dt. Ver docstring de core/lvr.py.
    """
    rng = np.random.default_rng(seed)
    dt = years / n_steps
    vol = sigma * math.sqrt(dt)
    drift = -0.5 * sigma * sigma * dt
    out = []
    for _ in range(n_paths):
        p = p0
        x = x_of_p(p0)
        y = v_of_p(p0) - x * p0
        for _ in range(n_steps):
            p_new = p * math.exp(drift + vol * rng.standard_normal())
            x_new = x_of_p(p_new)
            y -= (x_new - x) * p_new
            x, p = x_new, p_new
        out.append((x * p + y) - v_of_p(p))
    return float(np.mean(out))


def test_cpmm_lvr_matches_sigma_squared_over_8_by_simulation():
    """CPMM: o gap medido converge para σ²V/8 — o resultado central do paper."""
    k, sigma, years = 1_000_000.0, 0.60, 0.25
    x_of_p = lambda p: math.sqrt(k / p)
    v_of_p = lambda p: 2.0 * math.sqrt(k * p)
    p0 = 100.0
    v0 = v_of_p(p0)

    measured = _mc_lvr(x_of_p, v_of_p, p0, sigma, years, 2184, 400, seed=1)
    predicted = lvr_rate_cpmm(sigma) * v0 * years
    assert measured == pytest.approx(predicted, rel=0.06)


def test_concentrated_lvr_matches_sigma2_E_over_8_by_simulation():
    """Concentrado: mesmo gap, agora escalado pelo fator de concentração E."""
    sigma, years = 0.50, 0.08
    p0, down, up = 100.0, 0.30, 0.30
    pa, pb = p0 * (1 - down), p0 * (1 + up)
    L = 1000.0
    x_of_p = lambda p: lp_amounts(p, pa, pb, L)[0]
    v_of_p = lambda p: lp_value(p, pa, pb, L)
    v0 = v_of_p(p0)

    measured = _mc_lvr(x_of_p, v_of_p, p0, sigma, years, 3000, 400, seed=2)
    predicted = lvr_rate_concentrated(sigma, down, up) * v0 * years
    assert measured == pytest.approx(predicted, rel=0.10)


def test_concentrated_is_cpmm_times_concentration_factor():
    """A identidade que a derivação promete: LVR_conc = LVR_cpmm × E."""
    sigma = 0.7
    for down, up in ((0.05, 0.05), (0.10, 0.20), (0.35, 0.35), (0.50, 0.50)):
        e = concentration_factor(down, up)
        assert lvr_rate_concentrated(sigma, down, up) == pytest.approx(
            lvr_rate_cpmm(sigma) * e, rel=1e-12)


# ───────── casos fechados e monotonicidade ─────────

def test_cpmm_formula_known_values():
    """σ = 100% → 12.5%/ano; σ = 50% → 3.125%/ano (σ²/8 direto)."""
    assert lvr_rate_cpmm(1.0) == pytest.approx(0.125)
    assert lvr_rate_cpmm(0.5) == pytest.approx(0.03125)
    assert lvr_rate_cpmm(0.0) == 0.0


def test_lvr_scales_with_variance_not_vol():
    """Dobrar σ quadruplica o LVR — é variância, é a perna de um variance swap."""
    assert lvr_rate_cpmm(0.8) == pytest.approx(4 * lvr_rate_cpmm(0.4))


def test_narrower_range_means_more_lvr():
    """Monotonicidade: quanto mais estreito, mais LVR por dólar."""
    sigma = 0.6
    widths = (0.025, 0.05, 0.10, 0.20, 0.35, 0.50)
    rates = [lvr_rate_concentrated(sigma, w, w) for w in widths]
    assert all(a > b for a, b in zip(rates, rates[1:]))
    # e o mais largo ainda sangra mais que o full-range
    assert rates[-1] > lvr_rate_cpmm(sigma)


def test_full_range_limit_tends_to_cpmm():
    sigma = 0.6
    assert lvr_rate_concentrated(sigma, 0.999, 1000.0) == pytest.approx(
        lvr_rate_cpmm(sigma), rel=0.05)


def test_lvr_annual_usd_scales_with_value_and_time_in_range():
    sigma = 0.6
    full = lvr_annual_usd(10_000, sigma, 0.10, 0.10, time_in_range=1.0)
    half = lvr_annual_usd(10_000, sigma, 0.10, 0.10, time_in_range=0.5)
    assert half == pytest.approx(full / 2)
    assert lvr_annual_usd(20_000, sigma, 0.10, 0.10) == pytest.approx(2 * full)
    assert lvr_annual_usd(10_000, sigma, 0.10, 0.10, time_in_range=0.0) == 0.0


# ───────── via numérica (funciona em qualquer protocolo) ─────────

def test_numeric_matches_analytic_for_univ3():
    """A curvatura numérica reproduz a fórmula fechada da v3."""
    sigma, price = 0.6, 2000.0
    pos = open_position("univ3", None, price, 0.20, 10_000.0, bounds=(0.20, 0.20))
    numeric = lvr_rate_numeric(sigma, pos, price, h_frac=0.005)
    analytic = lvr_rate_concentrated(sigma, 0.20, 0.20)
    assert numeric == pytest.approx(analytic, rel=0.02)


def test_numeric_lvr_positive_for_dlmm_bins():
    """DLMM: valor linear por bin, mas a curvatura EFETIVA sobre vários bins
    é positiva e da mesma ordem da v3 equivalente."""
    sigma, price = 0.6, 150.0
    dl = DlmmPosition.open(price, price * 0.8, price * 1.2, 20, 10_000.0)
    rate = lvr_rate_numeric(sigma, dl, price, h_frac=0.02)
    assert rate > 0
    v3_equiv = lvr_rate_concentrated(sigma, 0.20, 0.20)
    assert 0.3 * v3_equiv < rate < 3.0 * v3_equiv


def test_numeric_lvr_zero_out_of_range():
    """Fora do range a posição é 100% de um ativo: V'' = 0, sem LVR."""
    sigma = 0.6
    pos = open_position("univ3", None, 2000.0, 0.10, 10_000.0)
    assert lvr_rate_numeric(sigma, pos, 5000.0, h_frac=0.01) == pytest.approx(0.0, abs=1e-9)


# ───────── vol realizada ─────────

def test_realized_vol_recovers_known_sigma():
    rng = np.random.default_rng(5)
    sigma_true = 0.65
    daily = sigma_true / math.sqrt(365)
    closes = 100 * np.exp(np.cumsum(rng.normal(0, daily, 4000)))
    assert realized_vol_annual(closes) == pytest.approx(sigma_true, rel=0.06)


def test_realized_vol_edge_cases():
    assert realized_vol_annual([100.0]) == 0.0
    assert realized_vol_annual([100.0] * 50) == 0.0
    assert realized_vol_annual([100.0, -5.0, 3.0]) == 0.0


# ───────── breakeven ─────────

def test_breakeven_concentration_is_fee_over_cpmm_lvr():
    sigma = 0.6                        # σ²/8 = 4.5%
    assert breakeven_concentration(45.0, sigma) == pytest.approx(10.0, rel=1e-9)
    assert breakeven_concentration(10.0, 0.0) is None


def test_width_for_concentration_inverts_the_factor():
    for target in (2.0, 5.0, 12.0, 30.0):
        w = width_for_concentration(target)
        assert concentration_factor(w, w) == pytest.approx(target, rel=1e-4)
    assert width_for_concentration(0.5) is None


# ───────── métrica fees vs LVR ─────────

def _series(closes, fee_apr):
    return [{"date": f"d{i:04d}", "close": float(c), "fee_apr": fee_apr,
             "funding": 0.0} for i, c in enumerate(closes)]


def test_fees_vs_lvr_shape_and_sign():
    rng = np.random.default_rng(7)
    closes = 100 * np.exp(np.cumsum(rng.normal(0, 0.65 / math.sqrt(365), 400)))
    rich = fees_vs_lvr(_series(closes, 200.0))     # fee absurda → lucrativo
    poor = fees_vs_lvr(_series(closes, 1.0))       # fee mínima → sangra
    assert rich["profitable_by_construction"] is True
    assert rich["net_at_ref_pct"] > 0
    assert poor["profitable_by_construction"] is False
    assert poor["net_at_ref_pct"] < 0
    assert rich["sigma_ann_pct"] == pytest.approx(65, abs=10)
    assert len(rich["curve"]) == 8


def test_net_sign_is_independent_of_range_width():
    """Concentração multiplica fee e LVR igual: largura muda magnitude, não
    sinal. É o achado que impede 'resolver' um pool ruim apertando o range."""
    rng = np.random.default_rng(8)
    closes = 100 * np.exp(np.cumsum(rng.normal(0, 0.7 / math.sqrt(365), 400)))
    for fee in (5.0, 40.0, 150.0):
        out = fees_vs_lvr(_series(closes, fee))
        signs = {row["net_pct"] > 0 for row in out["curve"]}
        assert len(signs) == 1, "o sinal do net mudou com a largura do range"
        assert (out["net_at_ref_pct"] > 0) == signs.pop()


def test_time_in_range_scales_both_legs():
    rng = np.random.default_rng(9)
    closes = 100 * np.exp(np.cumsum(rng.normal(0, 0.6 / math.sqrt(365), 400)))
    s = _series(closes, 60.0)
    full = fees_vs_lvr(s)
    half = fees_vs_lvr(s, time_in_range={w: 0.5 for w in
                                         (2.5, 5.0, 7.5, 10.0, 15.0, 20.0, 30.0, 50.0)})
    for a, b in zip(full["curve"], half["curve"]):
        # os valores da saída vêm arredondados em 2 casas
        assert b["fee_apr_pct"] == pytest.approx(a["fee_apr_pct"] / 2, abs=0.01)
        assert b["lvr_ann_pct"] == pytest.approx(a["lvr_ann_pct"] / 2, abs=0.01)


def test_breakeven_width_matches_reported_verdict():
    """Se a largura de breakeven é MAIS ESTREITA que a referência do pool,
    o LP médio está concentrado demais e o net fica negativo."""
    rng = np.random.default_rng(10)
    closes = 100 * np.exp(np.cumsum(rng.normal(0, 0.6 / math.sqrt(365), 400)))
    out = fees_vs_lvr(_series(closes, 30.0), concentration_ref=0.175)
    if out["breakeven_half_width_pct"] is not None:
        wider_needed = out["breakeven_half_width_pct"] > 17.5
        assert wider_needed == (out["net_at_ref_pct"] < 0)
