"""
Data Engine Module

Motor de processamento de dados financeiros usando Polars para alta performance.
Inclui suporte a múltiplos timeframes.
"""

from .loader import DataLoader
from .bybit_fetcher import BybitDataFetcher, BybitDataValidator
from .resampler import (
    resample_ohlcv,
    generate_multi_timeframe_data,
    get_available_target_timeframes,
    MultiTimeframeValidator,
)
from .data_cache import DataCache, get_data_cache
from .realistic_data import RealisticDataGenerator, test_realistic_data

__all__ = [
    "DataLoader",
    "BybitDataFetcher",
    "BybitDataValidator",
    "resample_ohlcv",
    "generate_multi_timeframe_data",
    "get_available_target_timeframes",
    "MultiTimeframeValidator",
    "DataCache",
    "get_data_cache",
    "RealisticDataGenerator",
    "test_realistic_data",
]
