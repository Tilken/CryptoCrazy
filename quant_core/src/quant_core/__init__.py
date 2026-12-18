"""quant_core — Deterministic quant research, anti-overfitting validation, and portfolio engine."""

from .domain.calendar import Crypto24x7Calendar, SessionCalendar
from .domain.costs import CostBreakdown, CostModel, CryptoCostModel, ExecutionLiquidity
from .domain.market_data import (
    OHLCV_COLUMNS,
    AssetClass,
    FundingData,
    InstrumentSpec,
    MarketData,
    MarketType,
    OpenInterestData,
    SchemaError,
    SessionSpec,
    Timeframe,
    TIMEFRAMES,
)
from .domain.strategy import (
    ContextAdjustment,
    ContextOverlay,
    NoOpContextOverlay,
    Strategy,
    StrategyKind,
    StrategyMeta,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "AssetClass",
    "MarketType",
    "Timeframe",
    "TIMEFRAMES",
    "SessionSpec",
    "InstrumentSpec",
    "MarketData",
    "FundingData",
    "OpenInterestData",
    "OHLCV_COLUMNS",
    "SchemaError",
    "SessionCalendar",
    "Crypto24x7Calendar",
    "CostModel",
    "CryptoCostModel",
    "CostBreakdown",
    "ExecutionLiquidity",
    "Strategy",
    "StrategyKind",
    "StrategyMeta",
    "ContextAdjustment",
    "ContextOverlay",
    "NoOpContextOverlay",
]
