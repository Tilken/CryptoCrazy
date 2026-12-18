"""Data ingestion, Parquet storage, quality auditing, cross-exchange reconciliation, and HoldoutVault."""

from .adapters import (
    AdapterChain,
    AdapterError,
    AdapterHealth,
    AdapterUnavailable,
    BinanceAdapter,
    BybitAdapter,
    MarketDataAdapter,
    NoDataReturned,
    SymbolNotSupported,
    TimeframeNotSupported,
)
from .holdout_vault import HoldoutStatus, HoldoutVault, HoldoutViolation, HoldoutWindow
from .instruments import (
    PHASE1_CRYPTO_BASES,
    get_instruments,
    load_phase1_universe,
    make_crypto_instrument,
    normalize_base_symbol,
)
from .quality import (
    DataQualityReport,
    FundingQualityReport,
    ReconciliationReport,
    audit_funding,
    audit_ohlcv,
    cross_validate_funding,
    cross_validate_ohlcv,
)
from .store import AccessPurpose, ParquetDataStore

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
    "HoldoutVault",
    "HoldoutWindow",
    "HoldoutStatus",
    "HoldoutViolation",
    "PHASE1_CRYPTO_BASES",
    "normalize_base_symbol",
    "make_crypto_instrument",
    "load_phase1_universe",
    "get_instruments",
    "DataQualityReport",
    "FundingQualityReport",
    "ReconciliationReport",
    "audit_ohlcv",
    "audit_funding",
    "cross_validate_ohlcv",
    "cross_validate_funding",
    "ParquetDataStore",
    "AccessPurpose",
]
