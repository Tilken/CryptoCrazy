"""Unit tests for Multi-Strategy Portfolio (HRP, Risk Parity, MRC, Vol Target), Risk Engine, and AST Guard."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from quant_core.domain import ContextAdjustment, ContextOverlay
from quant_core.portfolio import (
    PortfolioRiskEngine,
    PortfolioRiskLimits,
    RiskTier,
    allocate_hrp,
    allocate_risk_parity,
    compute_marginal_risk_contributions,
    evaluate_portfolio,
    select_uncorrelated_subset,
)
from quant_core.research import audit_strategy_source


def test_hrp_penalizes_correlated_cluster_vs_independent_strategy():
    """Verify exact top-down HRP: 2 identical correlated strategies split ~50% while 1 uncorrelated gets ~50%."""
    rng = np.random.default_rng(42)
    idx = pd.date_range("2025-01-01", periods=300, freq="1D", tz="UTC")
    f1 = rng.normal(0.0005, 0.01, size=300)
    f2 = rng.normal(0.0005, 0.01, size=300)
    df = pd.DataFrame(
        {
            "trend_a": f1,
            "trend_b_clone": f1 + rng.normal(0.0, 0.0005, size=300),
            "carry_uncorr": f2,
        },
        index=idx,
    )
    w = allocate_hrp(df, max_weight=None)
    assert sum(w.values()) == pytest.approx(1.0)
    # Uncorrelated carry must receive substantially more weight than each correlated trend clone!
    assert w["carry_uncorr"] > w["trend_a"] * 1.4
    assert w["carry_uncorr"] > w["trend_b_clone"] * 1.4

    # With max_weight cap on 4 strategies, no single strategy exceeds 0.35
    df4 = df.copy()
    df4["ultra_low_vol"] = rng.normal(0.00001, 0.0005, size=300)
    w_capped = allocate_hrp(df4, max_weight=0.35)
    assert sum(w_capped.values()) == pytest.approx(1.0)
    assert max(w_capped.values()) <= 0.35 + 1e-9

    # Risk parity equalizes marginal risk contributions (~33.3% each)
    w_rp = allocate_risk_parity(df)
    mrc = compute_marginal_risk_contributions(df, w_rp)
    assert sum(mrc.values()) == pytest.approx(100.0, abs=1e-4)
    for v in mrc.values():
        assert v == pytest.approx(33.33, abs=1.5)


def test_portfolio_selection_and_evaluation():
    rng = np.random.default_rng(7)
    idx = pd.date_range("2025-01-01", periods=250, freq="1D", tz="UTC")
    s1 = rng.normal(0.0025, 0.01, size=250)
    s2 = s1 + rng.normal(0.0, 0.001, size=250)  # corr ~ 0.99 -> should be filtered out!
    s3 = rng.normal(0.0020, 0.008, size=250)   # uncorrelated -> should be admitted!
    df = pd.DataFrame({"strat1": s1, "strat1_dup": s2, "strat_carry": s3}, index=idx)

    selected = select_uncorrelated_subset(df, max_pairwise_corr=0.45)
    assert "strat_carry" in selected
    assert len(selected) == 2  # only one of {strat1, strat1_dup} + strat_carry

    ev = evaluate_portfolio(df[selected], method="hrp", target_ann_vol=0.15)
    assert ev.diversification_ratio > 1.05
    assert ev.sharpe > 0.0


def test_portfolio_risk_engine_uses_high_water_mark_and_context_veto():
    class ExtremeVeto(ContextOverlay):
        def evaluate(self, as_of_utc: dt.datetime) -> ContextAdjustment:
            return ContextAdjustment(
                exposure_multiplier=0.5,
                vetoed_symbols=frozenset({"SOL"}),
                reason="exchange_halt",
            )

    engine = PortfolioRiskEngine(
        limits=PortfolioRiskLimits(kill_hwm_dd_pct=18.0, max_single_symbol_weight=0.4),
        context_overlay=ExtremeVeto(),
    )
    # Normal equity with context overlay reducing by 50% and vetoing SOL
    dec = engine.evaluate(
        current_equity=100_000.0,
        peak_equity=100_000.0,
        day_start_equity=100_000.0,
        proposed_weights={"BTC": 0.6, "SOL": 0.4},
    )
    assert dec.tier == RiskTier.NORMAL
    assert dec.adjusted_weights["SOL"] == 0.0
    assert dec.adjusted_weights["BTC"] == pytest.approx(0.3)

    # High-Water Mark DD check: doubled from 10k -> 20k, then lost 20% to 16k -> KILL_SWITCH!
    dec_kill = engine.evaluate(
        current_equity=16_000.0,
        peak_equity=20_000.0,
        day_start_equity=17_000.0,
        proposed_weights={"BTC": 0.4},
    )
    assert dec_kill.tier == RiskTier.KILL_SWITCH
    assert dec_kill.hwm_dd_pct == pytest.approx(20.0)
    assert dec_kill.must_close_all is True
    assert dec_kill.adjusted_weights["BTC"] == 0.0


def test_ast_code_guard_allows_pure_math_and_blocks_unsafe_imports():
    good_code = """
import numpy as np
import pandas as pd

def generate_signals(df, params):
    return (df["close"].pct_change(params["n"]) > 0).astype(float).shift(1).fillna(0.0)
"""
    assert audit_strategy_source(good_code).passed is True

    bad_code = """
import os
import openai
import requests

def generate_signals(df, params):
    open("secret.txt")
    return eval("1+1")
"""
    res = audit_strategy_source(bad_code)
    assert res.passed is False
    assert any("openai" in v for v in res.violations)
    assert any("requests" in v for v in res.violations)
    assert any("open()" in v for v in res.violations)
    assert any("eval()" in v for v in res.violations)
