"""Family 1: Trend Following (Donchian Channel Breakout & Time-Series Momentum)."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from ..domain.strategy import StrategyKind, StrategyMeta
from .base_helpers import causal_vol_scale, shift_and_clip


class DonchianTrendStrategy:
    """Symmetric/asymmetric Donchian breakout with optional macro EMA trend filter."""

    meta = StrategyMeta(
        name="donchian_trend",
        family="trend_following",
        kind=StrategyKind.DIRECTIONAL,
        hypothesis=(
            "Persistent directional trends in liquid crypto assets produce positive "
            "serial autocorrelation on multi-day horizons; entering on N-bar channel "
            "breakouts and exiting on M-bar counter-breakouts captures fat right tails."
        ),
        free_params=("entry_window", "exit_ratio", "trend_filter_window", "vol_window"),
        target_regimes=("bull", "bear"),
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "entry_window": (20, 40, 80, 120),
            "exit_ratio": (0.5, 1.0),
            "trend_filter_window": (0, 150),
            "vol_window": (20, 50),
        }

    def generate_signals(self, data: pd.DataFrame, params: Mapping[str, Any]) -> pd.Series:
        w_in = int(params["entry_window"])
        w_out = max(5, int(round(w_in * float(params["exit_ratio"]))))
        tf_w = int(params["trend_filter_window"])
        vol_w = int(params["vol_window"])

        close = data["close"].astype(np.float64)
        high = data["high"].astype(np.float64)
        low = data["low"].astype(np.float64)

        # Previous bar's rolling channel (strictly causal)
        hh_in = high.rolling(w_in, min_periods=w_in).max().shift(1).to_numpy()
        ll_in = low.rolling(w_in, min_periods=w_in).min().shift(1).to_numpy()
        hh_out = high.rolling(w_out, min_periods=w_out).max().shift(1).to_numpy()
        ll_out = low.rolling(w_out, min_periods=w_out).min().shift(1).to_numpy()
        c = close.to_numpy()

        state = np.zeros(len(data), dtype=np.float64)
        cur = 0.0
        for i in range(len(data)):
            ci = c[i]
            if not (np.isfinite(hh_in[i]) and np.isfinite(ll_in[i])):
                continue
            if cur == 0.0:
                if ci > hh_in[i]:
                    cur = 1.0
                elif ci < ll_in[i]:
                    cur = -1.0
            elif cur > 0.0:
                if ci < ll_in[i]:
                    cur = -1.0
                elif np.isfinite(ll_out[i]) and ci < ll_out[i]:
                    cur = 0.0
            else:
                if ci > hh_in[i]:
                    cur = 1.0
                elif np.isfinite(hh_out[i]) and ci > hh_out[i]:
                    cur = 0.0
            state[i] = cur

        if tf_w > 0:
            ema_slow = close.ewm(span=tf_w, adjust=False, min_periods=tf_w).mean().to_numpy()
            state = np.where((state > 0) & (c < ema_slow), 0.0, state)
            state = np.where((state < 0) & (c > ema_slow), 0.0, state)

        scale = causal_vol_scale(close, vol_window=vol_w, target_ann_vol=0.25)
        return shift_and_clip(state * scale, data.index)


class TSMomentumStrategy:
    """Volatility-normalized Time-Series Momentum with entry/exit hysteresis."""

    meta = StrategyMeta(
        name="ts_momentum",
        family="trend_following",
        kind=StrategyKind.DIRECTIONAL,
        hypothesis=(
            "Risk-adjusted past return (return / realized_vol) predicts continuation "
            "over medium horizons while hysteresis avoids whipsaw turnover in sideways markets."
        ),
        free_params=("lookback", "entry_z", "vol_window"),
        target_regimes=("bull", "bear"),
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "lookback": (20, 50, 100, 160),
            "entry_z": (0.5, 1.0, 1.5),
            "vol_window": (20, 50),
        }

    def generate_signals(self, data: pd.DataFrame, params: Mapping[str, Any]) -> pd.Series:
        lb = int(params["lookback"])
        entry_z = float(params["entry_z"])
        exit_z = 0.25 * entry_z
        vol_w = int(params["vol_window"])

        close = data["close"].astype(np.float64)
        ret = close.pct_change().fillna(0.0)
        cum_ret = close.pct_change(lb)
        denom = ret.rolling(lb, min_periods=lb).std(ddof=1) * np.sqrt(float(lb))
        z = (cum_ret / denom.replace(0.0, np.nan)).to_numpy(dtype=np.float64)

        state = np.zeros(len(data), dtype=np.float64)
        cur = 0.0
        for i in range(len(data)):
            zi = z[i]
            if not np.isfinite(zi):
                continue
            if cur == 0.0:
                if zi > entry_z:
                    cur = 1.0
                elif zi < -entry_z:
                    cur = -1.0
            elif cur > 0.0:
                if zi < -entry_z:
                    cur = -1.0
                elif zi < exit_z:
                    cur = 0.0
            else:
                if zi > entry_z:
                    cur = 1.0
                elif zi > -exit_z:
                    cur = 0.0
            state[i] = cur

        scale = causal_vol_scale(close, vol_window=vol_w, target_ann_vol=0.25)
        return shift_and_clip(state * scale, data.index)
