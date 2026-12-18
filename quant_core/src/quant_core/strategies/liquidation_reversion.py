"""Family 4: Post-Liquidation / OI-Flush Mean Reversion."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from ..domain.strategy import StrategyKind, StrategyMeta
from .base_helpers import causal_vol_scale, shift_and_clip


class PostLiquidationReversionStrategy:
    """Fades forced-liquidation cascades detected via price-shock + volume/OI flush.

    Uses ``open_interest`` column when joined onto the OHLCV DataFrame (OI drop
    confirms forced deleveraging), and gracefully uses extreme volume-spike +
    tail-return dislocation when OI is absent.
    """

    meta = StrategyMeta(
        name="post_liquidation_reversion",
        family="liquidation_reversion",
        kind=StrategyKind.DIRECTIONAL,
        hypothesis=(
            "Forced leveraged liquidations on crypto perpetuals cause non-informational "
            "liquidity overshoots marked by extreme tail returns, volume spikes, and "
            "open interest contraction; providing liquidity after exhaustion captures mean reversion."
        ),
        free_params=("shock_z", "vol_spike_mult", "hold_bars", "oi_drop_threshold"),
        target_regimes=("bull", "bear", "sideways"),
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "shock_z": (2.2, 2.8, 3.4),
            "vol_spike_mult": (1.8, 2.5),
            "hold_bars": (3, 6, 12),
            "oi_drop_threshold": (0.0, 0.02),
        }

    def generate_signals(self, data: pd.DataFrame, params: Mapping[str, Any]) -> pd.Series:
        shock_z = float(params["shock_z"])
        vol_mult = float(params["vol_spike_mult"])
        hold_bars = max(1, int(params["hold_bars"]))
        oi_drop_thr = float(params["oi_drop_threshold"])

        close = data["close"].astype(np.float64)
        vol = data["volume"].astype(np.float64)
        ret = close.pct_change().fillna(0.0)
        # Lagged rolling std so the shock bar itself does not inflate its own denominator
        lag_sd = ret.rolling(50, min_periods=30).std(ddof=1).shift(1)
        ret_z = (ret / lag_sd.replace(0.0, np.nan)).to_numpy(dtype=np.float64)

        lag_vol_med = vol.rolling(50, min_periods=30).median().shift(1)
        vol_ratio = (vol / lag_vol_med.replace(0.0, np.nan)).to_numpy(dtype=np.float64)

        has_oi = "open_interest" in data.columns and data["open_interest"].notna().mean() > 0.5
        if has_oi and oi_drop_thr > 0.0:
            oi_chg = data["open_interest"].astype(np.float64).pct_change().to_numpy(dtype=np.float64)
            oi_ok = np.isfinite(oi_chg) & (oi_chg <= -oi_drop_thr)
        else:
            oi_ok = np.ones(len(data), dtype=bool)

        n = len(data)
        state = np.zeros(n, dtype=np.float64)
        cur = 0.0
        rem = 0

        for i in range(n):
            if rem > 0:
                state[i] = cur
                rem -= 1
                if rem == 0:
                    cur = 0.0
                continue

            zi = ret_z[i]
            vr = vol_ratio[i]
            if not (np.isfinite(zi) and np.isfinite(vr)):
                continue
            if vr >= vol_mult and oi_ok[i]:
                if zi <= -shock_z:
                    # Long liquidation flush -> fade bounce (long)
                    cur = 1.0
                    rem = hold_bars
                    state[i] = cur
                elif zi >= shock_z:
                    # Short squeeze liquidation -> fade exhaustion (short)
                    cur = -1.0
                    rem = hold_bars
                    state[i] = cur

        scale = causal_vol_scale(close, vol_window=30, target_ann_vol=0.20)
        return shift_and_clip(state * scale, data.index)
