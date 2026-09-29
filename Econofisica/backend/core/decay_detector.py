"""
Strategy Decay Detector
=======================
Monitors whether an evolved strategy still has edge.

Traffic light system:
  GREEN    -- operate normally
  YELLOW   -- reduce position 50%, alert
  RED      -- stop trading, trigger re-evolution

Detectors:
  1. CUSUM -- structural change in mean returns
  2. Rolling Sortino -- gradual performance decay
  3. Drawdown Breach -- real drawdown exceeds backtest
"""

import numpy as np
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone, date
from typing import Optional, List
from enum import Enum

logger = logging.getLogger(__name__)


class HealthStatus(str, Enum):
    GREEN = "green"
    YELLOW = "yellow"
    RED = "red"


@dataclass
class DecayReport:
    status: HealthStatus
    cusum_signal: bool
    cusum_value: float
    cusum_threshold: float
    rolling_sortino: float
    sortino_baseline: float
    sortino_zscore: float
    current_drawdown_pct: float
    max_backtest_dd_pct: float
    dd_breach: bool
    trade_frequency: float
    expected_frequency: float
    frequency_ratio: float
    reason: str
    time_to_decay: Optional[dict] = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    recommendations: List[str] = field(default_factory=list)


class DecayDetector:
    """
    Monitors strategy health using CUSUM, rolling Sortino, drawdown breach,
    and trade frequency analysis.
    """

    def __init__(
        self,
        sortino_baseline: float = 2.0,
        max_dd_baseline: float = 5.0,
        expected_trades_per_day: float = 0.5,
        cusum_drift: float = 0.0,
        cusum_threshold: float = 5.0,
        sortino_window: int = 30,
        sortino_yellow: float = 1.0,
        sortino_red: float = 0.5,
        dd_yellow_multiplier: float = 1.5,
        dd_red_multiplier: float = 2.0,
        frequency_min_ratio: float = 0.3,
        consecutive_yellow_for_red: int = 14,
    ):
        self.sortino_baseline = sortino_baseline
        self.max_dd_baseline = max_dd_baseline
        self.expected_trades_per_day = expected_trades_per_day
        self.cusum_drift = cusum_drift
        self.cusum_threshold = cusum_threshold
        self.sortino_window = sortino_window
        self.sortino_yellow = sortino_yellow
        self.sortino_red = sortino_red
        self.dd_yellow_multiplier = dd_yellow_multiplier
        self.dd_red_multiplier = dd_red_multiplier
        self.frequency_min_ratio = frequency_min_ratio
        self.consecutive_yellow_for_red = consecutive_yellow_for_red

        # CUSUM state
        self._cusum_pos = 0.0
        self._cusum_neg = 0.0

        # Trade history
        self._trade_pnls: List[float] = []
        self._trade_timestamps: List[datetime] = []

        # Equity tracking
        self._peak_equity = 0.0
        self._current_equity = 0.0
        self._initial_equity = 0.0

        self._consecutive_yellow_days = 0
        # MED-04: track the last UTC calendar date on which we advanced the
        # consecutive-yellow counter. Without this, multiple evaluations within
        # the same day (e.g., caused by throttle reset or manual /evaluate calls)
        # would inflate the counter above real elapsed days.
        self._last_yellow_day: Optional[date] = None

    def add_trade(self, pnl_pct: float, timestamp: Optional[datetime] = None) -> None:
        """Record a completed trade and update CUSUM incrementally."""
        ts = timestamp or datetime.now(timezone.utc)
        self._trade_pnls.append(pnl_pct)
        self._trade_timestamps.append(ts)
        self._update_cusum(pnl_pct)

    def update_equity(self, equity: float) -> None:
        """Track peak and current equity for drawdown calculation."""
        if self._initial_equity == 0.0:
            self._initial_equity = equity
        self._current_equity = equity
        if equity > self._peak_equity:
            self._peak_equity = equity

    def _update_cusum(self, value: float) -> None:
        """
        CUSUM (Page 1954):
          S_pos(t) = max(0, S_pos(t-1) + (x_t - drift - k))
          S_neg(t) = max(0, S_neg(t-1) + (-x_t + drift - k))

        k = 0.5 * std of recent trades (slack parameter).
        Detects structural shift in mean returns away from drift.
        """
        # Compute k from recent trade std
        if len(self._trade_pnls) >= 5:
            recent = self._trade_pnls[-min(50, len(self._trade_pnls)):]
            k = 0.5 * float(np.std(recent))
        else:
            k = 0.5  # default slack when insufficient data

        self._cusum_pos = max(0.0, self._cusum_pos + (value - self.cusum_drift - k))
        self._cusum_neg = max(0.0, self._cusum_neg + (-value + self.cusum_drift - k))

    def _compute_rolling_sortino(self) -> float:
        """Sortino ratio of the last N trades. Returns baseline if insufficient data."""
        if len(self._trade_pnls) < 5:
            return self.sortino_baseline

        window = self._trade_pnls[-self.sortino_window:]
        arr = np.array(window, dtype=np.float64)
        mean_r = np.mean(arr)
        downside = arr[arr < 0]

        if len(downside) == 0:
            return max(self.sortino_baseline, 5.0)  # all positive trades

        downside_std = float(np.std(downside))
        if downside_std < 1e-10:
            return self.sortino_baseline

        return float(mean_r / downside_std)

    def _compute_current_dd(self) -> float:
        """Current drawdown in percentage."""
        if self._peak_equity <= 0:
            return 0.0
        dd = (self._peak_equity - self._current_equity) / self._peak_equity * 100.0
        return max(0.0, dd)

    def _compute_trade_frequency(self, days: int = 30) -> float:
        """Trades per day in last N days."""
        if not self._trade_timestamps:
            return 0.0

        now = datetime.now(timezone.utc)
        cutoff = now.timestamp() - days * 86400
        recent = [t for t in self._trade_timestamps if t.timestamp() >= cutoff]

        if not recent:
            return 0.0

        # Actual days spanned
        span_days = max(1.0, (now - recent[0]).total_seconds() / 86400)
        return len(recent) / span_days

    def evaluate(self) -> DecayReport:
        """
        Evaluate strategy health and return a DecayReport.

        RED if:
          - CUSUM signal (structural break)
          - Sortino < red threshold
          - Drawdown > 2x backtest max
          - Yellow for consecutive_yellow_for_red+ days

        YELLOW if:
          - Sortino in yellow zone (red < sortino < yellow)
          - Drawdown in warning zone (1.5x-2x backtest)
          - Trade frequency too low

        GREEN otherwise.
        """
        # Compute all metrics
        # Only _cusum_neg matters: detects downward shift (performance decay)
        # _cusum_pos detects upward shift (improvement) — not a concern
        cusum_value = self._cusum_neg

        # Warmup: rolling Sortino/CUSUM/DD comparisons against backtest baselines
        # are statistically meaningless with <20 closed trades — they false-positive
        # to RED on fresh paper bots that still have 0 closed trades.
        WARMUP_TRADES = 20
        warmed_up = len(self._trade_pnls) >= WARMUP_TRADES

        cusum_signal = cusum_value >= self.cusum_threshold and warmed_up

        rolling_sortino = self._compute_rolling_sortino()
        sortino_zscore = (rolling_sortino - self.sortino_baseline) / max(abs(self.sortino_baseline), 0.1)

        current_dd = self._compute_current_dd()
        dd_yellow = self.max_dd_baseline * self.dd_yellow_multiplier
        dd_red = self.max_dd_baseline * self.dd_red_multiplier
        dd_breach = current_dd > dd_red

        trade_freq = self._compute_trade_frequency()
        expected_freq = self.expected_trades_per_day
        freq_ratio = trade_freq / expected_freq if expected_freq > 0 else 1.0

        reasons = []
        recommendations = []
        status = HealthStatus.GREEN

        # --- RED conditions (all gated by warmup) ---
        if not warmed_up:
            reasons.append(f"Warmup ({len(self._trade_pnls)}/{WARMUP_TRADES} trades)")

        if cusum_signal:
            status = HealthStatus.RED
            reasons.append(f"CUSUM break ({cusum_value:.2f} >= {self.cusum_threshold})")
            recommendations.append("Re-evolve strategy: structural change detected")

        if rolling_sortino < self.sortino_red and warmed_up:
            status = HealthStatus.RED
            reasons.append(f"Sortino critical ({rolling_sortino:.2f} < {self.sortino_red})")
            recommendations.append("Stop trading and re-evolve with fresh data")

        if dd_breach and warmed_up:
            status = HealthStatus.RED
            reasons.append(f"Drawdown breach ({current_dd:.1f}% > {dd_red:.1f}%)")
            recommendations.append("Close all positions immediately")

        if self._consecutive_yellow_days >= self.consecutive_yellow_for_red and warmed_up:
            status = HealthStatus.RED
            reasons.append(f"Persistent yellow ({self._consecutive_yellow_days}d >= {self.consecutive_yellow_for_red}d)")
            recommendations.append("Strategy has degraded gradually; re-evolve")

        # --- YELLOW conditions (only if not already RED) ---
        if status == HealthStatus.GREEN:
            if self.sortino_red <= rolling_sortino < self.sortino_yellow and len(self._trade_pnls) >= 5:
                status = HealthStatus.YELLOW
                reasons.append(f"Sortino warning ({rolling_sortino:.2f} < {self.sortino_yellow})")
                recommendations.append("Reduce position size by 50%")

            if dd_yellow <= current_dd < dd_red:
                status = HealthStatus.YELLOW
                reasons.append(f"Drawdown warning ({current_dd:.1f}% > {dd_yellow:.1f}%)")
                recommendations.append("Tighten stop-losses")

            if freq_ratio < self.frequency_min_ratio and len(self._trade_pnls) >= 3:
                status = HealthStatus.YELLOW
                reasons.append(f"Low trade frequency ({trade_freq:.2f}/day vs {expected_freq:.2f} expected)")
                recommendations.append("Check if market regime has changed")

        # MED-04 fix: track consecutive yellow by CALENDAR DAY, not evaluation count.
        # Multiple evaluations within the same UTC day only count as 1 day.
        today = datetime.now(timezone.utc).date()
        if status == HealthStatus.YELLOW:
            if self._last_yellow_day != today:
                self._consecutive_yellow_days += 1
                self._last_yellow_day = today
        elif status == HealthStatus.GREEN:
            self._consecutive_yellow_days = 0
            self._last_yellow_day = None
        # RED does not reset the counter (it may trigger the persistent-yellow rule)

        reason_str = "; ".join(reasons) if reasons else "All metrics healthy"

        # Estimate time to decay
        ttd = self.estimate_time_to_decay()
        if ttd and ttd.get("days_to_red") is not None:
            recommendations.append(
                f"Estimated {ttd['days_to_red']:.0f} days to RED "
                f"(slope={ttd['trend_slope']:.6f})"
            )

        return DecayReport(
            status=status,
            cusum_signal=cusum_signal,
            cusum_value=cusum_value,
            cusum_threshold=self.cusum_threshold,
            rolling_sortino=rolling_sortino,
            sortino_baseline=self.sortino_baseline,
            sortino_zscore=sortino_zscore,
            current_drawdown_pct=current_dd,
            max_backtest_dd_pct=self.max_dd_baseline,
            dd_breach=dd_breach,
            trade_frequency=trade_freq,
            expected_frequency=expected_freq,
            frequency_ratio=freq_ratio,
            reason=reason_str,
            time_to_decay=ttd,
            recommendations=recommendations,
        )

    def estimate_time_to_decay(self) -> Optional[dict]:
        """
        Estima quanto tempo falta para o alpha expirar.

        Usa regressao linear do rolling Sortino ao longo do tempo.
        Se a tendencia eh decrescente, projeta quando cruza o limiar RED.

        Returns:
            dict com days_to_red, days_to_yellow, trend_slope, current_sortino
            ou None se dados insuficientes.
        """
        if len(self._trade_pnls) < 10:
            return None

        # Compute rolling Sortino at multiple points
        window = self.sortino_window
        n = len(self._trade_pnls)
        step = max(1, n // 20)  # ~20 data points
        sortinos = []
        indices = []

        for i in range(window, n + 1, step):
            segment = self._trade_pnls[max(0, i - window):i]
            arr = np.array(segment, dtype=np.float64)
            mean_r = np.mean(arr)
            downside = arr[arr < 0]
            if len(downside) > 0:
                ds = float(np.std(downside))
                if ds > 1e-10:
                    sortinos.append(float(mean_r / ds))
                    indices.append(i)

        if len(sortinos) < 3:
            return None

        # Linear regression: sortino = slope * trade_index + intercept
        x = np.array(indices, dtype=np.float64)
        y = np.array(sortinos, dtype=np.float64)
        x_mean = np.mean(x)
        y_mean = np.mean(y)
        slope = float(np.sum((x - x_mean) * (y - y_mean)) / max(np.sum((x - x_mean) ** 2), 1e-10))
        intercept = float(y_mean - slope * x_mean)

        current_sortino = sortinos[-1]

        result = {
            "current_sortino": round(current_sortino, 4),
            "trend_slope": round(slope, 6),
            "trend_direction": "declining" if slope < 0 else "stable_or_improving",
            "days_to_yellow": None,
            "days_to_red": None,
        }

        if slope >= 0:
            # Not declining — no decay projected
            return result

        # Estimate trades per day for time conversion
        trade_freq = self._compute_trade_frequency()
        if trade_freq <= 0:
            trade_freq = self.expected_trades_per_day
        if trade_freq <= 0:
            trade_freq = 0.5  # fallback

        # Project: at which trade_index does Sortino cross thresholds?
        current_idx = float(n)

        # Days to yellow: slope * (current_idx + trades) + intercept = sortino_yellow
        trades_to_yellow = (self.sortino_yellow - intercept - slope * current_idx) / slope
        if trades_to_yellow > 0:
            result["days_to_yellow"] = round(trades_to_yellow / trade_freq, 1)

        # Days to red
        trades_to_red = (self.sortino_red - intercept - slope * current_idx) / slope
        if trades_to_red > 0:
            result["days_to_red"] = round(trades_to_red / trade_freq, 1)

        return result

    def reset(self) -> None:
        """Full reset after successful re-evolution."""
        self._cusum_pos = 0.0
        self._cusum_neg = 0.0
        self._trade_pnls.clear()
        self._trade_timestamps.clear()
        self._peak_equity = 0.0
        self._current_equity = 0.0
        self._initial_equity = 0.0
        self._consecutive_yellow_days = 0
        self._last_yellow_day = None
