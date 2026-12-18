"""Bybit v5 Public Market Data Adapter (Linear Perpetuals + Spot).

Supports:
* Perpetual & Spot OHLCV (`/v5/market/kline`, up to 1000 bars/page, backward pagination)
* Historical Funding Rates (`/v5/market/funding/history`, 200/page, multi-year history)
* Open Interest History (`/v5/market/open-interest`, 200/page, multi-year history — complements Binance's 30d limit!)
"""

from __future__ import annotations

import datetime as dt
import time

import httpx
import numpy as np
import pandas as pd

from ...domain.market_data import (
    INDEX_NAME,
    OHLCV_COLUMNS,
    FundingData,
    MarketData,
    MarketType,
    OpenInterestData,
    TIMEFRAMES,
    Timeframe,
)
from ..instruments import make_crypto_instrument
from .base import (
    AdapterError,
    AdapterHealth,
    MarketDataAdapter,
    NoDataReturned,
    TimeframeNotSupported,
    filter_closed_bars,
    http_get_json,
    to_utc_ms,
)

BYBIT_REST_URL = "https://api.bybit.com"

_INTERVAL_MAP: dict[str, str] = {
    "5m": "5",
    "15m": "15",
    "30m": "30",
    "1h": "60",
    "2h": "120",
    "4h": "240",
    "6h": "360",
    "12h": "720",
    "1d": "D",
    "1wk": "W",
}

_OI_INTERVAL_MAP: dict[str, str] = {
    "5m": "5min",
    "15m": "15min",
    "30m": "30min",
    "1h": "1h",
    "4h": "4h",
    "1d": "1d",
}


class BybitAdapter(MarketDataAdapter):
    """Public REST v5 adapter for Bybit Spot & Linear Perpetuals."""

    name: str = "bybit"
    vendor: str = "bybit"

    def __init__(
        self,
        *,
        base_url: str = BYBIT_REST_URL,
        timeout_s: float = 20.0,
        rate_limit_sleep_s: float = 0.10,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.rate_limit_sleep_s = rate_limit_sleep_s
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout_s)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def supported_timeframes(self) -> tuple[Timeframe, ...]:
        return tuple(TIMEFRAMES[k] for k in _INTERVAL_MAP if k in TIMEFRAMES)

    def health(self) -> AdapterHealth:
        t0 = time.perf_counter()
        try:
            payload = http_get_json(
                self._client,
                f"{self.base_url}/v5/market/time",
                max_retries=2,
                adapter_name=self.name,
            )
            if payload.get("retCode") != 0:
                return AdapterHealth(
                    name=self.name,
                    available=False,
                    detail=f"Bybit retCode={payload.get('retCode')}: {payload.get('retMsg')}",
                )
            lat = (time.perf_counter() - t0) * 1000.0
            return AdapterHealth(
                name=self.name,
                available=True,
                detail="Bybit v5 public API reachable",
                latency_ms=lat,
            )
        except AdapterError as exc:
            return AdapterHealth(name=self.name, available=False, detail=str(exc))

    def is_available(self) -> bool:
        return self.health().available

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
        tf = Timeframe.parse(timeframe)
        if tf.code not in _INTERVAL_MAP:
            raise TimeframeNotSupported(f"Bybit does not support timeframe {tf.code!r}")
        mtype = MarketType(market_type) if isinstance(market_type, str) else market_type
        inst = make_crypto_instrument(symbol, market_type=mtype)
        vendor_sym = inst.vendor_symbol(self.vendor)

        category = "linear" if mtype == MarketType.PERP else "spot"
        now = now_utc or dt.datetime.now(dt.timezone.utc)
        end_ms = to_utc_ms(end) if end is not None else to_utc_ms(now)
        assert end_ms is not None
        start_ms = to_utc_ms(start) if start is not None else to_utc_ms(now - dt.timedelta(days=365))
        assert start_ms is not None

        url = f"{self.base_url}/v5/market/kline"
        rows: list[tuple[int, float, float, float, float, float]] = []
        cursor_end = end_ms
        page_limit = 1000

        for _ in range(500):
            if cursor_end < start_ms:
                break
            params = {
                "category": category,
                "symbol": vendor_sym,
                "interval": _INTERVAL_MAP[tf.code],
                "start": start_ms,
                "end": cursor_end,
                "limit": page_limit,
            }
            payload = http_get_json(self._client, url, params=params, adapter_name=self.name)
            if payload.get("retCode") != 0:
                raise AdapterError(
                    f"Bybit kline error ({vendor_sym}): retCode={payload.get('retCode')} {payload.get('retMsg')}"
                )
            raw = (payload.get("result") or {}).get("list") or []
            if not raw:
                break

            oldest_ts = None
            for item in raw:
                ts = int(item[0])
                if oldest_ts is None or ts < oldest_ts:
                    oldest_ts = ts
                if start_ms <= ts <= end_ms:
                    rows.append(
                        (
                            ts,
                            float(item[1]),
                            float(item[2]),
                            float(item[3]),
                            float(item[4]),
                            float(item[5]),
                        )
                    )
            if oldest_ts is None or oldest_ts <= start_ms or len(raw) < page_limit:
                break
            next_end = oldest_ts - 1
            if next_end >= cursor_end:
                break
            cursor_end = next_end
            if self.rate_limit_sleep_s > 0:
                time.sleep(self.rate_limit_sleep_s)

        if not rows:
            raise NoDataReturned(
                f"Bybit returned 0 candles for {vendor_sym} ({category}) {tf.code}"
            )

        df = pd.DataFrame(rows, columns=[INDEX_NAME, *OHLCV_COLUMNS])
        df[INDEX_NAME] = pd.to_datetime(df[INDEX_NAME], unit="ms", utc=True)
        df = df.drop_duplicates(subset=[INDEX_NAME]).sort_values(INDEX_NAME).set_index(INDEX_NAME)
        for col in OHLCV_COLUMNS:
            df[col] = df[col].astype(np.float64)

        df = filter_closed_bars(df, tf, now_utc=now)
        if len(df) == 0:
            raise NoDataReturned(
                f"Bybit returned 0 closed candles for {vendor_sym} ({category}) {tf.code}"
            )

        return MarketData(
            instrument=inst,
            timeframe=tf,
            df=df,
            source=f"bybit:{mtype.value}:{vendor_sym}",
            meta={"endpoint": url, "category": category},
        )

    def fetch_funding(
        self,
        symbol: str,
        *,
        start: dt.date | dt.datetime | pd.Timestamp | str | None = None,
        end: dt.date | dt.datetime | pd.Timestamp | str | None = None,
    ) -> FundingData:
        inst = make_crypto_instrument(symbol, market_type=MarketType.PERP)
        vendor_sym = inst.vendor_symbol(self.vendor)

        now = dt.datetime.now(dt.timezone.utc)
        end_ms = to_utc_ms(end) if end is not None else to_utc_ms(now)
        assert end_ms is not None
        start_ms = to_utc_ms(start) if start is not None else to_utc_ms(now - dt.timedelta(days=365))
        assert start_ms is not None

        url = f"{self.base_url}/v5/market/funding/history"
        rows: list[tuple[int, float]] = []
        cursor_end = end_ms
        page_limit = 200

        for _ in range(500):
            if cursor_end < start_ms:
                break
            params = {
                "category": "linear",
                "symbol": vendor_sym,
                "endTime": cursor_end,
                "limit": page_limit,
            }
            payload = http_get_json(self._client, url, params=params, adapter_name=self.name)
            if payload.get("retCode") != 0:
                raise AdapterError(
                    f"Bybit funding error ({vendor_sym}): retCode={payload.get('retCode')} {payload.get('retMsg')}"
                )
            raw = (payload.get("result") or {}).get("list") or []
            if not raw:
                break

            oldest_ts = None
            for item in raw:
                ts = int(item["fundingRateTimestamp"])
                if oldest_ts is None or ts < oldest_ts:
                    oldest_ts = ts
                if start_ms <= ts <= end_ms:
                    rows.append((ts, float(item["fundingRate"])))
            if oldest_ts is None or oldest_ts <= start_ms or len(raw) < page_limit:
                break
            next_end = oldest_ts - 1
            if next_end >= cursor_end:
                break
            cursor_end = next_end
            if self.rate_limit_sleep_s > 0:
                time.sleep(self.rate_limit_sleep_s)

        if not rows:
            raise NoDataReturned(f"Bybit returned 0 funding records for {vendor_sym}")

        df = pd.DataFrame(rows, columns=[INDEX_NAME, "funding_rate"])
        df[INDEX_NAME] = pd.to_datetime(df[INDEX_NAME], unit="ms", utc=True)
        df = df.drop_duplicates(subset=[INDEX_NAME]).sort_values(INDEX_NAME).set_index(INDEX_NAME)
        df["funding_rate"] = df["funding_rate"].astype(np.float64)

        return FundingData(
            instrument=inst,
            df=df,
            source=f"bybit:perp:{vendor_sym}",
            meta={"endpoint": url},
        )

    def fetch_open_interest(
        self,
        symbol: str,
        timeframe: Timeframe | str = "4h",
        *,
        start: dt.date | dt.datetime | pd.Timestamp | str | None = None,
        end: dt.date | dt.datetime | pd.Timestamp | str | None = None,
    ) -> OpenInterestData:
        tf = Timeframe.parse(timeframe)
        if tf.code not in _OI_INTERVAL_MAP:
            raise TimeframeNotSupported(f"Bybit OI does not support timeframe {tf.code!r}")
        inst = make_crypto_instrument(symbol, market_type=MarketType.PERP)
        vendor_sym = inst.vendor_symbol(self.vendor)

        now = dt.datetime.now(dt.timezone.utc)
        end_ms = to_utc_ms(end) if end is not None else to_utc_ms(now)
        assert end_ms is not None
        start_ms = to_utc_ms(start) if start is not None else to_utc_ms(now - dt.timedelta(days=365))
        assert start_ms is not None

        url = f"{self.base_url}/v5/market/open-interest"
        rows: list[tuple[int, float, float]] = []
        cursor: str | None = None
        page_limit = 200

        for _ in range(400):
            params: dict[str, object] = {
                "category": "linear",
                "symbol": vendor_sym,
                "intervalTime": _OI_INTERVAL_MAP[tf.code],
                "startTime": start_ms,
                "endTime": end_ms,
                "limit": page_limit,
            }
            if cursor:
                params["cursor"] = cursor
            payload = http_get_json(self._client, url, params=params, adapter_name=self.name)
            if payload.get("retCode") != 0:
                raise AdapterError(
                    f"Bybit OI error ({vendor_sym}): retCode={payload.get('retCode')} {payload.get('retMsg')}"
                )
            res = payload.get("result") or {}
            raw = res.get("list") or []
            if not raw:
                break

            oldest_ts = None
            for item in raw:
                ts = int(item["timestamp"])
                if oldest_ts is None or ts < oldest_ts:
                    oldest_ts = ts
                if start_ms <= ts <= end_ms:
                    rows.append((ts, float(item["openInterest"]), float("nan")))

            next_cursor = res.get("nextPageCursor") or ""
            if not next_cursor or (oldest_ts is not None and oldest_ts <= start_ms):
                break
            cursor = next_cursor
            if self.rate_limit_sleep_s > 0:
                time.sleep(self.rate_limit_sleep_s)

        if not rows:
            raise NoDataReturned(f"Bybit returned 0 OI records for {vendor_sym} {tf.code}")

        df = pd.DataFrame(rows, columns=[INDEX_NAME, "open_interest", "open_interest_value"])
        df[INDEX_NAME] = pd.to_datetime(df[INDEX_NAME], unit="ms", utc=True)
        df = df.drop_duplicates(subset=[INDEX_NAME]).sort_values(INDEX_NAME).set_index(INDEX_NAME)
        df["open_interest"] = df["open_interest"].astype(np.float64)
        df["open_interest_value"] = df["open_interest_value"].astype(np.float64)

        return OpenInterestData(
            instrument=inst,
            timeframe=tf,
            df=df,
            source=f"bybit:perp:{vendor_sym}",
            meta={"endpoint": url},
        )
