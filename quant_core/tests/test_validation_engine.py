"""Unit and adversarial calibration tests for the Anti-Overfitting Validation Engine."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from quant_core.domain import CryptoCostModel, ExecutionLiquidity, StrategyKind, StrategyMeta
from quant_core.strategies import (
    CROSS_SECTIONAL_STRATEGIES,
    DIRECTIONAL_STRATEGIES,
    FundingCarryStrategy,
)
from quant_core.validation import (
    ValidationPolicy,
    align_funding_to_bars,
    check_signal_causality,
    classify_regimes,
    simulate_carry,
    simulate_directional,
    stationary_block_bootstrap,
    validate_strategy,
)


def _random_walk_ohlcv(n: int = 1200, freq: str = "4h", seed: int = 42, drift: float = 0.0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2024-01-01", periods=n, freq=freq, tz="UTC", name="timestamp")
    rets = rng.normal(drift, 0.012, size=n)
    close = 100.0 * np.exp(np.cumsum(rets))
    open_ = np.concatenate(([close[0]], close[:-1]))
    spread = np.abs(rng.normal(0.0, 0.005, size=n)) * close
    high = np.maximum(open_, close) + spread
    low = np.maximum(np.minimum(open_, close) - spread, 1e-6)
    vol = rng.lognormal(mean=8.0, sigma=0.6, size=n)
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": vol},
        index=idx,
        dtype=np.float64,
    )


def test_causality_catches_lookahead_and_passes_all_strategies():
    df = _random_walk_ohlcv(n=400, freq="4h", seed=7)

    # Intentional look-ahead via shift(-1)
    def leaky_shift(d: pd.DataFrame, _p: dict) -> pd.Series:
        return pd.Series(np.where(d["close"].shift(-1) > d["close"], 1.0, -1.0), index=d.index)

    rep_leaky = check_signal_causality(leaky_shift, df, {})
    assert rep_leaky.is_causal is False

    # Intentional look-ahead via global mean normalization
    def leaky_global_mean(d: pd.DataFrame, _p: dict) -> pd.Series:
        z = (d["close"] - d["close"].mean()) / d["close"].std()
        return z.shift(1).fillna(0.0).clip(-1, 1)

    rep_gm = check_signal_causality(leaky_global_mean, df, {})
    assert rep_gm.is_causal is False

    # Every directional strategy in quant_core MUST pass strict causality
    rng = np.random.default_rng(11)
    df["funding_rate"] = rng.normal(0.0001, 0.0004, size=len(df))
    df["open_interest"] = 10_000.0 * np.exp(np.cumsum(rng.normal(0.0, 0.015, size=len(df))))
    for strat in DIRECTIONAL_STRATEGIES:
        cfg = {k: v[0] for k, v in strat.param_space().items()}
        rep = check_signal_causality(strat.generate_signals, df, cfg)
        assert rep.is_causal is True, f"{strat.meta.name} failed causality: {rep.detail}"

    # Every cross-sectional strategy MUST pass strict causality and be dollar-neutral
    panels = {}
    for i in range(6):
        p = _random_walk_ohlcv(n=350, freq="4h", seed=10 + i)
        p["funding_rate"] = np.random.default_rng(100 + i).normal(0.0001, 0.0003, size=len(p))
        panels[f"SYM{i}"] = p
    for strat in CROSS_SECTIONAL_STRATEGIES:
        cfg = {k: v[0] for k, v in strat.param_space().items()}
        rep = check_signal_causality(strat.generate_signals, panels, cfg)
        assert rep.is_causal is True, f"{strat.meta.name} failed causality: {rep.detail}"
        sigs = strat.generate_signals(panels, cfg)
        net_exp = sum(sigs.values())
        assert np.max(np.abs(net_exp.to_numpy())) < 1e-9, f"{strat.meta.name} is not dollar-neutral!"

    # Carry strategy MUST pass strict causality
    f_idx = pd.date_range("2024-01-01", periods=300, freq="8h", tz="UTC", name="timestamp")
    f_df = pd.DataFrame({"funding_rate": np.random.default_rng(1).normal(0.0001, 0.0002, 300)}, index=f_idx)
    carry = FundingCarryStrategy()
    c_cfg = {k: v[0] for k, v in carry.param_space().items()}
    assert check_signal_causality(carry.generate_signals, f_df, c_cfg).is_causal is True


def test_align_funding_to_daily_bars_sums_three_8h_settlements():
    bar_idx = pd.date_range("2026-01-01", periods=5, freq="1D", tz="UTC", name="timestamp")
    f_idx = pd.date_range("2026-01-01", periods=15, freq="8h", tz="UTC", name="timestamp")
    f_df = pd.DataFrame({"funding_rate": np.full(15, 0.0001)}, index=f_idx)
    aligned = align_funding_to_bars(bar_idx, f_df, bar_seconds=86_400)
    assert np.allclose(aligned, 0.0003)


def test_carry_simulator_models_real_basis_capital_efficiency_and_margin_breach():
    idx = pd.date_range("2026-01-01", periods=90, freq="8h", tz="UTC", name="timestamp")
    f_df = pd.DataFrame({"funding_rate": np.full(90, 0.0002)}, index=idx)
    pos = pd.Series(1.0, index=idx)

    # Sharp 60% perp rally triggers short-leg margin breach at 2x leverage (liq threshold = 45%)
    spot_close = np.linspace(100.0, 160.0, 90)
    perp_close = spot_close * np.linspace(1.000, 1.005, 90)  # basis widens by 50 bps
    spot_df = pd.DataFrame({"close": spot_close}, index=idx)
    perp_df = pd.DataFrame({"close": perp_close}, index=idx)

    res = simulate_carry(
        f_df, pos, perp_df=perp_df, spot_df=spot_df, symbol="BTC", perp_leverage=2.0
    )
    assert res.used_real_basis is True
    assert res.capital_efficiency == pytest.approx(1.0 / 1.5)
    assert res.basis_pnl_pct < 0.0  # widening basis hurts short-perp / long-spot MtM
    assert res.short_leg_margin_breach is True

    # Under portfolio_margin (Coin-M / UTA), spot rally offsets short perp 1:1 -> no rally liquidation
    res_pm = simulate_carry(
        f_df, pos, perp_df=perp_df, spot_df=spot_df, symbol="BTC", margin_mode="portfolio_margin"
    )
    assert res_pm.capital_efficiency == pytest.approx(0.85)
    assert res_pm.short_leg_margin_breach is False


def test_monte_carlo_basket_causality_and_dashboard_render():
    from quant_core.reporting import render_dashboard_html
    from quant_core.strategies.basket import ROUND2_BASKET_STRATEGIES
    from quant_core.validation import run_monte_carlo

    rng = np.random.default_rng(77)
    good_rets = rng.normal(0.0025, 0.006, size=200)
    mc_good = run_monte_carlo(good_rets, n_simulations=200, seed=7)
    assert mc_good.passes is True
    assert mc_good.prob_positive > 0.90
    assert len(mc_good.fan_p50) > 10

    bad_rets = rng.normal(-0.001, 0.012, size=200)
    mc_bad = run_monte_carlo(bad_rets, n_simulations=200, seed=7)
    assert mc_bad.passes is False

    # Every Round 2 & Round 3 basket strategy must be 100% causal
    from quant_core.strategies.round3 import ROUND3_STRATEGIES

    panels = {}
    for i in range(6):
        p = _random_walk_ohlcv(n=300, freq="1D", seed=50 + i)
        p["funding_rate"] = np.random.default_rng(200 + i).normal(0.0001, 0.0003, size=len(p))
        p["open_interest"] = 5000.0 * np.exp(np.cumsum(np.random.default_rng(300 + i).normal(0.0, 0.01, len(p))))
        panels[f"C{i}"] = p
    for strat in ROUND2_BASKET_STRATEGIES:
        cfg = {k: v[0] for k, v in strat.param_space().items()}
        assert check_signal_causality(strat.generate_signals, panels, cfg).is_causal is True
    for strat, _liq in ROUND3_STRATEGIES:
        cfg = {k: v[0] for k, v in strat.param_space().items()}
        assert check_signal_causality(strat.generate_signals, panels, cfg).is_causal is True
        if strat.meta.family == "cross_sectional":
            sigs = strat.generate_signals(panels, cfg)
            net_exp = sum(sigs.values())
            assert np.max(np.abs(net_exp.to_numpy())) < 1e-9

    html = render_dashboard_html({"run_id": "test", "reports": [], "symbols": ["BTC"], "timeframes": ["1d"]})
    assert "Plotly.newPlot" in html
    assert "Gerar Novas Estratégias" in html
    assert "/api/run-research" in html


def test_bootstrap_rejects_negative_sharpe():
    rng = np.random.default_rng(123)
    losing = rng.normal(-0.002, 0.01, size=400)
    res = stationary_block_bootstrap(losing, bars_per_year=2190.0, n_bootstrap=200)
    assert res.observed_sharpe < 0.0
    assert res.profitable is False
    assert res.passes is False


def test_causal_regime_classifier_is_strictly_causal():
    df = _random_walk_ohlcv(n=400, freq="4h", seed=99)
    full_reg = classify_regimes(df["close"], "4h")
    trunc_reg = classify_regimes(df["close"].iloc[:250], "4h")
    assert (full_reg.iloc[:250] == trunc_reg).all()


def test_adversarial_h0_noise_is_rejected_by_validation_pipeline():
    """On pure zero-edge Gaussian random walks, the anti-overfitting pipeline must reject."""
    from quant_core.strategies import TSMomentumStrategy

    strat = TSMomentumStrategy()
    pol = ValidationPolicy(min_trades_total=15, min_trades_per_free_param=5)
    passed_count = 0
    for seed in (101, 202, 303, 404, 505):
        df = _random_walk_ohlcv(n=1500, freq="4h", seed=seed, drift=0.0)
        rep = validate_strategy(strat, df, "4h", symbol=f"NOISE_{seed}", policy=pol, n_bootstrap=100)
        if rep.passed:
            passed_count += 1
    assert passed_count == 0, f"Anti-overfitting pipeline falsely approved {passed_count}/5 noise series!"
