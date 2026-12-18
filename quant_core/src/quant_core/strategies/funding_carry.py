"""Family 5: Delta-Neutral Perpetual Funding Rate Carry."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from ..domain.strategy import StrategyKind, StrategyMeta
from .base_helpers import shift_and_clip


class FundingCarryStrategy:
    """Delta-neutral short-perp / long-spot carry driven by lagged funding rates.

    Input ``data`` is a ``FundingData.df`` DataFrame containing ``funding_rate``.
    All rolling averages are strictly shifted by 1 settlement period via
    ``shift_and_clip`` so today's decision uses only settled funding prints.
    """

    meta = StrategyMeta(
        name="funding_rate_carry",
        family="funding_carry",
        kind=StrategyKind.CARRY,
        hypothesis=(
            "Structural long leverage demand in crypto perpetuals creates a persistent "
            "positive funding premium transferred from longs to delta-neutral short-perp / "
            "long-spot hedgers."
        ),
        free_params=("lookback_periods", "entry_threshold", "exit_threshold", "allow_reverse"),
        target_regimes=("bull", "bear", "sideways"),
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "lookback_periods": (3, 9, 21, 45),
            "entry_threshold": (0.0, 0.00003, 0.00007),
            "exit_threshold": (-0.00005, 0.0),
            "allow_reverse": (False,),
        }

    def generate_signals(self, data: pd.DataFrame, params: Mapping[str, Any]) -> pd.Series:
        lb = int(params["lookback_periods"])
        entry_thr = float(params["entry_threshold"])
        exit_thr = float(params["exit_threshold"])
        allow_rev = bool(params.get("allow_reverse", False))

        rate = data["funding_rate"].astype(np.float64)
        avg = rate.rolling(lb, min_periods=lb).mean().to_numpy(dtype=np.float64)

        raw = np.zeros(len(data), dtype=np.float64)
        cur = 0.0
        for i in range(len(data)):
            a = avg[i]
            if not np.isfinite(a):
                continue
            if cur == 0.0:
                if a > entry_thr:
                    cur = 1.0
                elif allow_rev and a < -entry_thr:
                    cur = -1.0
            elif cur > 0.0:
                if a < exit_thr:
                    cur = -1.0 if (allow_rev and a < -entry_thr) else 0.0
            else:
                if a > -exit_thr:
                    cur = 1.0 if a > entry_thr else 0.0
            raw[i] = cur

        return shift_and_clip(raw, data.index, max_abs=1.0)
