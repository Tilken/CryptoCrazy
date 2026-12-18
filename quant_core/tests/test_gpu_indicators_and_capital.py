"""Unit tests for GPU acceleration, Indicators/Econophysics/SL-TP causality, and $100-$100k Capital Tiers."""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.acceleration import (
    detect_hardware_backend,
    gpu_monte_carlo_paths,
    gpu_stationary_bootstrap_sharpe,
)
from quant_core.strategies.discovery_catalog import (
    MULTI_ASSET_DISCOVERY_STRATEGIES,
    SINGLE_ASSET_DISCOVERY_STRATEGIES,
)
from quant_core.validation.capital_tiers import evaluate_capital_tiers_from_oos
from quant_core.validation.causality import check_signal_causality


def _make_panels(n_bars: int = 240) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(123)
    idx = pd.date_range("2024-01-01", periods=n_bars, freq="1D", tz="UTC")
    syms = ["BTC", "ETH", "SOL", "XRP", "DOGE", "BNB", "LINK", "ADA"]
    panels: dict[str, pd.DataFrame] = {}
    for j, s in enumerate(syms):
        r = rng.normal(0.0007, 0.028, size=n_bars)
        close = 100.0 * np.cumprod(1.0 + r)
        open_ = close * (1.0 + rng.normal(0.0, 0.006, size=n_bars))
        high = np.maximum(open_, close) * (1.0 + rng.uniform(0.003, 0.025, size=n_bars))
        low = np.minimum(open_, close) * (1.0 - rng.uniform(0.003, 0.025, size=n_bars))
        vol = rng.uniform(5e5, 5e6, size=n_bars)
        funding = rng.normal(0.0001 * (j - 3) / 3.0, 0.0002, size=n_bars)
        spot_close = close * (1.0 - rng.normal(0.0005, 0.0015, size=n_bars))
        panels[s] = pd.DataFrame(
            {
                "open": open_,
                "high": high,
                "low": low,
                "close": close,
                "volume": vol,
                "funding_rate": funding,
                "spot_close": spot_close,
            },
            index=idx,
        )
    return panels


def test_gpu_backend_and_kernels() -> None:
    hw = detect_hardware_backend()
    assert hw.cpu_threads >= 1
    r = np.random.default_rng(9).normal(0.001, 0.01, size=300)
    eq, dd = gpu_monte_carlo_paths(r, n_simulations=200, skip_prob=0.05)
    assert eq.shape == (200, 300)
    assert dd.shape == (200,)
    obs, p_val, bsr = gpu_stationary_bootstrap_sharpe(r, 365.0, n_bootstrap=200)
    assert bsr.shape == (200,)
    assert 0.0 <= p_val <= 1.0
    assert np.isfinite(obs)


def test_all_discovery_catalog_strategies_are_strictly_causal() -> None:
    panels = _make_panels(n_bars=230)
    sol_df = panels["SOL"]

    for strat, _ in SINGLE_ASSET_DISCOVERY_STRATEGIES:
        cfg = {k: v[0] for k, v in strat.param_space().items()}
        rep = check_signal_causality(strat.generate_signals, sol_df, cfg, n_checkpoints=3)
        assert rep.is_causal, f"Single strategy {strat.meta.name} violated causality: {rep.detail}"

    for strat, _ in MULTI_ASSET_DISCOVERY_STRATEGIES:
        cfg = {k: v[0] for k, v in strat.param_space().items()}
        rep = check_signal_causality(strat.generate_signals, panels, cfg, n_checkpoints=3)
        assert rep.is_causal, f"Multi strategy {strat.meta.name} violated causality: {rep.detail}"


def test_capital_tier_microstructure_constraints() -> None:
    idx = pd.date_range("2025-01-01", periods=200, freq="1D", tz="UTC")
    strong_oos = pd.Series(np.full(200, 0.0015), index=idx)  # steady positive returns

    # 1. BTC single perp: blocked at $100 (requires >= $100 lot/min_notional), viable at $1000+
    btc_tiers = evaluate_capital_tiers_from_oos(
        strong_oos * 0.5,  # small volatility check
        symbol_or_basket="BTC",
        n_simultaneous_legs=2,  # $50/leg < $100 BTC min_notional
        includes_btc_or_eth_perp=True,
    )
    assert btc_tiers["$100"]["viable"] is False

    # 2. 12-coin Spot+Perp Carry (24 legs = $4.16/leg at $100 -> < $5 Binance min_notional!)
    rng = np.random.default_rng(5)
    carry_oos = pd.Series(0.0005 + rng.normal(0.0, 0.001, size=200), index=idx)
    basket12_tiers = evaluate_capital_tiers_from_oos(
        carry_oos,
        symbol_or_basket="BASKET_12",
        n_simultaneous_legs=12,
        includes_btc_or_eth_perp=True,
        is_spot_perp_carry=True,
    )
    assert basket12_tiers["$100"]["viable"] is False
    assert basket12_tiers["$100"]["blocked_legs_pct"] == 100.0
    assert basket12_tiers["$10000"]["viable"] is True
    assert basket12_tiers["$100000"]["viable"] is True

    # 3. Top-1 Altcoin Spot+Perp Carry (1 coin = 2 legs = $50/leg at $100 -> clears $5 min_notional!)
    top1_tiers = evaluate_capital_tiers_from_oos(
        carry_oos,
        symbol_or_basket="TOP1_ALTS",
        n_simultaneous_legs=1,
        includes_btc_or_eth_perp=False,
        is_spot_perp_carry=True,
    )
    assert top1_tiers["$100"]["viable"] is True
    assert top1_tiers["$100"]["blocked_legs_pct"] == 0.0


def test_compositional_strategy_stream_and_causality() -> None:
    from quant_core.strategies.compositional import (
        CompositionalCrossSectionalStrategy,
        CompositionalDirectionalStrategy,
        build_compositional_strategy_stream,
    )

    panels = _make_panels(n_bars=220)
    stream = build_compositional_strategy_stream(
        single_coins_1d=["SOL", "XRP", "DOGE"],
        single_coins_4h=["SOL", "XRP", "DOGE"],
        include_timeframes=("1d", "4h"),
    )
    # 28*2 XS + 195*3*2 single = 1,226 unique hypotheses on just 3 coins!
    assert len(stream) > 1000

    # Verify strict causality across representative trend, reversion, and 2-factor XS combinations
    s_trend = CompositionalDirectionalStrategy("ttm_squeeze", "tsallis_ordered", "chandelier_trail", is_reversion=False)
    s_rev = CompositionalDirectionalStrategy("vwap_z_rev", "hurst_antipersistent", "fast_timestop", is_reversion=True)
    s_xs = CompositionalCrossSectionalStrategy("carry_neg_funding", "spot_perp_basis_rev")

    r1 = check_signal_causality(s_trend.generate_signals, panels["SOL"], {"lookback": 20, "sl_atr": 2.0}, n_checkpoints=3)
    r2 = check_signal_causality(s_rev.generate_signals, panels["XRP"], {"lookback": 16, "sl_atr": 1.6}, n_checkpoints=3)
    r3 = check_signal_causality(s_xs.generate_signals, panels, {"lookback": 18, "weight_a": 0.5, "rebalance_every": 5}, n_checkpoints=3)
    assert r1.is_causal, r1.detail
    assert r2.is_causal, r2.detail
    assert r3.is_causal, r3.detail
