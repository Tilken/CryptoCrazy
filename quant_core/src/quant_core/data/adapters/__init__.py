"""Market data adapters (Binance, Bybit, and future B3Base bridge)."""

from .base import (
    AdapterChain,
    AdapterError,
    AdapterHealth,
    AdapterUnavailable,
    MarketDataAdapter,
    NoDataReturned,
    SymbolNotSupported,
    TimeframeNotSupported,
)
from .binance import BinanceAdapter
from .bybit import BybitAdapter

__all__ = [
    "MarketDataAdapter",
    "AdapterChain",
    "AdapterHealth",
    "AdapterError",
    "AdapterUnavailable",
    "SymbolNotSupported",
    "TimeframeNotSupported",
    "NoDataReturned",
    "BinanceAdapter",
    "BybitAdapter",
]
