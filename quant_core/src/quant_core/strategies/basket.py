"""Rodada 2: Native Multi-Asset Basket Strategies (Zero Coin Cherry-Picking).

Applies ONE parsimonious deterministic rule simultaneously across the entire
liquid 15-coin universe with per-asset causal volatility targeting:
* 1 hypothesis instead of 15 (dramatically lowering multiple-testing noise).
* ~10x-15x larger OOS trade sample size.
* Cleaner parameter plateaus and higher diversification inside each strategy.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from ..domain.strategy import Strategy, StrategyKind, StrategyMeta
from .base_helpers import shift_and_clip
from .cross_sectional import _align_close_matrix, _build_neutral_weights
from .crypto_microstructure import (
    AsymmetricCryptoTrendStrategy,
    FundingExtremeContrarianStrategy,
    OIDivergenceTrendStrategy,
)
from .trend_following import DonchianTrendStrategy, TSMomentumStrategy


class MultiAssetBasketAdapter:
    """Wraps any single-asset directional Strategy into a native multi-asset basket."""

    def __init__(
        self,
        base_strategy: Strategy,
        *,
        name: str,
        param_override: Mapping[str, Sequence[Any]] | None = None,
    ) -> None:
        self._base = base_strategy
        self._param_override = param_override
        self.meta = StrategyMeta(
            name=name,
            family=base_strategy.meta.family,
            kind=StrategyKind.CROSS_SECTIONAL,
            hypothesis=f"[15-Asset Equal-Risk Basket] {base_strategy.meta.hypothesis}",
            free_params=base_strategy.meta.free_params,
            target_regimes=base_strategy.meta.target_regimes,
            version="2.0.0",
        )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        if self._param_override is not None:
            return self._param_override
        return self._base.param_space()

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        syms = sorted(data)
        if not syms:
            return {}
        per_asset_cap = 1.0 / len(syms)
        out: dict[str, pd.Series] = {}
        for s in syms:
            sig = self._base.generate_signals(data[s], params)
            assert isinstance(sig, pd.Series)
            out[s] = (sig * per_asset_cap).astype(np.float64)
        return out


class XSFundingSpreadV2Strategy:
    """Refined dollar-neutral funding spread strategy (EMA smoothing + slower rebalance plateau)."""

    meta = StrategyMeta(
        name="xs_funding_spread_v2",
        family="cross_sectional",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Cross-sectionally shorting perpetuals with persistently high EMA funding and "
            "buying those with the lowest funding earns structural carry spread while fading "
            "overcrowded altcoin positioning dollar-neutrally with low turnover."
        ),
        free_params=("funding_ema", "k", "rebalance_every"),
        target_regimes=("bull", "bear", "sideways"),
        version="2.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "funding_ema": (14, 28, 45),
            "k": (3, 4),
            "rebalance_every": (5, 10, 15),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        span = int(params["funding_ema"])
        k = int(params["k"])
        reb = int(params["rebalance_every"])

        syms, common, close = _align_close_matrix(data)
        if close.size == 0:
            return {s: pd.Series(dtype=np.float64) for s in syms}

        f_cols = []
        for s in syms:
            df_s = data[s].loc[common]
            if "funding_rate" in df_s.columns:
                f_cols.append(df_s["funding_rate"].fillna(0.0).to_numpy(dtype=np.float64))
            else:
                f_cols.append(np.zeros(len(common), dtype=np.float64))
        f_mat = pd.DataFrame(np.column_stack(f_cols), index=common, columns=syms)
        f_score = f_mat.ewm(span=span, adjust=False, min_periods=max(5, span // 2)).mean().to_numpy(dtype=np.float64)

        c_df = pd.DataFrame(close, index=common, columns=syms)
        vol = c_df.pct_change().fillna(0.0).rolling(30, min_periods=20).std(ddof=1).to_numpy(dtype=np.float64)

        raw_w = _build_neutral_weights(f_score, vol, k=k, rebalance_every=reb, invert=True)
        return {s: shift_and_clip(raw_w[:, j], common, max_abs=0.5) for j, s in enumerate(syms)}


ROUND2_BASKET_STRATEGIES = (
    MultiAssetBasketAdapter(
        AsymmetricCryptoTrendStrategy(),
        name="basket_asymmetric_trend",
        param_override={
            "fast_ema": (15, 25),
            "slow_ema": (60, 100, 150),
            "breakout_window": (15, 30),
            "vol_window": (30,),
        },
    ),
    MultiAssetBasketAdapter(
        TSMomentumStrategy(),
        name="basket_ts_momentum",
        param_override={
            "lookback": (20, 45, 90),
            "entry_z": (0.5, 1.0, 1.5),
            "vol_window": (30,),
        },
    ),
    MultiAssetBasketAdapter(
        DonchianTrendStrategy(),
        name="basket_donchian_trend",
        param_override={
            "entry_window": (20, 40, 80),
            "exit_ratio": (0.5, 1.0),
            "trend_filter_window": (0, 120),
            "vol_window": (30,),
        },
    ),
    MultiAssetBasketAdapter(
        OIDivergenceTrendStrategy(),
        name="basket_oi_confirmed_trend",
        param_override={
            "price_window": (20, 50, 90),
            "oi_window": (10, 25),
            "oi_min_change": (0.0, 0.02),
            "vol_window": (30,),
        },
    ),
    MultiAssetBasketAdapter(
        FundingExtremeContrarianStrategy(),
        name="basket_funding_contrarian",
        param_override={
            "funding_avg_bars": (6, 14),
            "z_window": (90, 180),
            "z_threshold": (1.8, 2.4),
            "hold_bars": (5, 12),
        },
    ),
    XSFundingSpreadV2Strategy(),
)
