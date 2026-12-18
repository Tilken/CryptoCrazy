"""Offline unit tests for data quality auditing and cross-exchange reconciliation."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from quant_core.data.instruments import make_crypto_instrument
from quant_core.data.quality import (
    audit_funding,
    audit_ohlcv,
    cross_validate_funding,
    cross_validate_ohlcv,
)
from quant_core.domain import FundingData, MarketData, MarketType


def _mk_ohlcv(n: int = 50, shift_pct: float = 0.0, drop_slice: slice | None = None) -> MarketData:
    idx = pd.date_range("2026-01-01", periods=n, freq="4h", tz="UTC", name="timestamp")
    c = np.linspace(50_000.0, 52_000.0, n, dtype=np.float64) * (1.0 + shift_pct)
    df = pd.DataFrame(
        {
            "open": c - 10.0,
            "high": c + 20.0,
            "low": c - 20.0,
            "close": c,
            "volume": np.full(n, 100.0, dtype=np.float64),
        },
        index=idx,
    )
    if drop_slice is not None:
        df = df.drop(df.index[drop_slice])
    return MarketData(
        instrument=make_crypto_instrument("BTC", MarketType.PERP),
        timeframe="4h",
        df=df,
        source="binance:perp:BTCUSDT",
    )


def test_audit_ohlcv_clean_vs_gapped():
    clean = _mk_ohlcv(n=100)
    rep = audit_ohlcv(clean)
    assert rep.passed is True
    assert rep.missing_bars_count == 0
    assert rep.longest_gap_bars == 0

    gapped = _mk_ohlcv(n=100, drop_slice=slice(20, 28))  # 8 consecutive missing bars
    rep_bad = audit_ohlcv(gapped, max_longest_gap_bars=6)
    assert rep_bad.passed is False
    assert rep_bad.missing_bars_count == 8
    assert rep_bad.longest_gap_bars == 8


def test_audit_funding_and_reconciliation():
    idx = pd.date_range("2026-01-01", periods=60, freq="8h", tz="UTC", name="timestamp")
    inst = make_crypto_instrument("BTC", MarketType.PERP)
    f1 = FundingData(
        instrument=inst,
        df=pd.DataFrame({"funding_rate": np.full(60, 0.0001, dtype=np.float64)}, index=idx),
        source="binance:perp:BTCUSDT",
    )
    f2 = FundingData(
        instrument=inst,
        df=pd.DataFrame({"funding_rate": np.full(60, 0.00012, dtype=np.float64)}, index=idx),
        source="bybit:perp:BTCUSDT",
    )
    frep = audit_funding(f1)
    assert frep.passed is True
    assert frep.median_interval_hours == 8.0
    assert frep.frac_positive == 1.0

    rec = cross_validate_funding(f1, f2, max_abs_diff_bps=5.0)
    assert rec.passed is True
    assert rec.overlap_rows == 60
    assert rec.max_diff == pytest.approx(0.2)


def test_cross_validate_ohlcv_agreement_and_divergence():
    a = _mk_ohlcv(n=50, shift_pct=0.0)
    b_ok = _mk_ohlcv(n=50, shift_pct=0.0005)  # 0.05% diff -> passes
    b_bad = _mk_ohlcv(n=50, shift_pct=0.03)   # 3% diff -> fails

    rep_ok = cross_validate_ohlcv(a, b_ok, max_close_diff_pct=1.0)
    assert rep_ok.passed is True
    assert rep_ok.divergent_count == 0

    rep_bad = cross_validate_ohlcv(a, b_bad, max_close_diff_pct=1.0)
    assert rep_bad.passed is False
    assert rep_bad.divergent_count == 50
