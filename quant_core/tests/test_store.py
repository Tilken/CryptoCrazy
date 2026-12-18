"""Offline tests for ParquetDataStore persistence, incremental merge, basis, and HoldoutVault guard."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from quant_core.data.holdout_vault import UNLOCK_ENV_VAR, HoldoutVault, HoldoutViolation
from quant_core.data.instruments import make_crypto_instrument
from quant_core.data.store import AccessPurpose, ParquetDataStore
from quant_core.domain import FundingData, MarketData, MarketType


def _make_vault(tmp_path: Path) -> HoldoutVault:
    reg = tmp_path / "holdout_registry.yaml"
    reg.write_text(
        """
active_train_end_utc: "2026-09-30T23:59:59Z"
windows:
  - id: "virgin_v1"
    start_utc: "2026-10-01T00:00:00Z"
    end_utc: null
    status: "locked"
    burned_at_utc: null
    reason: "test"
    hashes: {}
""".strip(),
        encoding="utf-8",
    )
    return HoldoutVault(reg)


def _mk_md(start: str, end: str, mtype: MarketType = MarketType.PERP, offset: float = 0.0) -> MarketData:
    idx = pd.date_range(start, end, freq="1D", tz="UTC", name="timestamp")
    c = np.linspace(100.0, 120.0, len(idx), dtype=np.float64) + offset
    df = pd.DataFrame(
        {"open": c, "high": c + 1.0, "low": c - 1.0, "close": c, "volume": np.full(len(idx), 50.0)},
        index=idx,
    )
    return MarketData(
        instrument=make_crypto_instrument("BTC", mtype),
        timeframe="1d",
        df=df,
        source=f"binance:{mtype.value}:BTCUSDT",
    )


def test_store_roundtrip_merge_and_holdout_enforcement(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    vault = _make_vault(tmp_path)
    store = ParquetDataStore(tmp_path / "parquet", holdout_vault=vault)

    # Save first chunk (train) then merge overlapping chunk (crosses into holdout)
    part1 = _mk_md("2026-09-20", "2026-09-30")
    part2 = _mk_md("2026-09-28", "2026-10-10")
    store.save_ohlcv(part1, exchange="binance")
    store.save_ohlcv(part2, exchange="binance", merge=True)

    # ADMIN sees full merged 21-day history
    full = store.load_ohlcv("BTC", "1d", exchange="binance", purpose=AccessPurpose.ADMIN)
    assert len(full) == 21
    assert full.end == pd.Timestamp("2026-10-10", tz="UTC")

    # RESEARCH (default) silently truncates at train_end_utc and NEVER leaks Oct 1+
    research = store.load_ohlcv("BTC", "1d", exchange="binance")
    assert research.end <= vault.train_end_utc
    assert len(research) == 11

    # Explicitly asking RESEARCH for an end date past cutoff raises HoldoutViolation
    with pytest.raises(HoldoutViolation):
        store.load_ohlcv("BTC", "1d", exchange="binance", end="2026-10-05")

    # HOLDOUT requires QUANT_UNLOCK_HOLDOUT=1
    monkeypatch.delenv(UNLOCK_ENV_VAR, raising=False)
    with pytest.raises(HoldoutViolation):
        store.load_ohlcv("BTC", "1d", exchange="binance", purpose=AccessPurpose.HOLDOUT, holdout_window_id="virgin_v1")

    monkeypatch.setenv(UNLOCK_ENV_VAR, "1")
    ho = store.load_ohlcv("BTC", "1d", exchange="binance", purpose=AccessPurpose.HOLDOUT, holdout_window_id="virgin_v1")
    assert ho.start == pd.Timestamp("2026-10-01", tz="UTC")
    assert len(ho) == 10


def test_store_funding_and_spot_perp_basis(tmp_path: Path):
    vault = _make_vault(tmp_path)
    store = ParquetDataStore(tmp_path / "parquet", holdout_vault=vault)

    perp = _mk_md("2026-09-20", "2026-10-05", MarketType.PERP, offset=1.0)
    spot = _mk_md("2026-09-20", "2026-10-05", MarketType.SPOT, offset=0.0)
    store.save_ohlcv(perp, exchange="binance")
    store.save_ohlcv(spot, exchange="binance")

    basis = store.load_spot_perp_basis("BTC", "1d", exchange="binance", purpose=AccessPurpose.RESEARCH)
    assert basis.index.max() <= vault.train_end_utc
    assert (basis["basis"] > 0).all()

    idx = pd.date_range("2026-09-28", "2026-10-03", freq="8h", tz="UTC", name="timestamp")
    fd = FundingData(
        instrument=make_crypto_instrument("BTC", MarketType.PERP),
        df=pd.DataFrame({"funding_rate": np.full(len(idx), 0.0001)}, index=idx),
        source="binance:perp:BTCUSDT",
    )
    store.save_funding(fd, exchange="binance")
    loaded_f = store.load_funding("BTC", exchange="binance", purpose=AccessPurpose.RESEARCH)
    assert loaded_f.df.index.max() <= vault.train_end_utc
