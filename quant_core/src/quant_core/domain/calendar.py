"""Market session calendars (24/7 Crypto for Phase 1; B3 plug-in ready for Phase 2)."""

from __future__ import annotations

import abc
import datetime as dt

import pandas as pd

from .market_data import Timeframe


class SessionCalendar(abc.ABC):
    """Abstract trading calendar used for gap detection and bar annualization."""

    name: str = "base"
    trading_days_per_year: float = 365.0

    @abc.abstractmethod
    def is_open(self, ts: dt.datetime | pd.Timestamp) -> bool:
        """Return True if the market is open at UTC timestamp ``ts``."""

    @abc.abstractmethod
    def expected_timestamps(
        self,
        start: pd.Timestamp,
        end: pd.Timestamp,
        timeframe: Timeframe | str,
    ) -> pd.DatetimeIndex:
        """Expected bar open timestamps (UTC, inclusive) between ``start`` and ``end``."""

    def missing_bars(
        self,
        index: pd.DatetimeIndex,
        timeframe: Timeframe | str,
    ) -> pd.DatetimeIndex:
        """Return expected timestamps absent from ``index`` between its first and last bar."""
        if len(index) < 2:
            return pd.DatetimeIndex([], tz="UTC", name="timestamp")
        expected = self.expected_timestamps(index[0], index[-1], timeframe)
        missing = expected.difference(index)
        missing.name = "timestamp"
        return missing


class Crypto24x7Calendar(SessionCalendar):
    """Continuous 24/7 UTC calendar for spot and perpetual crypto markets."""

    name: str = "crypto_24x7_utc"
    trading_days_per_year: float = 365.0

    def is_open(self, ts: dt.datetime | pd.Timestamp) -> bool:
        t = pd.Timestamp(ts)
        if t.tzinfo is None:
            raise ValueError("Timestamp must be tz-aware UTC")
        return True

    def expected_timestamps(
        self,
        start: pd.Timestamp,
        end: pd.Timestamp,
        timeframe: Timeframe | str,
    ) -> pd.DatetimeIndex:
        tf = Timeframe.parse(timeframe)
        s = pd.Timestamp(start)
        e = pd.Timestamp(end)
        if s.tzinfo is None:
            s = s.tz_localize("UTC")
        else:
            s = s.tz_convert("UTC")
        if e.tzinfo is None:
            e = e.tz_localize("UTC")
        else:
            e = e.tz_convert("UTC")
        if s > e:
            return pd.DatetimeIndex([], tz="UTC", name="timestamp")
        idx = pd.date_range(start=s, end=e, freq=tf.pandas_freq, tz="UTC")
        idx.name = "timestamp"
        return idx
