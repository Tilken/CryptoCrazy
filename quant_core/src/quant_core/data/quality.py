"""Data quality auditing and cross-exchange reconciliation (Binance vs Bybit)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from ..domain.calendar import Crypto24x7Calendar, SessionCalendar
from ..domain.market_data import FundingData, MarketData


@dataclass(frozen=True)
class DataQualityReport:
    symbol: str
    source: str
    timeframe: str
    n_rows: int
    expected_rows: int
    start_utc: str
    end_utc: str
    missing_bars_count: int
    missing_ratio: float
    longest_gap_bars: int
    zero_volume_bars: int
    stale_flat_bars: int
    extreme_return_bars: int
    passed: bool
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "source": self.source,
            "timeframe": self.timeframe,
            "n_rows": self.n_rows,
            "expected_rows": self.expected_rows,
            "start_utc": self.start_utc,
            "end_utc": self.end_utc,
            "missing_bars_count": self.missing_bars_count,
            "missing_ratio": round(self.missing_ratio, 6),
            "longest_gap_bars": self.longest_gap_bars,
            "zero_volume_bars": self.zero_volume_bars,
            "stale_flat_bars": self.stale_flat_bars,
            "extreme_return_bars": self.extreme_return_bars,
            "passed": self.passed,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class FundingQualityReport:
    symbol: str
    source: str
    n_rows: int
    start_utc: str
    end_utc: str
    median_interval_hours: float
    irregular_intervals: int
    extreme_rate_count: int
    mean_apr_pct: float
    frac_positive: float
    passed: bool
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "source": self.source,
            "n_rows": self.n_rows,
            "start_utc": self.start_utc,
            "end_utc": self.end_utc,
            "median_interval_hours": round(self.median_interval_hours, 3),
            "irregular_intervals": self.irregular_intervals,
            "extreme_rate_count": self.extreme_rate_count,
            "mean_apr_pct": round(self.mean_apr_pct, 4),
            "frac_positive": round(self.frac_positive, 4),
            "passed": self.passed,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class ReconciliationReport:
    symbol: str
    kind: str  # "ohlcv" | "funding"
    timeframe: str
    primary_source: str
    secondary_source: str
    overlap_rows: int
    only_in_primary: int
    only_in_secondary: int
    median_diff: float
    p99_diff: float
    max_diff: float
    divergent_count: int
    threshold: float
    passed: bool
    divergent_samples: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "kind": self.kind,
            "timeframe": self.timeframe,
            "primary_source": self.primary_source,
            "secondary_source": self.secondary_source,
            "overlap_rows": self.overlap_rows,
            "only_in_primary": self.only_in_primary,
            "only_in_secondary": self.only_in_secondary,
            "median_diff": round(self.median_diff, 6),
            "p99_diff": round(self.p99_diff, 6),
            "max_diff": round(self.max_diff, 6),
            "divergent_count": self.divergent_count,
            "threshold": self.threshold,
            "passed": self.passed,
            "divergent_samples": list(self.divergent_samples),
        }


def _longest_consecutive_missing(
    index: pd.DatetimeIndex,
    step_seconds: int,
) -> int:
    if len(index) < 2 or step_seconds <= 0:
        return 0
    diffs_s = np.diff(index.as_unit("ns").asi8) // 1_000_000_000
    max_diff = int(np.max(diffs_s))
    if max_diff <= step_seconds:
        return 0
    return max(0, int(round(max_diff / step_seconds)) - 1)


def audit_ohlcv(
    data: MarketData,
    *,
    calendar: SessionCalendar | None = None,
    max_missing_ratio: float = 0.005,
    max_longest_gap_bars: int = 6,
    extreme_return_threshold: float = 0.50,
) -> DataQualityReport:
    """Run deterministic integrity & completeness audit on canonical OHLCV MarketData."""
    cal = calendar or Crypto24x7Calendar()
    df = data.df
    tf = data.timeframe

    expected = cal.expected_timestamps(df.index[0], df.index[-1], tf)
    missing = expected.difference(df.index)
    n_expected = len(expected)
    n_missing = len(missing)
    missing_ratio = (n_missing / n_expected) if n_expected > 0 else 0.0
    longest_gap = _longest_consecutive_missing(df.index, tf.seconds)

    zero_vol = int((df["volume"] == 0.0).sum())
    stale_flat = int(
        (
            (df["open"] == df["high"])
            & (df["high"] == df["low"])
            & (df["low"] == df["close"])
            & (df["volume"] == 0.0)
        ).sum()
    )
    rets = df["close"].pct_change().abs().fillna(0.0)
    extreme_rets = int((rets > extreme_return_threshold).sum())

    warnings: list[str] = []
    if missing_ratio > max_missing_ratio:
        warnings.append(
            f"missing_ratio {missing_ratio:.4%} > {max_missing_ratio:.4%} ({n_missing} bars)"
        )
    if longest_gap > max_longest_gap_bars:
        warnings.append(
            f"longest_gap {longest_gap} bars > {max_longest_gap_bars} bars"
        )
    if stale_flat > max(3, int(0.002 * len(df))):
        warnings.append(f"{stale_flat} stale zero-volume flat bars detected")
    if extreme_rets > 0:
        warnings.append(
            f"{extreme_rets} bar(s) with |return| > {extreme_return_threshold:.0%}"
        )

    passed = (missing_ratio <= max_missing_ratio) and (longest_gap <= max_longest_gap_bars)
    return DataQualityReport(
        symbol=data.instrument.canonical_id,
        source=data.source,
        timeframe=tf.code,
        n_rows=len(df),
        expected_rows=n_expected,
        start_utc=df.index[0].strftime("%Y-%m-%dT%H:%M:%SZ"),
        end_utc=df.index[-1].strftime("%Y-%m-%dT%H:%M:%SZ"),
        missing_bars_count=n_missing,
        missing_ratio=missing_ratio,
        longest_gap_bars=longest_gap,
        zero_volume_bars=zero_vol,
        stale_flat_bars=stale_flat,
        extreme_return_bars=extreme_rets,
        passed=passed,
        warnings=tuple(warnings),
    )


def audit_funding(
    data: FundingData,
    *,
    extreme_rate_threshold: float = 0.02,
) -> FundingQualityReport:
    """Audit historical funding rate completeness, settlement cadence, and outliers."""
    df = data.df
    rates = df["funding_rate"].to_numpy(dtype=np.float64)

    if len(df) >= 2:
        diffs_h = np.diff(df.index.as_unit("ns").asi8) / (3600.0 * 1e9)
        median_h = float(np.median(diffs_h))
        # Allow legitimate settlement interval changes (e.g. 8h -> 4h -> 1h) but flag gaps > median*1.5
        irregular = int(np.sum(diffs_h > median_h * 1.5))
    else:
        median_h = 8.0
        irregular = 0

    extreme_cnt = int(np.sum(np.abs(rates) > extreme_rate_threshold))
    periods_per_year = (365.0 * 24.0) / max(median_h, 1.0)
    mean_apr_pct = float(np.mean(rates) * periods_per_year * 100.0)
    frac_pos = float(np.mean(rates > 0.0))

    warnings: list[str] = []
    if irregular > max(2, int(0.01 * len(df))):
        warnings.append(f"{irregular} funding gap(s) > 1.5x median interval ({median_h:.1f}h)")
    if extreme_cnt > 0:
        warnings.append(f"{extreme_cnt} extreme funding print(s) > {extreme_rate_threshold:.2%}")

    passed = irregular <= max(2, int(0.01 * len(df)))
    return FundingQualityReport(
        symbol=data.instrument.canonical_id,
        source=data.source,
        n_rows=len(df),
        start_utc=df.index[0].strftime("%Y-%m-%dT%H:%M:%SZ"),
        end_utc=df.index[-1].strftime("%Y-%m-%dT%H:%M:%SZ"),
        median_interval_hours=median_h,
        irregular_intervals=irregular,
        extreme_rate_count=extreme_cnt,
        mean_apr_pct=mean_apr_pct,
        frac_positive=frac_pos,
        passed=passed,
        warnings=tuple(warnings),
    )


def cross_validate_ohlcv(
    primary: MarketData,
    secondary: MarketData,
    *,
    max_close_diff_pct: float = 1.0,
) -> ReconciliationReport:
    """Cross-check OHLCV closes between two exchanges (e.g. Binance vs Bybit)."""
    if primary.timeframe != secondary.timeframe:
        raise ValueError(
            f"Timeframe mismatch: {primary.timeframe.code} vs {secondary.timeframe.code}"
        )

    idx_p = primary.df.index
    idx_s = secondary.df.index
    common = idx_p.intersection(idx_s)
    only_p = len(idx_p.difference(idx_s))
    only_s = len(idx_s.difference(idx_p))

    if len(common) == 0:
        return ReconciliationReport(
            symbol=primary.instrument.canonical_id,
            kind="ohlcv",
            timeframe=primary.timeframe.code,
            primary_source=primary.source,
            secondary_source=secondary.source,
            overlap_rows=0,
            only_in_primary=only_p,
            only_in_secondary=only_s,
            median_diff=float("nan"),
            p99_diff=float("nan"),
            max_diff=float("nan"),
            divergent_count=0,
            threshold=max_close_diff_pct,
            passed=False,
            divergent_samples=("no overlapping timestamps",),
        )

    c_p = primary.df.loc[common, "close"].to_numpy(dtype=np.float64)
    c_s = secondary.df.loc[common, "close"].to_numpy(dtype=np.float64)
    diff_pct = np.abs(c_p / np.maximum(c_s, 1e-12) - 1.0) * 100.0

    div_mask = diff_pct > max_close_diff_pct
    div_idx = common[div_mask]
    samples = tuple(
        f"{ts.strftime('%Y-%m-%dT%H:%MZ')} ({d:.3f}%)"
        for ts, d in list(zip(div_idx, diff_pct[div_mask]))[:10]
    )

    p99 = float(np.percentile(diff_pct, 99))
    max_d = float(np.max(diff_pct))
    med_d = float(np.median(diff_pct))
    # Pass if 99% of overlapping bars agree within threshold and divergent bars < 0.2%
    passed = (p99 <= max_close_diff_pct) and (int(div_mask.sum()) <= max(2, int(0.002 * len(common))))

    return ReconciliationReport(
        symbol=primary.instrument.canonical_id,
        kind="ohlcv",
        timeframe=primary.timeframe.code,
        primary_source=primary.source,
        secondary_source=secondary.source,
        overlap_rows=len(common),
        only_in_primary=only_p,
        only_in_secondary=only_s,
        median_diff=med_d,
        p99_diff=p99,
        max_diff=max_d,
        divergent_count=int(div_mask.sum()),
        threshold=max_close_diff_pct,
        passed=passed,
        divergent_samples=samples,
    )


def cross_validate_funding(
    primary: FundingData,
    secondary: FundingData,
    *,
    max_abs_diff_bps: float = 15.0,
) -> ReconciliationReport:
    """Cross-check funding rates (in basis points per settlement) between two exchanges."""
    idx_p = primary.df.index
    idx_s = secondary.df.index
    common = idx_p.intersection(idx_s)
    only_p = len(idx_p.difference(idx_s))
    only_s = len(idx_s.difference(idx_p))

    if len(common) == 0:
        return ReconciliationReport(
            symbol=primary.instrument.canonical_id,
            kind="funding",
            timeframe="funding",
            primary_source=primary.source,
            secondary_source=secondary.source,
            overlap_rows=0,
            only_in_primary=only_p,
            only_in_secondary=only_s,
            median_diff=float("nan"),
            p99_diff=float("nan"),
            max_diff=float("nan"),
            divergent_count=0,
            threshold=max_abs_diff_bps,
            passed=False,
            divergent_samples=("no overlapping timestamps",),
        )

    r_p = primary.df.loc[common, "funding_rate"].to_numpy(dtype=np.float64)
    r_s = secondary.df.loc[common, "funding_rate"].to_numpy(dtype=np.float64)
    diff_bps = np.abs(r_p - r_s) * 10_000.0
    div_mask = diff_bps > max_abs_diff_bps
    samples = tuple(
        f"{ts.strftime('%Y-%m-%dT%H:%MZ')} ({d:.2f}bps)"
        for ts, d in list(zip(common[div_mask], diff_bps[div_mask]))[:10]
    )

    p99 = float(np.percentile(diff_bps, 99))
    passed = p99 <= max_abs_diff_bps

    return ReconciliationReport(
        symbol=primary.instrument.canonical_id,
        kind="funding",
        timeframe="funding",
        primary_source=primary.source,
        secondary_source=secondary.source,
        overlap_rows=len(common),
        only_in_primary=only_p,
        only_in_secondary=only_s,
        median_diff=float(np.median(diff_bps)),
        p99_diff=p99,
        max_diff=float(np.max(diff_bps)),
        divergent_count=int(div_mask.sum()),
        threshold=max_abs_diff_bps,
        passed=passed,
        divergent_samples=samples,
    )
