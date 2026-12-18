"""Unit tests for Deterministic Execution Layer, Paper Broker, and Rodada 4/5 Causality."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from quant_core.domain.market_data import MarketType
from quant_core.domain.strategy import ContextAdjustment
from quant_core.execution import (
    DeterministicExecutionEngine,
    DeterministicPaperBroker,
    OrderIntent,
    OrderSide,
    OrderType,
)
from quant_core.portfolio.risk_engine import PortfolioRiskLimits
from quant_core.strategies.round4 import ROUND4_STRATEGIES
from quant_core.strategies.round5 import ROUND5_STRATEGIES
from quant_core.validation.causality import check_signal_causality


def _synthetic_panels(n_bars: int = 240, n_assets: int = 8) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(42)
    idx = pd.date_range("2024-01-01", periods=n_bars, freq="1D", tz="UTC")
    panels: dict[str, pd.DataFrame] = {}
    for j in range(n_assets):
        sym = f"COIN{j}"
        r = rng.normal(0.0005, 0.03, size=n_bars)
        close = 100.0 * np.cumprod(1.0 + r)
        high = close * (1.0 + rng.uniform(0.005, 0.03, size=n_bars))
        low = close * (1.0 - rng.uniform(0.005, 0.03, size=n_bars))
        funding = rng.normal(0.0001 * (j - n_assets / 2) / 3.0, 0.0002, size=n_bars)
        panels[sym] = pd.DataFrame(
            {
                "open": close,
                "high": high,
                "low": low,
                "close": close,
                "volume": rng.uniform(1e5, 1e6, size=n_bars),
                "funding_rate": funding,
            },
            index=idx,
        )
    return panels


def test_round4_and_round5_strict_causality() -> None:
    panels = _synthetic_panels(n_bars=220, n_assets=8)
    for strat, _ in ROUND4_STRATEGIES + ROUND5_STRATEGIES:
        space = strat.param_space()
        params = {k: v[0] for k, v in space.items()}
        rep = check_signal_causality(strat.generate_signals, panels, params, n_checkpoints=3)
        assert rep.is_causal, f"{strat.meta.name} failed causality: {rep.detail}"


def test_paper_broker_accounting_funding_and_persistence(tmp_path: Path) -> None:
    broker = DeterministicPaperBroker(
        run_name="unit_test_book",
        initial_capital_usd=10_000.0,
        state_dir=tmp_path,
        load_existing=False,
    )
    ts1 = "2026-10-01T00:00:00Z"
    intents = [
        OrderIntent(
            symbol="BTC",
            market_type=MarketType.SPOT,
            side=OrderSide.BUY,
            quantity=0.05,
            notional_usd=5_000.0,
            order_type=OrderType.LIMIT_MAKER,
        ),
        OrderIntent(
            symbol="BTC",
            market_type=MarketType.PERP,
            side=OrderSide.SELL,
            quantity=0.05,
            notional_usd=5_000.0,
            order_type=OrderType.LIMIT_MAKER,
        ),
    ]
    fills = broker.execute_intents(ts1, intents, prices={"BTC:spot": 100_000.0, "BTC:perp": 100_000.0})
    assert len(fills) == 2
    assert broker.cumulative_fees_usd > 0.0

    # Positive funding: short PERP receives cashflow
    cf = broker.apply_funding(
        "2026-10-02T00:00:00Z",
        funding_rates={"BTC": 0.0003},
        prices={"BTC:perp": 100_000.0},
    )
    assert cf == pytest.approx(1.50, rel=1e-6)

    # Delta-neutral MTM check: price moves +10% on both spot and perp -> net unrealized ~ 0
    snap = broker.mark_to_market(
        "2026-10-02T00:00:00Z",
        prices={"BTC:spot": 110_000.0, "BTC:perp": 110_000.0},
    )
    assert abs(snap.net_exposure) < 1e-6
    assert snap.cumulative_funding_usd == pytest.approx(1.50, rel=1e-6)

    broker.save_state()
    reloaded = DeterministicPaperBroker(
        run_name="unit_test_book",
        initial_capital_usd=10_000.0,
        state_dir=tmp_path,
        load_existing=True,
    )
    assert reloaded.cash_usd == pytest.approx(broker.cash_usd, rel=1e-9)
    assert len(reloaded.positions) == 2


class _VetoHalfOverlay:
    def evaluate(self, as_of_utc: dt.datetime) -> ContextAdjustment:
        return ContextAdjustment(exposure_multiplier=0.5, reason="macro_event_caution")


def test_execution_engine_context_overlay_and_kill_switch(tmp_path: Path) -> None:
    broker = DeterministicPaperBroker(
        run_name="risk_test",
        initial_capital_usd=10_000.0,
        state_dir=tmp_path,
        load_existing=False,
    )
    engine = DeterministicExecutionEngine(
        broker,
        risk_limits=PortfolioRiskLimits(kill_hwm_dd_pct=15.0, max_gross_exposure=2.0),
        context_overlay=_VetoHalfOverlay(),
        rebalance_band=0.01,
    )

    # Step 1: ContextOverlay scales proposed +0.40 weight down to +0.20 (never creates or amplifies orders)
    r1 = engine.step(
        timestamp="2026-10-01T00:00:00Z",
        target_weights={"BTC:perp": 0.40},
        prices={"BTC:perp": 100_000.0},
    )
    assert r1.context_scale == pytest.approx(0.5)
    assert r1.gross_exposure == pytest.approx(0.20, abs=0.02)

    # Step 2: Simulate severe HWM drawdown -> kill switch closes all positions to 0
    broker.peak_equity_usd = 12_000.0
    broker.cash_usd = 9_500.0  # > 15% HWM DD
    r2 = engine.step(
        timestamp="2026-10-02T00:00:00Z",
        target_weights={"BTC:perp": 0.40},
        prices={"BTC:perp": 100_000.0},
    )
    assert r2.risk_tier == "KILL_SWITCH"
    assert r2.gross_exposure == pytest.approx(0.0, abs=1e-6)


def test_paper_view_and_dashboard_tab3_render(tmp_path: Path) -> None:
    from quant_core.reporting.dashboard import render_dashboard_html
    from quant_core.reporting.paper_view import load_paper_trading_payload

    broker = DeterministicPaperBroker(
        run_name="live_test_book",
        initial_capital_usd=10_000.0,
        state_dir=tmp_path,
        load_existing=False,
    )
    engine = DeterministicExecutionEngine(broker, rebalance_band=0.01)
    engine.step(
        timestamp="2026-10-01T00:00:00Z",
        target_weights={"BTC:spot": 0.25, "BTC:perp": -0.25},
        prices={"BTC:spot": 100_000.0, "BTC:perp": 100_000.0},
    )

    paper_payload = load_paper_trading_payload(paper_dir=tmp_path, reports_dir=tmp_path)
    assert len(paper_payload["books"]) == 1
    assert paper_payload["books"][0]["run_name"] == "live_test_book"
    assert paper_payload["books"][0]["n_positions"] == 2

    html = render_dashboard_html(
        {
            "run_id": "test_run",
            "generated_at_utc": "2026-12-07 00:00:00 UTC",
            "elapsed_s": 1.0,
            "train_end_utc": "2026-09-30T23:59:59Z",
            "exchange": "binance",
            "symbols": ["BTC"],
            "timeframes": ["1d"],
            "round2_trials": 1,
            "cumulative_trials": 1,
            "n_passed": 1,
            "n_total": 1,
            "reports": [],
            "paper_trading": paper_payload,
        }
    )
    assert "tab-paper" in html
    assert "live_test_book" in html
    assert "runPaperStep" in html
