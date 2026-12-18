"""100% Deterministic Execution Engine (Signal -> PortfolioRiskEngine -> Rebalance -> Broker).

Zero LLM calls on the critical path.
Supports:
* Single-step daily execution (``step``) for live/scheduled paper trading.
* Bar-by-bar deterministic replay over unseen windows (``replay``).
* Optional ``ContextOverlay`` hook strictly restricted to veto / exposure reduction in ``[0, 1]``.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any, Mapping

import pandas as pd

from ..domain.market_data import MarketType
from ..domain.strategy import ContextOverlay
from ..portfolio.risk_engine import PortfolioRiskDecision, PortfolioRiskEngine, PortfolioRiskLimits
from .interfaces import (
    AccountSnapshot,
    ExecutionBroker,
    OrderFill,
    OrderIntent,
    OrderSide,
    OrderType,
)


@dataclass(frozen=True)
class FrozenPortfolioSpec:
    """Immutable production portfolio specification frozen strictly on RESEARCH data."""

    name: str
    frozen_at_train_end_utc: str = "2026-09-30T23:59:59Z"
    symbols: tuple[str, ...] = (
        "ADA", "AVAX", "BNB", "BTC", "DOGE", "DOT",
        "ETH", "LINK", "LTC", "NEAR", "SOL", "XRP",
    )
    carry_sleeve_weight: float = 1.0  # Approved 9/9 funding_carry_pm_basket_1d_6y
    xs_sleeve_weight: float = 0.0     # Optional shadow sleeve (xs_carry_momentum_v4)
    carry_params: Mapping[str, Any] = field(
        default_factory=lambda: {
            "lookback_periods": 21,
            "entry_threshold": 0.00003,
            "exit_threshold": 0.0,
            "allow_reverse": False,
            "margin_mode": "portfolio_margin",
            "capital_efficiency": 0.85,
        }
    )
    xs_params: Mapping[str, Any] = field(
        default_factory=lambda: {
            "mom_lb": 20,
            "carry_weight": 0.4,
            "rebalance_every": 7,
        }
    )
    rebalance_band: float = 0.02


@dataclass(frozen=True)
class StepReport:
    """Full auditable output of one deterministic execution step."""

    timestamp_utc: str
    risk_tier: str
    hwm_dd_pct: float
    risk_scale: float
    context_scale: float
    funding_cashflow_usd: float
    n_fills: int
    equity_usd: float
    gross_exposure: float
    net_exposure: float
    intents: list[dict[str, Any]]
    fills: list[dict[str, Any]]
    risk_reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp_utc": self.timestamp_utc,
            "risk_tier": self.risk_tier,
            "hwm_dd_pct": round(self.hwm_dd_pct, 4),
            "risk_scale": round(self.risk_scale, 4),
            "context_scale": round(self.context_scale, 4),
            "funding_cashflow_usd": round(self.funding_cashflow_usd, 4),
            "n_fills": self.n_fills,
            "equity_usd": round(self.equity_usd, 4),
            "gross_exposure": round(self.gross_exposure, 4),
            "net_exposure": round(self.net_exposure, 4),
            "intents": self.intents,
            "fills": self.fills,
            "risk_reasons": list(self.risk_reasons),
        }


class DeterministicExecutionEngine:
    """Deterministic orchestrator connecting target weights, risk engine, and broker."""

    def __init__(
        self,
        broker: ExecutionBroker,
        *,
        risk_limits: PortfolioRiskLimits | None = None,
        context_overlay: ContextOverlay | None = None,
        rebalance_band: float = 0.02,
        default_order_type: OrderType = OrderType.LIMIT_MAKER,
    ) -> None:
        self.broker = broker
        self.risk_engine = PortfolioRiskEngine(
            limits=risk_limits or PortfolioRiskLimits(max_gross_exposure=2.5, max_net_exposure=1.0),
            context_overlay=context_overlay,
        )
        self.rebalance_band = float(rebalance_band)
        self.default_order_type = default_order_type

    def step(
        self,
        *,
        timestamp: pd.Timestamp | dt.datetime | str,
        target_weights: Mapping[str, float],
        prices: Mapping[str, float],
        funding_rates: Mapping[str, float] | None = None,
        bar_volatilities: Mapping[str, float] | None = None,
        strategy_tag: str = "portfolio",
        persist: bool = True,
    ) -> StepReport:
        """Execute one deterministic bar: MTM -> Funding -> Risk -> Rebalance -> Fills -> Log.

        ``target_weights`` keys use ``"SYMBOL:perp"`` or ``"SYMBOL:spot"`` (defaulting to
        ``MarketType.PERP`` if no suffix is given).
        """
        ts = pd.Timestamp(timestamp)
        if ts.tzinfo is None:
            ts = ts.tz_localize("UTC")
        else:
            ts = ts.tz_convert("UTC")
        ts_str = ts.strftime("%Y-%m-%dT%H:%M:%SZ")

        # 1. Mark-to-market existing positions & settle funding first
        self.broker.mark_to_market(ts_str, prices)
        funding_cf = 0.0
        if funding_rates:
            funding_cf = self.broker.apply_funding(ts_str, funding_rates, prices)
        snap_pre = self.broker.get_snapshot(ts_str)

        # 2. Evaluate PortfolioRiskEngine (HWM drawdown + optional ContextOverlay [0, 1])
        # Risk engine checks net/gross across normalized symbol keys
        norm_targets: dict[str, float] = {}
        for raw_k, w in target_weights.items():
            if ":" in raw_k:
                sym_u, mt_s = raw_k.split(":", 1)
                k_norm = f"{sym_u.upper()}:{mt_s.lower()}"
            else:
                k_norm = f"{raw_k.upper()}:perp"
            norm_targets[k_norm] = float(w)

        decision: PortfolioRiskDecision = self.risk_engine.evaluate(
            current_equity=snap_pre.equity_usd,
            peak_equity=snap_pre.peak_equity_usd,
            day_start_equity=snap_pre.day_start_equity_usd,
            proposed_weights=norm_targets,
            as_of_utc=ts.to_pydatetime(),
        )
        final_targets = (
            {k: 0.0 for k in set(norm_targets) | set(snap_pre.positions)}
            if decision.must_close_all
            else decision.adjusted_weights
        )

        # 3. Diff against current weights with rebalance band
        eq = max(snap_pre.equity_usd, 1e-12)
        cur_weights: dict[str, float] = {}
        for k, pos_d in snap_pre.positions.items():
            cur_weights[k] = float(pos_d.get("notional_usd", 0.0)) / eq

        all_keys = sorted(set(cur_weights) | set(final_targets))
        intents: list[OrderIntent] = []
        for key in all_keys:
            sym, mt_s = key.split(":", 1)
            mtype = MarketType(mt_s)
            cur_w = cur_weights.get(key, 0.0)
            tgt_w = final_targets.get(key, 0.0)
            dw = tgt_w - cur_w

            # Always allow full close to 0.0; otherwise respect rebalance_band
            if abs(tgt_w) > 1e-9 and abs(dw) < self.rebalance_band:
                continue
            if abs(dw) < 1e-6:
                continue

            px = prices.get(key, prices.get(sym, 0.0))
            if px <= 0.0:
                continue
            notional = abs(dw) * eq
            qty = notional / px
            side = OrderSide.BUY if dw > 0 else OrderSide.SELL
            intents.append(
                OrderIntent(
                    symbol=sym,
                    market_type=mtype,
                    side=side,
                    quantity=qty,
                    notional_usd=notional,
                    order_type=self.default_order_type,
                    target_weight=tgt_w,
                    strategy_tag=strategy_tag,
                    reason="kill_switch_close" if decision.must_close_all else "rebalance",
                )
            )

        # 4. Execute deterministically through broker & persist audit log
        fills: list[OrderFill] = self.broker.execute_intents(
            ts_str, intents, prices, bar_volatilities=bar_volatilities
        )
        snap_post = self.broker.get_snapshot(ts_str)
        if persist:
            if hasattr(self.broker, "log_snapshot"):
                self.broker.log_snapshot(
                    snap_post,
                    extra={
                        "risk_tier": decision.tier.value,
                        "risk_scale": decision.risk_scale,
                        "context_scale": decision.context_scale,
                        "n_fills": len(fills),
                    },
                )
            self.broker.save_state()

        return StepReport(
            timestamp_utc=ts_str,
            risk_tier=decision.tier.value,
            hwm_dd_pct=decision.hwm_dd_pct,
            risk_scale=decision.risk_scale,
            context_scale=decision.context_scale,
            funding_cashflow_usd=funding_cf,
            n_fills=len(fills),
            equity_usd=snap_post.equity_usd,
            gross_exposure=snap_post.gross_exposure,
            net_exposure=snap_post.net_exposure,
            intents=[i.to_dict() for i in intents],
            fills=[f.to_dict() for f in fills],
            risk_reasons=decision.reasons,
        )
