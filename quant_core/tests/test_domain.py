"""Offline unit tests for quant_core.domain contracts."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from quant_core.domain import (
    ContextAdjustment,
    Crypto24x7Calendar,
    CryptoCostModel,
    ExecutionLiquidity,
    MarketData,
    MarketType,
    NoOpContextOverlay,
    SchemaError,
    Timeframe,
    compute_dataframe_hash,
)
from quant_core.data.instruments import make_crypto_instrument, normalize_base_symbol


def _sample_ohlcv(n: int = 10, freq: str = "4h") -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=n, freq=freq, tz="UTC", name="timestamp")
    close = np.linspace(100.0, 110.0, n, dtype=np.float64)
    return pd.DataFrame(
        {
            "open": close - 0.5,
            "high": close + 1.0,
            "low": close - 1.0,
            "close": close,
            "volume": np.full(n, 500.0, dtype=np.float64),
        },
        index=idx,
    )


def test_timeframe_parsing_and_annualization():
    tf = Timeframe.parse("4H")
    assert tf.code == "4h"
    assert tf.seconds == 14_400
    assert tf.bars_per_year(365.0) == pytest.approx(2190.0)
    assert Timeframe.parse("daily").code == "1d"
    with pytest.raises(ValueError):
        Timeframe.parse("7m")


def test_instrument_normalization():
    assert normalize_base_symbol("btcusdt") == "BTC"
    assert normalize_base_symbol("ETH/USDT") == "ETH"
    assert normalize_base_symbol("SOL-USDT") == "SOL"
    inst = make_crypto_instrument("btc", MarketType.PERP)
    assert inst.canonical_id == "BTC:perp"
    assert inst.vendor_symbol("binance") == "BTCUSDT"
    assert inst.vendor_symbol("bybit") == "BTCUSDT"


def test_market_data_schema_invariants():
    inst = make_crypto_instrument("BTC", MarketType.PERP)
    df = _sample_ohlcv()
    md = MarketData(instrument=inst, timeframe="4h", df=df, source="binance:perp:BTCUSDT")
    assert len(md) == 10
    assert md.sha256() == compute_dataframe_hash(df)

    # tz-naive fails
    bad_tz = df.copy()
    bad_tz.index = bad_tz.index.tz_localize(None)
    with pytest.raises(SchemaError, match="tz-aware"):
        MarketData(instrument=inst, timeframe="4h", df=bad_tz, source="test")

    # high < close fails
    bad_hl = df.copy()
    bad_hl.iloc[2, bad_hl.columns.get_loc("high")] = bad_hl.iloc[2]["close"] - 2.0
    with pytest.raises(SchemaError, match="high < max"):
        MarketData(instrument=inst, timeframe="4h", df=bad_hl, source="test")

    # duplicates fail
    bad_dup = pd.concat([df, df.iloc[[0]]])
    with pytest.raises(SchemaError, match="duplicate"):
        MarketData(instrument=inst, timeframe="4h", df=bad_dup, source="test")

    # NaN fails
    bad_nan = df.copy()
    bad_nan.iloc[1, 0] = np.nan
    with pytest.raises(SchemaError, match="NaN"):
        MarketData(instrument=inst, timeframe="4h", df=bad_nan, source="test")


def test_calendar_missing_bars():
    cal = Crypto24x7Calendar()
    df = _sample_ohlcv(n=6, freq="4h")
    assert len(cal.missing_bars(df.index, "4h")) == 0
    gapped = df.drop(df.index[2:4])
    missing = cal.missing_bars(gapped.index, "4h")
    assert list(missing) == list(df.index[2:4])


def test_cost_model_maker_taker_stress_and_funding():
    cm = CryptoCostModel(maker_fee=0.0002, taker_fee=0.00055, base_slippage=0.0003, vol_slippage_mult=0.1)
    maker = cm.one_way_cost(liquidity=ExecutionLiquidity.MAKER, bar_volatility=0.02)
    taker = cm.one_way_cost(liquidity=ExecutionLiquidity.TAKER, bar_volatility=0.02)
    stressed = cm.one_way_cost(liquidity=ExecutionLiquidity.TAKER, bar_volatility=0.02, stress_multiplier=1.5)

    assert maker.total_one_way == pytest.approx(0.0002)
    assert taker.slippage_rate == pytest.approx(0.0003 + 0.002)
    assert stressed.total_one_way == pytest.approx(taker.total_one_way * 1.5)
    # Long pays positive funding (+cost), short receives (-cost)
    assert cm.funding_cashflow_rate(+1.0, 0.0001) == pytest.approx(+0.0001)
    assert cm.funding_cashflow_rate(-1.0, 0.0001) == pytest.approx(-0.0001)


def test_context_overlay_strictly_veto_or_reduce():
    adj = ContextAdjustment(exposure_multiplier=0.5, vetoed_symbols=frozenset({"SOL"}), reason="depeg_alert")
    out = adj.apply({"BTC": 0.4, "SOL": 0.3, "ETH": -0.2})
    assert out == {"BTC": pytest.approx(0.2), "SOL": 0.0, "ETH": pytest.approx(-0.1)}

    # Cannot amplify exposure > 1.0 or invert sign < 0.0
    with pytest.raises(ValueError):
        ContextAdjustment(exposure_multiplier=1.2)
    with pytest.raises(ValueError):
        ContextAdjustment(exposure_multiplier=-0.5)

    # Expired adjustment fails safe to pass-through
    past = dt.datetime(2025, 1, 1, tzinfo=dt.timezone.utc)
    expired = ContextAdjustment(exposure_multiplier=0.0, expires_at_utc=past)
    assert expired.apply({"BTC": 0.4}, now_utc=dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)) == {"BTC": 0.4}

    noop = NoOpContextOverlay().evaluate(dt.datetime.now(dt.timezone.utc))
    assert noop.exposure_multiplier == 1.0
