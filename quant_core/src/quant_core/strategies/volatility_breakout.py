"""Family 2: Volatility Compression -> Expansion Breakout."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from ..domain.strategy import StrategyKind, StrategyMeta
from .base_helpers import causal_vol_scale, shift_and_clip


class VolatilitySqueezeBreakoutStrategy:
    """Enters Keltner/ATR breakouts ONLY following a causal volatility compression regime."""

    meta = StrategyMeta(
        name="vol_squeeze_breakout",
        family="volatility_breakout",
        kind=StrategyKind.DIRECTIONAL,
        hypothesis=(
            "Crypto volatility clusters strongly: periods of compressed realized volatility "
            "(short ATR / long ATR < threshold) build leveraged positioning that resolves "
            "into high-momentum expansion breakouts."
        ),
        free_params=("ema_window", "atr_mult", "squeeze_ratio", "vol_window"),
        target_regimes=("bull", "bear"),
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "ema_window": (20, 40, 60),
            "atr_mult": (1.5, 2.0, 2.5),
            "squeeze_ratio": (0.75, 0.90, 1.05),
            "vol_window": (20, 50),
        }

    def generate_signals(self, data: pd.DataFrame, params: Mapping[str, Any]) -> pd.Series:
        w = int(params["ema_window"])
        mult = float(params["atr_mult"])
        sq_thr = float(params["squeeze_ratio"])
        vol_w = int(params["vol_window"])

        close = data["close"].astype(np.float64)
        high = data["high"].astype(np.float64)
        low = data["low"].astype(np.float64)
        prev_c = close.shift(1)

        tr = pd.concat([(high - low), (high - prev_c).abs(), (low - prev_c).abs()], axis=1).max(axis=1)
        atr_fast = tr.rolling(w, min_periods=w).mean()
        atr_slow = tr.rolling(w * 3, min_periods=w * 3).mean()
        ratio = (atr_fast / atr_slow.replace(0.0, np.nan)).shift(1).to_numpy(dtype=np.float64)

        # Recent squeeze memory: was volatility compressed within last w/2 bars?
        squeeze_mem = (
            pd.Series(ratio < sq_thr, index=data.index)
            .rolling(max(4, w // 2), min_periods=1)
            .max()
            .to_numpy(dtype=np.float64)
            > 0.5
        )

        mid = close.ewm(span=w, adjust=False, min_periods=w).mean().shift(1).to_numpy(dtype=np.float64)
        band = (atr_fast * mult).shift(1).to_numpy(dtype=np.float64)
        c = close.to_numpy(dtype=np.float64)

        state = np.zeros(len(data), dtype=np.float64)
        cur = 0.0
        for i in range(len(data)):
            if not (np.isfinite(mid[i]) and np.isfinite(band[i])):
                continue
            ci = c[i]
            upper = mid[i] + band[i]
            lower = mid[i] - band[i]
            if cur == 0.0:
                if squeeze_mem[i]:
                    if ci > upper:
                        cur = 1.0
                    elif ci < lower:
                        cur = -1.0
            elif cur > 0.0:
                if ci < mid[i]:
                    cur = 0.0
            else:
                if ci > mid[i]:
                    cur = 0.0
            state[i] = cur

        scale = causal_vol_scale(close, vol_window=vol_w, target_ann_vol=0.25)
        return shift_and_clip(state * scale, data.index)
