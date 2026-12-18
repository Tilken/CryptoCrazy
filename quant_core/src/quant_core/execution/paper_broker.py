"""Deterministic Paper Trading Broker with Realistic CostModel & Persistent JSONL Audit Trail.

Models:
* Exact USD margin accounting (cash + unrealized PnL = equity, updated mark-to-market).
* Realistic Maker / Taker fees + volatility-scaled slippage from ``domain.costs.CostModel``.
* Historical/live perpetual funding settlement cashflows (longs pay positive funding, shorts receive).
* Persistent atomic state (``state.json``) + append-only ``fills.jsonl`` & ``equity_log.jsonl``.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Mapping

from ..domain.costs import (
    CRYPTO_PERP_DEFAULT_COSTS,
    CRYPTO_SPOT_DEFAULT_COSTS,
    CostModel,
    ExecutionLiquidity,
)
from ..domain.market_data import MarketType
from .interfaces import (
    AccountSnapshot,
    OrderFill,
    OrderIntent,
    OrderSide,
    OrderType,
    PositionState,
)

DEFAULT_PAPER_DIR = Path(__file__).resolve().parents[3] / "data" / "paper_trading"


class DeterministicPaperBroker:
    """100% deterministic paper broker with persistent audit logs."""

    def __init__(
        self,
        *,
        run_name: str = "default",
        initial_capital_usd: float = 10_000.0,
        state_dir: Path | str | None = None,
        perp_cost_model: CostModel = CRYPTO_PERP_DEFAULT_COSTS,
        spot_cost_model: CostModel = CRYPTO_SPOT_DEFAULT_COSTS,
        stress_multiplier: float = 1.0,
        load_existing: bool = True,
    ) -> None:
        self.run_name = run_name
        self.base_dir = (Path(state_dir) if state_dir else DEFAULT_PAPER_DIR) / run_name
        self.state_path = self.base_dir / "state.json"
        self.fills_path = self.base_dir / "fills.jsonl"
        self.equity_path = self.base_dir / "equity_log.jsonl"

        self.perp_cost_model = perp_cost_model
        self.spot_cost_model = spot_cost_model
        self.stress_multiplier = float(stress_multiplier)

        self.initial_capital_usd = float(initial_capital_usd)
        self.cash_usd = float(initial_capital_usd)
        self.peak_equity_usd = float(initial_capital_usd)
        self.day_start_equity_usd = float(initial_capital_usd)
        self.last_day_str: str = ""
        self.realized_pnl_usd: float = 0.0
        self.cumulative_fees_usd: float = 0.0
        self.cumulative_slippage_usd: float = 0.0
        self.cumulative_funding_usd: float = 0.0
        self.positions: dict[str, PositionState] = {}
        self._fill_seq: int = 0

        if load_existing and self.state_path.exists():
            self._load_state()

    @staticmethod
    def _pos_key(symbol: str, market_type: MarketType) -> str:
        return f"{symbol.upper()}:{market_type.value}"

    def _cost_model_for(self, market_type: MarketType) -> CostModel:
        return self.spot_cost_model if market_type == MarketType.SPOT else self.perp_cost_model

    def _compute_equity(self) -> tuple[float, float]:
        unr = sum(p.unrealized_pnl_usd for p in self.positions.values())
        return self.cash_usd + unr, unr

    def get_position_weights(self) -> dict[str, float]:
        eq, _ = self._compute_equity()
        if eq <= 1e-12:
            return {}
        return {
            key: pos.notional_usd / eq
            for key, pos in self.positions.items()
            if abs(pos.quantity) > 1e-12
        }

    def get_snapshot(self, timestamp_utc: str) -> AccountSnapshot:
        eq, unr = self._compute_equity()
        self.peak_equity_usd = max(self.peak_equity_usd, eq)
        day_str = timestamp_utc[:10]
        if day_str != self.last_day_str:
            self.day_start_equity_usd = eq
            self.last_day_str = day_str

        hwm_dd = (
            max(0.0, (self.peak_equity_usd - eq) / self.peak_equity_usd * 100.0)
            if self.peak_equity_usd > 1e-12
            else 0.0
        )
        gross = sum(abs(p.notional_usd) for p in self.positions.values()) / max(eq, 1e-12)
        net = sum(p.notional_usd for p in self.positions.values()) / max(eq, 1e-12)

        return AccountSnapshot(
            timestamp_utc=timestamp_utc,
            initial_capital_usd=self.initial_capital_usd,
            cash_usd=self.cash_usd,
            equity_usd=eq,
            peak_equity_usd=self.peak_equity_usd,
            day_start_equity_usd=self.day_start_equity_usd,
            hwm_drawdown_pct=hwm_dd,
            gross_exposure=gross,
            net_exposure=net,
            realized_pnl_usd=self.realized_pnl_usd,
            unrealized_pnl_usd=unr,
            cumulative_fees_usd=self.cumulative_fees_usd,
            cumulative_slippage_usd=self.cumulative_slippage_usd,
            cumulative_funding_usd=self.cumulative_funding_usd,
            positions={k: p.to_dict() for k, p in sorted(self.positions.items()) if abs(p.quantity) > 1e-12},
        )

    def mark_to_market(self, timestamp_utc: str, prices: Mapping[str, float]) -> AccountSnapshot:
        for key, pos in self.positions.items():
            px = prices.get(key)
            if px is None:
                px = prices.get(pos.symbol)
            if px is not None and px > 0.0:
                pos.mark_price = float(px)
        return self.get_snapshot(timestamp_utc)

    def apply_funding(
        self,
        timestamp_utc: str,
        funding_rates: Mapping[str, float],
        prices: Mapping[str, float],
    ) -> float:
        """Apply funding cashflow to open PERP positions (positive rate: longs pay, shorts receive)."""
        total_cf = 0.0
        for key, pos in self.positions.items():
            if pos.market_type != MarketType.PERP or abs(pos.quantity) < 1e-12:
                continue
            rate = funding_rates.get(pos.symbol, 0.0)
            if abs(rate) < 1e-15:
                continue
            px = prices.get(key, prices.get(pos.symbol, pos.mark_price))
            if px <= 0.0:
                continue
            pos.mark_price = float(px)
            # Cashflow = -notional * funding_rate (long > 0 pays positive rate; short < 0 receives)
            cf = -(pos.quantity * pos.mark_price) * float(rate)
            self.cash_usd += cf
            self.cumulative_funding_usd += cf
            total_cf += cf
        return total_cf

    def execute_intents(
        self,
        timestamp_utc: str,
        intents: list[OrderIntent],
        prices: Mapping[str, float],
        bar_volatilities: Mapping[str, float] | None = None,
    ) -> list[OrderFill]:
        fills: list[OrderFill] = []
        vols = bar_volatilities or {}

        for intent in intents:
            if intent.quantity <= 1e-12:
                continue
            key = self._pos_key(intent.symbol, intent.market_type)
            mid_px = prices.get(key, prices.get(intent.symbol, 0.0))
            if mid_px <= 0.0:
                continue

            liq = (
                ExecutionLiquidity.MAKER
                if intent.order_type == OrderType.LIMIT_MAKER
                else ExecutionLiquidity.TAKER
            )
            bar_vol = float(vols.get(intent.symbol, 0.02))
            cb = self._cost_model_for(intent.market_type).one_way_cost(
                liquidity=liq,
                bar_volatility=bar_vol,
                stress_multiplier=self.stress_multiplier,
            )

            signed_qty = intent.quantity if intent.side == OrderSide.BUY else -intent.quantity
            slip_rate = cb.slippage_rate
            exec_px = mid_px * (1.0 + slip_rate) if signed_qty > 0 else mid_px * (1.0 - slip_rate)
            notional = abs(signed_qty) * mid_px
            fee_usd = notional * cb.fee_rate
            slip_usd = abs(signed_qty) * abs(exec_px - mid_px)

            pos = self.positions.get(key)
            if pos is None:
                pos = PositionState(symbol=intent.symbol.upper(), market_type=intent.market_type)
                self.positions[key] = pos

            # Realized PnL when reducing/closing/reversing existing position
            realized = 0.0
            old_qty = pos.quantity
            new_qty = old_qty + signed_qty

            if abs(old_qty) < 1e-12:
                pos.quantity = new_qty
                pos.avg_entry_price = exec_px
            elif (old_qty > 0 and signed_qty > 0) or (old_qty < 0 and signed_qty < 0):
                # Adding to existing position
                pos.avg_entry_price = (
                    abs(old_qty) * pos.avg_entry_price + abs(signed_qty) * exec_px
                ) / max(abs(new_qty), 1e-12)
                pos.quantity = new_qty
            else:
                # Reducing, closing, or flipping
                closed_qty = min(abs(old_qty), abs(signed_qty))
                direction = 1.0 if old_qty > 0 else -1.0
                realized = closed_qty * direction * (exec_px - pos.avg_entry_price)
                self.cash_usd += realized
                self.realized_pnl_usd += realized
                if abs(new_qty) < 1e-12:
                    pos.quantity = 0.0
                    pos.avg_entry_price = 0.0
                elif (old_qty > 0 and new_qty < 0) or (old_qty < 0 and new_qty > 0):
                    pos.quantity = new_qty
                    pos.avg_entry_price = exec_px
                else:
                    pos.quantity = new_qty

            pos.mark_price = mid_px
            self.cash_usd -= fee_usd
            self.cumulative_fees_usd += fee_usd
            self.cumulative_slippage_usd += slip_usd

            self._fill_seq += 1
            fill = OrderFill(
                fill_id=f"paper_{self._fill_seq:06d}_{uuid.uuid4().hex[:6]}",
                timestamp_utc=timestamp_utc,
                symbol=intent.symbol.upper(),
                market_type=intent.market_type,
                side=intent.side,
                quantity=intent.quantity,
                exec_price=exec_px,
                notional_usd=notional,
                fee_usd=fee_usd,
                slippage_usd=slip_usd,
                realized_pnl_usd=realized,
                strategy_tag=intent.strategy_tag,
            )
            fills.append(fill)

        # Prune closed dust positions
        self.positions = {k: p for k, p in self.positions.items() if abs(p.quantity) > 1e-12}
        if fills:
            self._append_jsonl(self.fills_path, [f.to_dict() for f in fills])
        return fills

    def log_snapshot(self, snap: AccountSnapshot, extra: Mapping[str, Any] | None = None) -> None:
        row = snap.to_dict()
        if extra:
            row.update(extra)
        self._append_jsonl(self.equity_path, [row])

    def _append_jsonl(self, path: Path, rows: list[dict[str, Any]]) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, default=str) + "\n")

    def save_state(self) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "run_name": self.run_name,
            "initial_capital_usd": self.initial_capital_usd,
            "cash_usd": self.cash_usd,
            "peak_equity_usd": self.peak_equity_usd,
            "day_start_equity_usd": self.day_start_equity_usd,
            "last_day_str": self.last_day_str,
            "realized_pnl_usd": self.realized_pnl_usd,
            "cumulative_fees_usd": self.cumulative_fees_usd,
            "cumulative_slippage_usd": self.cumulative_slippage_usd,
            "cumulative_funding_usd": self.cumulative_funding_usd,
            "fill_seq": self._fill_seq,
            "positions": {k: p.to_dict() for k, p in self.positions.items()},
        }
        tmp = self.state_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self.state_path)

    def _load_state(self) -> None:
        raw = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.initial_capital_usd = float(raw.get("initial_capital_usd", self.initial_capital_usd))
        self.cash_usd = float(raw.get("cash_usd", self.cash_usd))
        self.peak_equity_usd = float(raw.get("peak_equity_usd", self.peak_equity_usd))
        self.day_start_equity_usd = float(raw.get("day_start_equity_usd", self.day_start_equity_usd))
        self.last_day_str = str(raw.get("last_day_str", ""))
        self.realized_pnl_usd = float(raw.get("realized_pnl_usd", 0.0))
        self.cumulative_fees_usd = float(raw.get("cumulative_fees_usd", 0.0))
        self.cumulative_slippage_usd = float(raw.get("cumulative_slippage_usd", 0.0))
        self.cumulative_funding_usd = float(raw.get("cumulative_funding_usd", 0.0))
        self._fill_seq = int(raw.get("fill_seq", 0))
        self.positions = {}
        for k, pd_dict in (raw.get("positions") or {}).items():
            self.positions[k] = PositionState(
                symbol=str(pd_dict["symbol"]),
                market_type=MarketType(pd_dict["market_type"]),
                quantity=float(pd_dict["quantity"]),
                avg_entry_price=float(pd_dict["avg_entry_price"]),
                mark_price=float(pd_dict.get("mark_price", pd_dict["avg_entry_price"])),
            )
