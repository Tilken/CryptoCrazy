"""Partitioned Parquet DataStore with mandatory HoldoutVault enforcement.

Storage layout:
    {root}/ohlcv/{exchange}/{market_type}/{timeframe}/{SYMBOL}.parquet
    {root}/funding/{exchange}/{SYMBOL}.parquet
    {root}/open_interest/{exchange}/{timeframe}/{SYMBOL}.parquet

Every research read automatically passes through ``HoldoutVault`` so it is
structurally impossible for optimization, WFA, or AI-generated strategies to
silently access locked holdout timestamps.
"""

from __future__ import annotations

import datetime as dt
from enum import Enum
from pathlib import Path

import pandas as pd

from ..domain.market_data import (
    INDEX_NAME,
    FundingData,
    MarketData,
    MarketType,
    OpenInterestData,
    Timeframe,
    validate_funding,
    validate_ohlcv,
    validate_open_interest,
)
from .holdout_vault import HoldoutVault, HoldoutViolation
from .instruments import make_crypto_instrument, normalize_base_symbol

DEFAULT_STORE_DIR = Path(__file__).resolve().parents[3] / "data" / "parquet"


class AccessPurpose(str, Enum):
    RESEARCH = "research"  # Strictly <= active_train_end_utc
    HOLDOUT = "holdout"    # Only unlocked virgin holdout window (QUANT_UNLOCK_HOLDOUT=1)
    ADMIN = "admin"        # Full series for data syncing, quality auditing & reconciliation only


def _normalize_ts(value: dt.date | dt.datetime | pd.Timestamp | str | None) -> pd.Timestamp | None:
    if value is None:
        return None
    if isinstance(value, dt.date) and not isinstance(value, dt.datetime):
        return pd.Timestamp(dt.datetime(value.year, value.month, value.day, tzinfo=dt.timezone.utc))
    ts = pd.Timestamp(value)
    if ts.tzinfo is None:
        return ts.tz_localize("UTC")
    return ts.tz_convert("UTC")


def _atomic_write_parquet(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".parquet.tmp")
    df.to_parquet(tmp, engine="pyarrow", compression="snappy", index=True)
    tmp.replace(path)


def _read_parquet_utc(path: Path) -> pd.DataFrame:
    df = pd.read_parquet(path, engine="pyarrow")
    if not isinstance(df.index, pd.DatetimeIndex):
        if INDEX_NAME in df.columns:
            df = df.set_index(INDEX_NAME)
        else:
            df.index = pd.to_datetime(df.index, utc=True)
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    else:
        df.index = df.index.tz_convert("UTC")
    df.index.name = INDEX_NAME
    return df.sort_index()


def _merge_frames(existing: pd.DataFrame, incoming: pd.DataFrame) -> pd.DataFrame:
    combined = pd.concat([existing, incoming], axis=0)
    combined = combined[~combined.index.duplicated(keep="last")].sort_index()
    combined.index.name = INDEX_NAME
    return combined


class ParquetDataStore:
    """Canonical Parquet data store guarded by HoldoutVault."""

    def __init__(
        self,
        root_dir: Path | str | None = None,
        *,
        holdout_vault: HoldoutVault | None = None,
    ) -> None:
        self.root_dir = Path(root_dir) if root_dir else DEFAULT_STORE_DIR
        self.vault = holdout_vault or HoldoutVault()

    # ------------------------------------------------------------------ paths
    def ohlcv_path(
        self,
        symbol: str,
        timeframe: Timeframe | str,
        *,
        exchange: str = "binance",
        market_type: MarketType | str = MarketType.PERP,
    ) -> Path:
        base = normalize_base_symbol(symbol)
        tf = Timeframe.parse(timeframe)
        mtype = MarketType(market_type) if isinstance(market_type, str) else market_type
        return self.root_dir / "ohlcv" / exchange.lower() / mtype.value / tf.code / f"{base}.parquet"

    def funding_path(self, symbol: str, *, exchange: str = "binance") -> Path:
        base = normalize_base_symbol(symbol)
        return self.root_dir / "funding" / exchange.lower() / f"{base}.parquet"

    def open_interest_path(
        self,
        symbol: str,
        timeframe: Timeframe | str,
        *,
        exchange: str = "bybit",
    ) -> Path:
        base = normalize_base_symbol(symbol)
        tf = Timeframe.parse(timeframe)
        return self.root_dir / "open_interest" / exchange.lower() / tf.code / f"{base}.parquet"

    # ------------------------------------------------------------------ save
    def save_ohlcv(self, data: MarketData, *, exchange: str | None = None, merge: bool = True) -> Path:
        ex = (exchange or data.source.split(":", 1)[0]).lower()
        path = self.ohlcv_path(
            data.instrument.symbol,
            data.timeframe,
            exchange=ex,
            market_type=data.instrument.market_type,
        )
        df = data.df
        if merge and path.exists():
            existing = _read_parquet_utc(path)
            df = _merge_frames(existing, df)
        validate_ohlcv(df)
        _atomic_write_parquet(df, path)
        return path

    def save_funding(
        self,
        data: FundingData,
        *,
        exchange: str | None = None,
        merge: bool = True,
    ) -> Path:
        ex = (exchange or data.source.split(":", 1)[0]).lower()
        path = self.funding_path(data.instrument.symbol, exchange=ex)
        df = data.df
        if merge and path.exists():
            existing = _read_parquet_utc(path)
            df = _merge_frames(existing, df)
        validate_funding(df)
        _atomic_write_parquet(df, path)
        return path

    def save_open_interest(
        self,
        data: OpenInterestData,
        *,
        exchange: str | None = None,
        merge: bool = True,
    ) -> Path:
        ex = (exchange or data.source.split(":", 1)[0]).lower()
        path = self.open_interest_path(data.instrument.symbol, data.timeframe, exchange=ex)
        df = data.df
        if merge and path.exists():
            existing = _read_parquet_utc(path)
            df = _merge_frames(existing, df)
        validate_open_interest(df)
        _atomic_write_parquet(df, path)
        return path

    # -------------------------------------------------------- access guard
    def _apply_access_policy(
        self,
        df: pd.DataFrame,
        *,
        purpose: AccessPurpose | str,
        holdout_window_id: str | None,
        start: dt.date | dt.datetime | pd.Timestamp | str | None,
        end: dt.date | dt.datetime | pd.Timestamp | str | None,
        context: str,
    ) -> pd.DataFrame:
        p = AccessPurpose(purpose) if isinstance(purpose, str) else purpose
        s_ts = _normalize_ts(start)
        e_ts = _normalize_ts(end)

        if p == AccessPurpose.RESEARCH:
            if e_ts is not None and e_ts > self.vault.train_end_utc:
                raise HoldoutViolation(
                    f"[{context}] Requested end={e_ts.isoformat()} exceeds "
                    f"active_train_end_utc={self.vault.train_end_utc.isoformat()} in RESEARCH mode."
                )
            sub = self.vault.filter_research_only(df)
            if s_ts is not None:
                sub = sub[sub.index >= s_ts]
            if e_ts is not None:
                sub = sub[sub.index <= e_ts]
            self.vault.assert_research_only(sub, context=context)
            return sub.copy()

        if p == AccessPurpose.HOLDOUT:
            if not holdout_window_id:
                raise HoldoutViolation(
                    f"[{context}] holdout_window_id is required when purpose=HOLDOUT"
                )
            return self.vault.slice_holdout(df, holdout_window_id)

        if p == AccessPurpose.ADMIN:
            sub = df
            if s_ts is not None:
                sub = sub[sub.index >= s_ts]
            if e_ts is not None:
                sub = sub[sub.index <= e_ts]
            return sub.copy()

        raise ValueError(f"Unknown AccessPurpose: {purpose!r}")

    # ------------------------------------------------------------------ load
    def load_ohlcv(
        self,
        symbol: str,
        timeframe: Timeframe | str = "4h",
        *,
        exchange: str = "binance",
        market_type: MarketType | str = MarketType.PERP,
        purpose: AccessPurpose | str = AccessPurpose.RESEARCH,
        holdout_window_id: str | None = None,
        start: dt.date | dt.datetime | pd.Timestamp | str | None = None,
        end: dt.date | dt.datetime | pd.Timestamp | str | None = None,
    ) -> MarketData:
        tf = Timeframe.parse(timeframe)
        mtype = MarketType(market_type) if isinstance(market_type, str) else market_type
        path = self.ohlcv_path(symbol, tf, exchange=exchange, market_type=mtype)
        if not path.exists():
            raise FileNotFoundError(f"Parquet OHLCV not found: {path}")

        df = _read_parquet_utc(path)
        sub = self._apply_access_policy(
            df,
            purpose=purpose,
            holdout_window_id=holdout_window_id,
            start=start,
            end=end,
            context=f"ohlcv:{exchange}:{mtype.value}:{symbol}:{tf.code}",
        )
        inst = make_crypto_instrument(symbol, market_type=mtype)
        return MarketData(
            instrument=inst,
            timeframe=tf,
            df=sub,
            source=f"{exchange.lower()}:{mtype.value}:{inst.vendor_symbol(exchange)}",
            meta={"store_path": str(path), "access_purpose": str(purpose)},
        )

    def load_funding(
        self,
        symbol: str,
        *,
        exchange: str = "binance",
        purpose: AccessPurpose | str = AccessPurpose.RESEARCH,
        holdout_window_id: str | None = None,
        start: dt.date | dt.datetime | pd.Timestamp | str | None = None,
        end: dt.date | dt.datetime | pd.Timestamp | str | None = None,
    ) -> FundingData:
        path = self.funding_path(symbol, exchange=exchange)
        if not path.exists():
            raise FileNotFoundError(f"Parquet funding not found: {path}")

        df = _read_parquet_utc(path)
        sub = self._apply_access_policy(
            df,
            purpose=purpose,
            holdout_window_id=holdout_window_id,
            start=start,
            end=end,
            context=f"funding:{exchange}:{symbol}",
        )
        inst = make_crypto_instrument(symbol, market_type=MarketType.PERP)
        return FundingData(
            instrument=inst,
            df=sub,
            source=f"{exchange.lower()}:perp:{inst.vendor_symbol(exchange)}",
            meta={"store_path": str(path), "access_purpose": str(purpose)},
        )

    def load_open_interest(
        self,
        symbol: str,
        timeframe: Timeframe | str = "4h",
        *,
        exchange: str = "bybit",
        purpose: AccessPurpose | str = AccessPurpose.RESEARCH,
        holdout_window_id: str | None = None,
        start: dt.date | dt.datetime | pd.Timestamp | str | None = None,
        end: dt.date | dt.datetime | pd.Timestamp | str | None = None,
    ) -> OpenInterestData:
        tf = Timeframe.parse(timeframe)
        path = self.open_interest_path(symbol, tf, exchange=exchange)
        if not path.exists():
            raise FileNotFoundError(f"Parquet open interest not found: {path}")

        df = _read_parquet_utc(path)
        sub = self._apply_access_policy(
            df,
            purpose=purpose,
            holdout_window_id=holdout_window_id,
            start=start,
            end=end,
            context=f"oi:{exchange}:{symbol}:{tf.code}",
        )
        inst = make_crypto_instrument(symbol, market_type=MarketType.PERP)
        return OpenInterestData(
            instrument=inst,
            timeframe=tf,
            df=sub,
            source=f"{exchange.lower()}:perp:{inst.vendor_symbol(exchange)}",
            meta={"store_path": str(path), "access_purpose": str(purpose)},
        )

    def load_spot_perp_basis(
        self,
        symbol: str,
        timeframe: Timeframe | str = "4h",
        *,
        exchange: str = "binance",
        purpose: AccessPurpose | str = AccessPurpose.RESEARCH,
        holdout_window_id: str | None = None,
    ) -> pd.DataFrame:
        """Align perp and spot OHLCV on UTC timestamps to compute exact historical basis."""
        perp = self.load_ohlcv(
            symbol,
            timeframe,
            exchange=exchange,
            market_type=MarketType.PERP,
            purpose=purpose,
            holdout_window_id=holdout_window_id,
        )
        spot = self.load_ohlcv(
            symbol,
            timeframe,
            exchange=exchange,
            market_type=MarketType.SPOT,
            purpose=purpose,
            holdout_window_id=holdout_window_id,
        )
        common = perp.df.index.intersection(spot.df.index)
        out = pd.DataFrame(
            {
                "perp_close": perp.df.loc[common, "close"],
                "spot_close": spot.df.loc[common, "close"],
            },
            index=common,
        )
        out["basis"] = (out["perp_close"] - out["spot_close"]) / out["spot_close"]
        out.index.name = INDEX_NAME
        return out
