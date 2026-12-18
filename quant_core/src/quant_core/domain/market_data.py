"""Canonical market data contracts — exchange-agnostic and market-agnostic.

Design aligned with B3Base conventions so Phase 1 (Crypto 1h/4h/1d) and
Phase 2 (B3 Swing 1d+) share the exact same downstream validation, portfolio,
and execution interfaces:

* DataFrame index is a tz-aware UTC ``DatetimeIndex`` named ``timestamp``,
  strictly increasing, with zero duplicates.
* OHLCV columns are exactly ``open, high, low, close, volume`` (float64).
* Timestamps are left-labeled (candle open time in UTC).
* Unclosed / in-progress bars are rejected before persistence.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping

import numpy as np
import pandas as pd

OHLCV_COLUMNS: tuple[str, ...] = ("open", "high", "low", "close", "volume")
FUNDING_COLUMNS: tuple[str, ...] = ("funding_rate",)
OI_COLUMNS: tuple[str, ...] = ("open_interest", "open_interest_value")
INDEX_NAME: str = "timestamp"


class SchemaError(ValueError):
    """Raised when a DataFrame violates canonical market data invariants."""


class AssetClass(str, Enum):
    CRYPTO_PERP = "crypto_perp"
    CRYPTO_SPOT = "crypto_spot"
    FUTURE = "future"
    EQUITY = "equity"
    INDEX = "index"
    FX_SPOT = "fx_spot"


class MarketType(str, Enum):
    PERP = "perp"
    SPOT = "spot"
    FUTURE = "future"
    EQUITY = "equity"


@dataclass(frozen=True)
class Timeframe:
    """Canonical vendor-independent timeframe."""

    code: str
    seconds: int

    def __str__(self) -> str:
        return self.code

    @property
    def minutes(self) -> float:
        return self.seconds / 60.0

    @property
    def is_intraday(self) -> bool:
        return 0 < self.seconds < 86_400

    @property
    def pandas_freq(self) -> str:
        return _PANDAS_FREQ[self.code]

    def bars_per_year(self, trading_days_per_year: float = 365.0) -> float:
        if self.seconds <= 0:
            raise ValueError(f"Cannot compute fixed bars_per_year for calendar timeframe {self.code}")
        return (trading_days_per_year * 86_400.0) / float(self.seconds)

    @classmethod
    def parse(cls, value: "Timeframe | str") -> "Timeframe":
        if isinstance(value, Timeframe):
            return value
        key = str(value).strip().lower()
        key = _TIMEFRAME_ALIASES.get(key, key)
        if key not in TIMEFRAMES:
            raise ValueError(
                f"Unknown timeframe {value!r}. Supported: {', '.join(TIMEFRAMES)}"
            )
        return TIMEFRAMES[key]


TIMEFRAMES: dict[str, Timeframe] = {
    "5m": Timeframe("5m", 300),
    "15m": Timeframe("15m", 900),
    "30m": Timeframe("30m", 1_800),
    "1h": Timeframe("1h", 3_600),
    "2h": Timeframe("2h", 7_200),
    "4h": Timeframe("4h", 14_400),
    "6h": Timeframe("6h", 21_600),
    "8h": Timeframe("8h", 28_800),
    "12h": Timeframe("12h", 43_200),
    "1d": Timeframe("1d", 86_400),
    "1wk": Timeframe("1wk", 0),
}

_TIMEFRAME_ALIASES: dict[str, str] = {
    "5min": "5m",
    "15min": "15m",
    "30min": "30m",
    "60m": "1h",
    "h1": "1h",
    "h4": "4h",
    "240m": "4h",
    "d1": "1d",
    "1day": "1d",
    "daily": "1d",
    "day": "1d",
    "1w": "1wk",
    "w1": "1wk",
}

_PANDAS_FREQ: dict[str, str] = {
    "5m": "5min",
    "15m": "15min",
    "30m": "30min",
    "1h": "1h",
    "2h": "2h",
    "4h": "4h",
    "6h": "6h",
    "8h": "8h",
    "12h": "12h",
    "1d": "1D",
    "1wk": "1W",
}


@dataclass(frozen=True)
class SessionSpec:
    """Trading hours specification. Crypto is continuous 24/7 UTC."""

    timezone: str = "UTC"
    open: dt.time = dt.time(0, 0)
    close: dt.time = dt.time(23, 59, 59)
    continuous_24h: bool = True
    trading_days_per_year: float = 365.0

    def contains(self, local_time: dt.time) -> bool:
        if self.continuous_24h:
            return True
        return self.open <= local_time < self.close


CRYPTO_24X7_SESSION = SessionSpec(
    timezone="UTC",
    continuous_24h=True,
    trading_days_per_year=365.0,
)


@dataclass(frozen=True)
class InstrumentSpec:
    """Canonical instrument metadata shared by data, validation, portfolio, and execution."""

    symbol: str                         # Canonical base symbol, e.g. "BTC" or "PETR4"
    market_type: MarketType             # PERP, SPOT, FUTURE, EQUITY
    asset_class: AssetClass
    quote_currency: str = "USDT"
    exchange: str = "multi"
    tick_size: float = 0.01
    multiplier: float = 1.0
    funding_interval_hours: float | None = None  # 8.0 for standard crypto perps, None for spot/B3
    session: SessionSpec = CRYPTO_24X7_SESSION
    is_proxy: bool = False
    vendor_symbols: Mapping[str, str] = field(default_factory=dict)

    @property
    def canonical_id(self) -> str:
        """Unique canonical key combining symbol and market type (e.g., 'BTC:perp')."""
        return f"{self.symbol.upper()}:{self.market_type.value}"

    def vendor_symbol(self, vendor: str) -> str:
        key = vendor.lower()
        if key in self.vendor_symbols:
            return self.vendor_symbols[key]
        if self.market_type in (MarketType.PERP, MarketType.SPOT):
            return f"{self.symbol.upper()}{self.quote_currency.upper()}"
        return self.symbol.upper()


def _validate_utc_index(df: pd.DataFrame, *, allow_empty: bool = False) -> None:
    if not isinstance(df, pd.DataFrame):
        raise SchemaError(f"Expected pd.DataFrame, got {type(df).__name__}")
    if not isinstance(df.index, pd.DatetimeIndex):
        raise SchemaError(f"Index must be DatetimeIndex, got {type(df.index).__name__}")
    if df.index.tz is None:
        raise SchemaError("DatetimeIndex must be tz-aware UTC (got tz-naive)")
    if str(df.index.tz) not in ("UTC", "utc", "datetime.timezone.utc"):
        raise SchemaError(f"DatetimeIndex timezone must be UTC, got {df.index.tz}")
    if df.index.name != INDEX_NAME:
        raise SchemaError(f"Index name must be {INDEX_NAME!r}, got {df.index.name!r}")
    if not allow_empty and len(df) == 0:
        raise SchemaError("DataFrame cannot be empty")
    if df.index.has_duplicates:
        n_dup = int(df.index.duplicated().sum())
        raise SchemaError(f"DatetimeIndex has {n_dup} duplicate timestamps")
    if not df.index.is_monotonic_increasing:
        raise SchemaError("DatetimeIndex must be strictly increasing")


def validate_ohlcv(df: pd.DataFrame, *, allow_empty: bool = False) -> pd.DataFrame:
    """Validate canonical OHLCV schema and numeric invariants."""
    _validate_utc_index(df, allow_empty=allow_empty)

    cols = tuple(df.columns)
    if cols != OHLCV_COLUMNS:
        raise SchemaError(f"Columns must be {OHLCV_COLUMNS}, got {cols}")

    for col in OHLCV_COLUMNS:
        if df[col].dtype != np.float64:
            raise SchemaError(f"Column {col!r} must have dtype float64, got {df[col].dtype}")

    if len(df) == 0:
        return df

    arr = df[list(OHLCV_COLUMNS)].to_numpy()
    if not np.all(np.isfinite(arr)):
        raise SchemaError("OHLCV contains NaN or Inf values")

    o, h, l, c, v = (df["open"], df["high"], df["low"], df["close"], df["volume"])
    if (o <= 0).any() or (h <= 0).any() or (l <= 0).any() or (c <= 0).any():
        raise SchemaError("OHLC prices must be strictly positive")
    if (v < 0).any():
        raise SchemaError("Volume must be non-negative")
    # Small relative epsilon for float precision
    eps = 1e-12
    if (h + eps < np.maximum(o, c)).any():
        raise SchemaError("OHLC invariant violated: high < max(open, close)")
    if (l - eps > np.minimum(o, c)).any():
        raise SchemaError("OHLC invariant violated: low > min(open, close)")
    if (h + eps < l).any():
        raise SchemaError("OHLC invariant violated: high < low")

    return df


def validate_funding(df: pd.DataFrame, *, allow_empty: bool = False) -> pd.DataFrame:
    """Validate canonical funding rate schema."""
    _validate_utc_index(df, allow_empty=allow_empty)
    cols = tuple(df.columns)
    if cols != FUNDING_COLUMNS:
        raise SchemaError(f"Funding columns must be {FUNDING_COLUMNS}, got {cols}")
    if df["funding_rate"].dtype != np.float64:
        raise SchemaError(
            f"Column 'funding_rate' must be float64, got {df['funding_rate'].dtype}"
        )
    if len(df) > 0 and not np.all(np.isfinite(df["funding_rate"].to_numpy())):
        raise SchemaError("Funding series contains NaN or Inf values")
    return df


def validate_open_interest(df: pd.DataFrame, *, allow_empty: bool = False) -> pd.DataFrame:
    """Validate canonical open interest schema."""
    _validate_utc_index(df, allow_empty=allow_empty)
    cols = tuple(df.columns)
    if cols != OI_COLUMNS:
        raise SchemaError(f"Open interest columns must be {OI_COLUMNS}, got {cols}")
    for col in OI_COLUMNS:
        if df[col].dtype != np.float64:
            raise SchemaError(f"Column {col!r} must be float64, got {df[col].dtype}")
    if len(df) > 0:
        if not np.all(np.isfinite(df["open_interest"].to_numpy())):
            raise SchemaError("open_interest contains NaN or Inf")
        if (df["open_interest"] < 0).any():
            raise SchemaError("open_interest must be non-negative")
    return df


def compute_dataframe_hash(df: pd.DataFrame) -> str:
    """Deterministic SHA-256 fingerprint over UTC epoch-ms index and rounded float columns."""
    h = hashlib.sha256()
    if len(df) == 0:
        h.update(b"EMPTY")
        return h.hexdigest()

    idx_ns = df.index.as_unit("ns").asi8
    ts_ms = idx_ns // 1_000_000
    cols = list(df.columns)
    h.update(("|".join(cols) + "\n").encode("utf-8"))
    values = df[cols].to_numpy(dtype=np.float64)
    for i in range(len(df)):
        vals_str = "|".join(f"{values[i, j]:.8f}" for j in range(len(cols)))
        h.update(f"{int(ts_ms[i])}|{vals_str}\n".encode("utf-8"))
    return h.hexdigest()


@dataclass
class MarketData:
    """Canonical OHLCV payload with strict constructor-time schema validation."""

    instrument: InstrumentSpec
    timeframe: Timeframe
    df: pd.DataFrame
    source: str
    fetched_at: dt.datetime = field(
        default_factory=lambda: dt.datetime.now(dt.timezone.utc)
    )
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.timeframe = Timeframe.parse(self.timeframe)
        validate_ohlcv(self.df)

    def __len__(self) -> int:
        return len(self.df)

    @property
    def symbol(self) -> str:
        return self.instrument.symbol

    @property
    def start(self) -> pd.Timestamp:
        return self.df.index[0]

    @property
    def end(self) -> pd.Timestamp:
        return self.df.index[-1]

    @property
    def is_proxy(self) -> bool:
        return self.instrument.is_proxy

    def sha256(self) -> str:
        return compute_dataframe_hash(self.df)

    def slice(
        self,
        start: "dt.datetime | pd.Timestamp | str | None" = None,
        end: "dt.datetime | pd.Timestamp | str | None" = None,
    ) -> "MarketData":
        sub = self.df
        if start is not None:
            s_ts = pd.Timestamp(start)
            if s_ts.tzinfo is None:
                s_ts = s_ts.tz_localize("UTC")
            sub = sub[sub.index >= s_ts]
        if end is not None:
            e_ts = pd.Timestamp(end)
            if e_ts.tzinfo is None:
                e_ts = e_ts.tz_localize("UTC")
            sub = sub[sub.index <= e_ts]
        return MarketData(
            instrument=self.instrument,
            timeframe=self.timeframe,
            df=sub.copy(),
            source=self.source,
            fetched_at=self.fetched_at,
            meta=dict(self.meta),
        )


@dataclass
class FundingData:
    """Canonical perpetual futures funding rate history."""

    instrument: InstrumentSpec
    df: pd.DataFrame
    source: str
    fetched_at: dt.datetime = field(
        default_factory=lambda: dt.datetime.now(dt.timezone.utc)
    )
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        validate_funding(self.df)

    def __len__(self) -> int:
        return len(self.df)

    def sha256(self) -> str:
        return compute_dataframe_hash(self.df)


@dataclass
class OpenInterestData:
    """Canonical perpetual futures open interest history."""

    instrument: InstrumentSpec
    timeframe: Timeframe
    df: pd.DataFrame
    source: str
    fetched_at: dt.datetime = field(
        default_factory=lambda: dt.datetime.now(dt.timezone.utc)
    )
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.timeframe = Timeframe.parse(self.timeframe)
        validate_open_interest(self.df)

    def __len__(self) -> int:
        return len(self.df)

    def sha256(self) -> str:
        return compute_dataframe_hash(self.df)
