"""Market-Agnostic Execution Contracts (Phase 1 Crypto Perp/Spot, Phase 2 B3 Swing).

Zero LLM calls, zero vendor lock-in. Any exchange adapter (Paper, Binance Live,
Bybit Live, or future B3 MetaTrader/FIX) implements ``ExecutionBroker``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Protocol, runtime_checkable

from ..domain.market_data import MarketType


class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    LIMIT_MAKER = "LIMIT_MAKER"
    MARKET_TAKER = "MARKET_TAKER"


@dataclass(frozen=True)
class OrderIntent:
    """Deterministic rebalance instruction emitted by the Execution Engine."""

    symbol: str
    market_type: MarketType
    side: OrderSide
    quantity: float  # always positive
    notional_usd: float
    order_type: OrderType = OrderType.LIMIT_MAKER
    target_weight: float = 0.0
    strategy_tag: str = ""
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "market_type": self.market_type.value,
            "side": self.side.value,
            "quantity": round(self.quantity, 8),
            "notional_usd": round(self.notional_usd, 4),
            "order_type": self.order_type.value,
            "target_weight": round(self.target_weight, 6),
            "strategy_tag": self.strategy_tag,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class OrderFill:
    """Immutable executed fill with explicit fee & slippage accounting."""

    fill_id: str
    timestamp_utc: str
    symbol: str
    market_type: MarketType
    side: OrderSide
    quantity: float
    exec_price: float
    notional_usd: float
    fee_usd: float
    slippage_usd: float
    realized_pnl_usd: float = 0.0
    strategy_tag: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "fill_id": self.fill_id,
            "timestamp_utc": self.timestamp_utc,
            "symbol": self.symbol,
            "market_type": self.market_type.value,
            "side": self.side.value,
            "quantity": round(self.quantity, 8),
            "exec_price": round(self.exec_price, 6),
            "notional_usd": round(self.notional_usd, 4),
            "fee_usd": round(self.fee_usd, 6),
            "slippage_usd": round(self.slippage_usd, 6),
            "realized_pnl_usd": round(self.realized_pnl_usd, 4),
            "strategy_tag": self.strategy_tag,
        }


@dataclass
class PositionState:
    """Live or paper position in a single instrument."""

    symbol: str
    market_type: MarketType
    quantity: float = 0.0  # signed (+ long, - short)
    avg_entry_price: float = 0.0
    mark_price: float = 0.0

    @property
    def notional_usd(self) -> float:
        return self.quantity * self.mark_price

    @property
    def unrealized_pnl_usd(self) -> float:
        if abs(self.quantity) < 1e-12 or self.mark_price <= 0.0:
            return 0.0
        return self.quantity * (self.mark_price - self.avg_entry_price)

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "market_type": self.market_type.value,
            "quantity": round(self.quantity, 8),
            "avg_entry_price": round(self.avg_entry_price, 6),
            "mark_price": round(self.mark_price, 6),
            "notional_usd": round(self.notional_usd, 4),
            "unrealized_pnl_usd": round(self.unrealized_pnl_usd, 4),
        }


@dataclass(frozen=True)
class AccountSnapshot:
    """Point-in-time auditable portfolio state."""

    timestamp_utc: str
    initial_capital_usd: float
    cash_usd: float
    equity_usd: float
    peak_equity_usd: float
    day_start_equity_usd: float
    hwm_drawdown_pct: float
    gross_exposure: float
    net_exposure: float
    realized_pnl_usd: float
    unrealized_pnl_usd: float
    cumulative_fees_usd: float
    cumulative_slippage_usd: float
    cumulative_funding_usd: float
    positions: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp_utc": self.timestamp_utc,
            "initial_capital_usd": round(self.initial_capital_usd, 4),
            "cash_usd": round(self.cash_usd, 4),
            "equity_usd": round(self.equity_usd, 4),
            "peak_equity_usd": round(self.peak_equity_usd, 4),
            "day_start_equity_usd": round(self.day_start_equity_usd, 4),
            "hwm_drawdown_pct": round(self.hwm_drawdown_pct, 4),
            "gross_exposure": round(self.gross_exposure, 4),
            "net_exposure": round(self.net_exposure, 4),
            "realized_pnl_usd": round(self.realized_pnl_usd, 4),
            "unrealized_pnl_usd": round(self.unrealized_pnl_usd, 4),
            "cumulative_fees_usd": round(self.cumulative_fees_usd, 4),
            "cumulative_slippage_usd": round(self.cumulative_slippage_usd, 4),
            "cumulative_funding_usd": round(self.cumulative_funding_usd, 4),
            "positions": self.positions,
        }


@runtime_checkable
class ExecutionBroker(Protocol):
    """Unified broker contract for Paper, Crypto Live (Binance/Bybit), and B3 adapters."""

    def get_snapshot(self, timestamp_utc: str) -> AccountSnapshot: ...

    def mark_to_market(self, timestamp_utc: str, prices: Mapping[str, float]) -> AccountSnapshot: ...

    def apply_funding(
        self,
        timestamp_utc: str,
        funding_rates: Mapping[str, float],
        prices: Mapping[str, float],
    ) -> float: ...

    def execute_intents(
        self,
        timestamp_utc: str,
        intents: list[OrderIntent],
        prices: Mapping[str, float],
        bar_volatilities: Mapping[str, float] | None = None,
    ) -> list[OrderFill]: ...

    def save_state(self) -> None: ...
