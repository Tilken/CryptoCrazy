"""Binance Public Market Data Adapter (USDT-M Perpetuals + Spot).

Supports:
* Perpetual OHLCV (`fapi.binance.com/fapi/v1/klines`, up to 1500 bars/page)
* Spot OHLCV (`api.binance.com/api/v3/klines` with `data-api.binance.vision` fallback, 1000 bars/page)
* Historical Funding Rates (`fapi.binance.com/fapi/v1/fundingRate`, up to 1000/page)
* Open Interest History (`fapi.binance.com/futures/data/openInterestHist`, ~30d rolling on Binance public API)

All timestamps are left-labeled UTC DatetimeIndex and strictly closed bars only.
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
    AdapterUnavailable,
    MarketDataAdapter,
    NoDataReturned,
    TimeframeNotSupported,
    filter_closed_bars,
    http_get_json,
    to_utc_ms,
)

BINANCE_FAPI_URL = "https://fapi.binance.com"
BINANCE_SPOT_URL = "https://api.binance.com"
BINANCE_SPOT_DATA_URL = "https://data-api.binance.vision"

_INTERVAL_MAP: dict[str, str] = {
    "5m": "5m",
    "15m": "15m",
    "30m": "30m",
    "1h": "1h",
    "2h": "2h",
    "4h": "4h",
    "6h": "6h",
    "8h": "8h",
    "12h": "12h",
    "1d": "1d",
    "1wk": "1w",
}

_OI_PERIOD_MAP: dict[str, str] = {
    "5m": "5m",
    "15m": "15m",
    "30m": "30m",
    "1h": "1h",
    "2h": "2h",
    "4h": "4h",
    "6h": "6h",
    "12h": "12h",
    "1d": "1d",
}


class BinanceAdapter(MarketDataAdapter):
    """Public REST adapter for Binance Spot & USDT-M Futures."""

    name: str = "binance"
    vendor: str = "binance"

    def __init__(
        self,
        *,
        fapi_url: str = BINANCE_FAPI_URL,
        spot_url: str = BINANCE_SPOT_DATA_URL,
        spot_fallback_url: str = BINANCE_SPOT_URL,
        timeout_s: float = 20.0,
        rate_limit_sleep_s: float = 0.08,
        client: httpx.Client | None = None,
    ) -> None:
        self.fapi_url = fapi_url.rstrip("/")
        self.spot_url = spot_url.rstrip("/")
        self.spot_fallback_url = spot_fallback_url.rstrip("/")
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
            http_get_json(
                self._client,
                f"{self.fapi_url}/fapi/v1/ping",
                max_retries=2,
                adapter_name=self.name,
            )
            lat = (time.perf_counter() - t0) * 1000.0
            return AdapterHealth(
                name=self.name,
                available=True,
                detail="USDT-M Futures public API reachable",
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
            raise TimeframeNotSupported(f"Binance does not support timeframe {tf.code!r}")
        mtype = MarketType(market_type) if isinstance(market_type, str) else market_type
        inst = make_crypto_instrument(symbol, market_type=mtype)
        vendor_sym = inst.vendor_symbol(self.vendor)

        now = now_utc or dt.datetime.now(dt.timezone.utc)
        end_ms = to_utc_ms(end) if end is not None else to_utc_ms(now)
        assert end_ms is not None
        if start is not None:
            start_ms = to_utc_ms(start)
        else:
            default_start = now - dt.timedelta(days=365)
            start_ms = to_utc_ms(default_start)
        assert start_ms is not None

        if mtype == MarketType.PERP:
            urls = [f"{self.fapi_url}/fapi/v1/klines"]
            page_limit = 1500
        elif mtype == MarketType.SPOT:
            urls = [f"{self.spot_url}/api/v3/klines", f"{self.spot_fallback_url}/api/v3/klines"]
            page_limit = 1000
        else:
            raise AdapterError(f"BinanceAdapter only supports perp/spot, got {mtype}")

        rows: list[tuple[int, float, float, float, float, float]] = []
        cursor = start_ms
        step_ms = tf.seconds * 1000 if tf.seconds > 0 else 7 * 86_400_000
        active_url = urls[0]

        for _ in range(500):
            if cursor > end_ms:
                break
            params = {
                "symbol": vendor_sym,
                "interval": _INTERVAL_MAP[tf.code],
                "startTime": cursor,
                "endTime": end_ms,
                "limit": page_limit,
            }
            try:
                raw = http_get_json(self._client, active_url, params=params, adapter_name=self.name)
            except AdapterUnavailable:
                if len(urls) > 1 and active_url == urls[0]:
                    active_url = urls[1]
                    raw = http_get_json(self._client, active_url, params=params, adapter_name=self.name)
                else:
                    raise

            if not raw:
                break
            for item in raw:
                ts = int(item[0])
                if ts > end_ms:
                    continue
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
            last_ts = int(raw[-1][0])
            if len(raw) < page_limit or last_ts >= end_ms:
                break
            next_cursor = last_ts + step_ms
            if next_cursor <= cursor:
                break
            cursor = next_cursor
            if self.rate_limit_sleep_s > 0:
                time.sleep(self.rate_limit_sleep_s)

        if not rows:
            raise NoDataReturned(
                f"Binance returned 0 candles for {vendor_sym} ({mtype.value}) {tf.code}"
            )

        df = pd.DataFrame(rows, columns=[INDEX_NAME, *OHLCV_COLUMNS])
        df[INDEX_NAME] = pd.to_datetime(df[INDEX_NAME], unit="ms", utc=True)
        df = df.drop_duplicates(subset=[INDEX_NAME]).sort_values(INDEX_NAME).set_index(INDEX_NAME)
        for col in OHLCV_COLUMNS:
            df[col] = df[col].astype(np.float64)

        df = filter_closed_bars(df, tf, now_utc=now)
        if len(df) == 0:
            raise NoDataReturned(
                f"Binance returned 0 closed candles for {vendor_sym} ({mtype.value}) {tf.code}"
            )

        return MarketData(
            instrument=inst,
            timeframe=tf,
            df=df,
            source=f"binance:{mtype.value}:{vendor_sym}",
            meta={"endpoint": active_url},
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

        url = f"{self.fapi_url}/fapi/v1/fundingRate"
        rows: list[tuple[int, float]] = []
        cursor = start_ms
        page_limit = 1000

        for _ in range(300):
            if cursor > end_ms:
                break
            params = {
                "symbol": vendor_sym,
                "startTime": cursor,
                "endTime": end_ms,
                "limit": page_limit,
            }
            raw = http_get_json(self._client, url, params=params, adapter_name=self.name)
            if not raw:
                break
            for item in raw:
                ts = int(item["fundingTime"])
                if ts > end_ms:
                    continue
                rows.append((ts, float(item["fundingRate"])))
            last_ts = int(raw[-1]["fundingTime"])
            if len(raw) < page_limit or last_ts >= end_ms:
                break
            next_cursor = last_ts + 1
            if next_cursor <= cursor:
                break
            cursor = next_cursor
            if self.rate_limit_sleep_s > 0:
                time.sleep(self.rate_limit_sleep_s)

        if not rows:
            raise NoDataReturned(f"Binance returned 0 funding records for {vendor_sym}")

        df = pd.DataFrame(rows, columns=[INDEX_NAME, "funding_rate"])
        df[INDEX_NAME] = pd.to_datetime(df[INDEX_NAME], unit="ms", utc=True)
        # Round sub-second drift occasionally present in Binance fundingTime (e.g. :00.001)
        df[INDEX_NAME] = df[INDEX_NAME].dt.round("min")
        df = df.drop_duplicates(subset=[INDEX_NAME]).sort_values(INDEX_NAME).set_index(INDEX_NAME)
        df["funding_rate"] = df["funding_rate"].astype(np.float64)

        return FundingData(
            instrument=inst,
            df=df,
            source=f"binance:perp:{vendor_sym}",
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
        if tf.code not in _OI_PERIOD_MAP:
            raise TimeframeNotSupported(f"Binance OI does not support timeframe {tf.code!r}")
        inst = make_crypto_instrument(symbol, market_type=MarketType.PERP)
        vendor_sym = inst.vendor_symbol(self.vendor)

        now = dt.datetime.now(dt.timezone.utc)
        # Binance public openInterestHist retains ~30 days
        earliest_allowed = now - dt.timedelta(days=29, hours=23)
        end_ms = to_utc_ms(end) if end is not None else to_utc_ms(now)
        assert end_ms is not None
        req_start_ms = to_utc_ms(start) if start is not None else to_utc_ms(earliest_allowed)
        assert req_start_ms is not None
        cursor = max(req_start_ms, to_utc_ms(earliest_allowed) or req_start_ms)

        url = f"{self.fapi_url}/futures/data/openInterestHist"
        rows: list[tuple[int, float, float]] = []
        page_limit = 500
        step_ms = tf.seconds * 1000

        for _ in range(100):
            if cursor > end_ms:
                break
            params = {
                "symbol": vendor_sym,
                "period": _OI_PERIOD_MAP[tf.code],
                "startTime": cursor,
                "endTime": end_ms,
                "limit": page_limit,
            }
            raw = http_get_json(self._client, url, params=params, adapter_name=self.name)
            if not raw:
                break
            for item in raw:
                ts = int(item["timestamp"])
                if ts > end_ms:
                    continue
                rows.append(
                    (
                        ts,
                        float(item["sumOpenInterest"]),
                        float(item.get("sumOpenInterestValue", np.nan)),
                    )
                )
            last_ts = int(raw[-1]["timestamp"])
            if len(raw) < page_limit or last_ts >= end_ms:
                break
            cursor = last_ts + step_ms
            if self.rate_limit_sleep_s > 0:
                time.sleep(self.rate_limit_sleep_s)

        if not rows:
            raise NoDataReturned(f"Binance returned 0 OI records for {vendor_sym} {tf.code}")

        df = pd.DataFrame(rows, columns=[INDEX_NAME, "open_interest", "open_interest_value"])
        df[INDEX_NAME] = pd.to_datetime(df[INDEX_NAME], unit="ms", utc=True)
        df = df.drop_duplicates(subset=[INDEX_NAME]).sort_values(INDEX_NAME).set_index(INDEX_NAME)
        df["open_interest"] = df["open_interest"].astype(np.float64)
        df["open_interest_value"] = df["open_interest_value"].astype(np.float64)

        return OpenInterestData(
            instrument=inst,
            timeframe=tf,
            df=df,
            source=f"binance:perp:{vendor_sym}",
            meta={"endpoint": url, "note": "Binance public OI history is rolling ~30d"},
        )
