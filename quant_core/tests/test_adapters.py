"""Offline mocked HTTP tests for BinanceAdapter, BybitAdapter, and AdapterChain."""

from __future__ import annotations

import datetime as dt

import httpx
import pandas as pd
import pytest

from quant_core.data.adapters import (
    AdapterChain,
    AdapterUnavailable,
    BinanceAdapter,
    BybitAdapter,
)
from quant_core.domain import MarketType


def _ms(iso: str) -> int:
    return int(pd.Timestamp(iso, tz="UTC").value // 1_000_000)


def test_binance_ohlcv_pagination_and_unclosed_bar_filtering():
    t0 = _ms("2026-01-01T00:00:00Z")
    step = 4 * 3600 * 1000
    now = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.timezone.utc)
    # Bar 0 (00:00-04:00 closed), Bar 1 (04:00-08:00 closed), Bar 2 (08:00-12:00 UNCLOSED at 10:00!)
    payload = [
        [t0, "100", "105", "99", "104", "1000", t0 + step - 1],
        [t0 + step, "104", "108", "103", "107", "1200", t0 + 2 * step - 1],
        [t0 + 2 * step, "107", "109", "106", "108", "400", t0 + 3 * step - 1],
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/fapi/v1/klines":
            return httpx.Response(200, json=payload)
        if request.url.path == "/fapi/v1/fundingRate":
            return httpx.Response(
                200,
                json=[
                    {"symbol": "BTCUSDT", "fundingRate": "0.0001", "fundingTime": t0 + 1},
                    {"symbol": "BTCUSDT", "fundingRate": "0.00015", "fundingTime": t0 + 2 * step},
                ],
            )
        return httpx.Response(200, json={})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    adapter = BinanceAdapter(client=client, rate_limit_sleep_s=0.0)
    md = adapter.fetch_ohlcv(
        "BTC",
        "4h",
        market_type=MarketType.PERP,
        start="2026-01-01T00:00:00Z",
        end="2026-01-01T12:00:00Z",
        now_utc=now,
    )
    # Unclosed bar at 08:00 must be filtered out!
    assert len(md) == 2
    assert md.df.index[-1] == pd.Timestamp("2026-01-01T04:00:00Z")
    assert md.source == "binance:perp:BTCUSDT"

    fd = adapter.fetch_funding("BTC", start="2026-01-01T00:00:00Z", end="2026-01-02T00:00:00Z")
    assert len(fd) == 2
    # Sub-second jitter (+1ms) rounded cleanly to exact minute
    assert fd.df.index[0] == pd.Timestamp("2026-01-01T00:00:00Z")


def test_bybit_ohlcv_reverses_newest_first_and_filters_unclosed():
    t0 = _ms("2026-01-01T00:00:00Z")
    step = 4 * 3600 * 1000
    now = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.timezone.utc)
    # Bybit returns newest-first!
    raw_list = [
        [str(t0 + 2 * step), "107", "109", "106", "108", "400", "43000"],  # unclosed at 10:00
        [str(t0 + step), "104", "108", "103", "107", "1200", "128000"],
        [str(t0), "100", "105", "99", "104", "1000", "104000"],
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v5/market/kline":
            return httpx.Response(200, json={"retCode": 0, "result": {"list": raw_list}})
        if request.url.path == "/v5/market/open-interest":
            return httpx.Response(
                200,
                json={
                    "retCode": 0,
                    "result": {
                        "list": [
                            {"openInterest": "12345.6", "timestamp": str(t0 + step)},
                            {"openInterest": "12000.0", "timestamp": str(t0)},
                        ],
                        "nextPageCursor": "",
                    },
                },
            )
        return httpx.Response(200, json={"retCode": 0, "result": {}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    adapter = BybitAdapter(client=client, rate_limit_sleep_s=0.0)
    md = adapter.fetch_ohlcv(
        "BTC",
        "4h",
        market_type=MarketType.PERP,
        start="2026-01-01T00:00:00Z",
        end="2026-01-01T12:00:00Z",
        now_utc=now,
    )
    assert len(md) == 2
    assert md.df.index.is_monotonic_increasing
    assert md.df.index[0] == pd.Timestamp("2026-01-01T00:00:00Z")
    assert md.df.index[-1] == pd.Timestamp("2026-01-01T04:00:00Z")

    oi = adapter.fetch_open_interest("BTC", "4h", start="2026-01-01T00:00:00Z", end="2026-01-01T12:00:00Z")
    assert len(oi) == 2
    assert oi.df["open_interest"].iloc[0] == pytest.approx(12000.0)


def test_adapter_chain_falls_back_on_451_geoblock():
    t0 = _ms("2026-01-01T00:00:00Z")
    now = dt.datetime(2026, 1, 2, 0, 0, tzinfo=dt.timezone.utc)

    def blocked_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(451, text="Service unavailable from restricted location")

    def ok_bybit_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "retCode": 0,
                "result": {"list": [[str(t0), "100", "102", "99", "101", "500", "50000"]]},
            },
        )

    b_blocked = BinanceAdapter(client=httpx.Client(transport=httpx.MockTransport(blocked_handler)), rate_limit_sleep_s=0.0)
    bybit_ok = BybitAdapter(client=httpx.Client(transport=httpx.MockTransport(ok_bybit_handler)), rate_limit_sleep_s=0.0)

    with pytest.raises(AdapterUnavailable):
        b_blocked.fetch_ohlcv("BTC", "4h", start="2026-01-01", end="2026-01-02", now_utc=now)

    chain = AdapterChain([b_blocked, bybit_ok])
    md = chain.fetch_ohlcv("BTC", "4h", start="2026-01-01", end="2026-01-02", now_utc=now)
    assert md.meta["resolved_by"] == "bybit"
    assert len(md) == 1
