"""100% Deterministic Execution & Paper Trading Layer (Zero LLM Calls on Critical Path).

Provides:
* Market-agnostic ``ExecutionBroker`` protocol (Crypto Binance/Bybit now, B3 Swing later).
* ``DeterministicPaperBroker`` with realistic maker/taker fees, vol-scaled slippage,
  historical funding cashflow settlement, and persistent JSONL audit logs.
* ``DeterministicExecutionEngine`` wiring frozen validated strategies ->
  ``PortfolioRiskEngine`` (HWM drawdown + optional ``ContextOverlay`` [0, 1] veto) ->
  rebalance band -> ``OrderIntent`` -> ``ExecutionBroker``.
* Single-shot ``HoldoutVault`` final evaluation harness.
"""

from .engine import DeterministicExecutionEngine, FrozenPortfolioSpec, StepReport
from .interfaces import (
    AccountSnapshot,
    ExecutionBroker,
    OrderFill,
    OrderIntent,
    OrderSide,
    OrderType,
    PositionState,
)
from .paper_broker import DeterministicPaperBroker

__all__ = [
    "AccountSnapshot",
    "DeterministicExecutionEngine",
    "DeterministicPaperBroker",
    "ExecutionBroker",
    "FrozenPortfolioSpec",
    "OrderFill",
    "OrderIntent",
    "OrderSide",
    "OrderType",
    "PositionState",
    "StepReport",
]
