"""Exchange-agnostic and market-agnostic data adapter contract.

Mirrors the B3Base MarketDataAdapter design so Phase 1 Crypto adapters
(Binance, Bybit) and Phase 2 B3 adapters (Yahoo/MT5 via B3Base) plug into the
exact same DataStore, Quality Audit, and Validation Engine.
"""

from __future__ import annotations

import abc
import datetime as dt
import time
from dataclasses import dataclass, field
from typing import Any, Sequence

import httpx
import pandas as pd

from ...domain.market_data import (
    FundingData,
    InstrumentSpec,
    MarketData,
    MarketType,
    OpenInterestData,
    Timeframe,
)


class AdapterError(RuntimeError):
    """Base error for all market data adapters."""


class AdapterUnavailable(AdapterError):
    """Source is unreachable, geo-blocked, or missing credentials/dependencies."""


class SymbolNotSupported(AdapterError):
    """Requested symbol is not listed or not supported on this adapter."""


class TimeframeNotSupported(AdapterError):
    """Requested timeframe is not supported by this adapter."""


class NoDataReturned(AdapterError):
    """Source succeeded but returned zero closed records for the requested window."""


@dataclass(frozen=True)
class AdapterHealth:
    name: str
    available: bool
    detail: str = ""
    latency_ms: float | None = None
    requirements: Sequence[str] = field(default_factory=tuple)

    def __str__(self) -> str:
        tag = "OK" if self.available else "UNAVAILABLE"
        lat = f" ({self.latency_ms:.0f}ms)" if self.latency_ms is not None else ""
        return f"[{tag}] {self.name}{lat}: {self.detail}"


def to_utc_ms(value: dt.date | dt.datetime | pd.Timestamp | str | int | None) -> int | None:
    """Convert date/datetime/Timestamp/ISO-string/epoch-ms to UTC epoch milliseconds."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, dt.date) and not isinstance(value, dt.datetime):
        ts = pd.Timestamp(dt.datetime(value.year, value.month, value.day, tzinfo=dt.timezone.utc))
    else:
        ts = pd.Timestamp(value)
        if ts.tzinfo is None:
            ts = ts.tz_localize("UTC")
        else:
            ts = ts.tz_convert("UTC")
    return int(ts.value // 1_000_000)


def filter_closed_bars(
    df: pd.DataFrame,
    timeframe: Timeframe,
    *,
    now_utc: dt.datetime | None = None,
) -> pd.DataFrame:
    """Drop any currently forming (unclosed) candle so persisted data is immutable."""
    if len(df) == 0 or timeframe.seconds <= 0:
        return df
    now = pd.Timestamp(now_utc or dt.datetime.now(dt.timezone.utc))
    if now.tzinfo is None:
        now = now.tz_localize("UTC")
    else:
        now = now.tz_convert("UTC")
    bar_delta = pd.Timedelta(seconds=timeframe.seconds)
    closed_mask = (df.index + bar_delta) <= now
    return df.loc[closed_mask].copy()


def http_get_json(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    max_retries: int = 4,
    backoff_base_s: float = 0.6,
    adapter_name: str = "http",
) -> Any:
    """Resilient synchronous GET JSON with 429/5xx retry and explicit geo-block detection."""
    last_exc: Exception | None = None
    for attempt in range(max_retries):
        try:
            resp = client.get(url, params=params)
        except httpx.HTTPError as exc:
            last_exc = exc
            if attempt + 1 < max_retries:
                time.sleep(backoff_base_s * (2**attempt))
                continue
            raise AdapterUnavailable(
                f"{adapter_name}: network error fetching {url}: {exc}"
            ) from exc

        if resp.status_code == 451:
            raise AdapterUnavailable(
                f"{adapter_name}: HTTP 451 (region/geo restricted) on {url}"
            )
        if resp.status_code in (418, 429) or 500 <= resp.status_code < 600:
            retry_after = resp.headers.get("Retry-After")
            wait_s = float(retry_after) if (retry_after and retry_after.isdigit()) else backoff_base_s * (2**attempt)
            if attempt + 1 < max_retries:
                time.sleep(min(wait_s, 15.0))
                continue
            raise AdapterUnavailable(
                f"{adapter_name}: HTTP {resp.status_code} after {max_retries} retries on {url}"
            )
        if resp.status_code >= 400:
            raise AdapterError(
                f"{adapter_name}: HTTP {resp.status_code} on {url}: {resp.text[:250]}"
            )
        return resp.json()

    raise AdapterUnavailable(f"{adapter_name}: failed fetching {url}: {last_exc}")


class MarketDataAdapter(abc.ABC):
    """Canonical data source interface (Crypto exchanges now, B3Base in Phase 2)."""

    name: str = "base"
    vendor: str = "base"

    @abc.abstractmethod
    def is_available(self) -> bool:
        """Safe check that never raises."""

    @abc.abstractmethod
    def health(self) -> AdapterHealth:
        """Diagnostic health status."""

    @abc.abstractmethod
    def supported_timeframes(self) -> tuple[Timeframe, ...]:
        ...

    @abc.abstractmethod
    def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: Timeframe | str = "4h",
        *,
        market_type: MarketType | str = MarketType.PERP,
        start: dt.date | dt.datetime | pd.Timestamp | str | None = None,
        end: dt.date | dt.datetime | pd.Timestamp | str | None = None,
        now_utc: dt.datetime | None = None,
    ) -> MarketData:
        """Fetch strictly closed OHLCV bars in canonical UTC MarketData format."""

    def fetch_funding(
        self,
        symbol: str,
        *,
        start: dt.date | dt.datetime | pd.Timestamp | str | None = None,
        end: dt.date | dt.datetime | pd.Timestamp | str | None = None,
    ) -> FundingData:
        raise NotImplementedError(f"{self.name} does not support perpetual funding history")

    def fetch_open_interest(
        self,
        symbol: str,
        timeframe: Timeframe | str = "4h",
        *,
        start: dt.date | dt.datetime | pd.Timestamp | str | None = None,
        end: dt.date | dt.datetime | pd.Timestamp | str | None = None,
    ) -> OpenInterestData:
        raise NotImplementedError(f"{self.name} does not support open interest history")

    def close(self) -> None:
        """Release underlying HTTP/network connections if any."""


class AdapterChain(MarketDataAdapter):
    """Tries multiple adapters in priority order with transparent fallback."""

    name: str = "chain"
    vendor: str = "chain"

    def __init__(self, adapters: Sequence[MarketDataAdapter]) -> None:
        if not adapters:
            raise ValueError("AdapterChain requires at least one adapter")
        self.adapters = tuple(adapters)

    def is_available(self) -> bool:
        return any(a.is_available() for a in self.adapters)

    def health(self) -> AdapterHealth:
        checks = [a.health() for a in self.adapters]
        ok = [c.name for c in checks if c.available]
        detail = "; ".join(str(c) for c in checks)
        return AdapterHealth(name=self.name, available=bool(ok), detail=detail)

    def supported_timeframes(self) -> tuple[Timeframe, ...]:
        seen: dict[str, Timeframe] = {}
        for a in self.adapters:
            for tf in a.supported_timeframes():
                seen.setdefault(tf.code, tf)
        return tuple(seen.values())

    def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: Timeframe | str = "4h",
        *,
        market_type: MarketType | str = MarketType.PERP,
        start: dt.date | dt.datetime | pd.Timestamp | str | None = None,
        end: dt.date | dt.datetime | pd.Timestamp | str | None = None,
        now_utc: dt.datetime | None = None,
    ) -> MarketData:
        errors: list[str] = []
        for adapter in self.adapters:
            try:
                data = adapter.fetch_ohlcv(
                    symbol,
                    timeframe,
                    market_type=market_type,
                    start=start,
                    end=end,
                    now_utc=now_utc,
                )
                data.meta["resolved_by"] = adapter.name
                return data
            except (AdapterUnavailable, NoDataReturned, SymbolNotSupported, TimeframeNotSupported) as exc:
                errors.append(f"{adapter.name}: {exc}")
        raise AdapterUnavailable(
            f"All adapters failed fetch_ohlcv({symbol}, {timeframe}, {market_type}): "
            + " | ".join(errors)
        )

    def fetch_funding(
        self,
        symbol: str,
        *,
        start: dt.date | dt.datetime | pd.Timestamp | str | None = None,
        end: dt.date | dt.datetime | pd.Timestamp | str | None = None,
    ) -> FundingData:
        errors: list[str] = []
        for adapter in self.adapters:
            try:
                data = adapter.fetch_funding(symbol, start=start, end=end)
                data.meta["resolved_by"] = adapter.name
                return data
            except (NotImplementedError, AdapterUnavailable, NoDataReturned, SymbolNotSupported) as exc:
                errors.append(f"{adapter.name}: {exc}")
        raise AdapterUnavailable(
            f"All adapters failed fetch_funding({symbol}): " + " | ".join(errors)
        )

    def fetch_open_interest(
        self,
        symbol: str,
        timeframe: Timeframe | str = "4h",
        *,
        start: dt.date | dt.datetime | pd.Timestamp | str | None = None,
        end: dt.date | dt.datetime | pd.Timestamp | str | None = None,
    ) -> OpenInterestData:
        errors: list[str] = []
        for adapter in self.adapters:
            try:
                data = adapter.fetch_open_interest(symbol, timeframe, start=start, end=end)
                data.meta["resolved_by"] = adapter.name
                return data
            except (
                NotImplementedError,
                AdapterUnavailable,
                NoDataReturned,
                SymbolNotSupported,
                TimeframeNotSupported,
            ) as exc:
                errors.append(f"{adapter.name}: {exc}")
        raise AdapterUnavailable(
            f"All adapters failed fetch_open_interest({symbol}, {timeframe}): "
            + " | ".join(errors)
        )

    def close(self) -> None:
        for adapter in self.adapters:
            adapter.close()
