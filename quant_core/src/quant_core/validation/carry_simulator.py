"""Delta-Neutral Funding Carry Simulator with Real Spot-Perp Basis & Margin Accounting.

Fixes the three blind spots documented in Econofisica's Week 2 carry report:
1. **Real Basis Risk:** aligns historical perp and spot closes (strictly backward
   as-of, zero look-ahead) so basis widening/narrowing flows through mark-to-market equity.
2. **Real Capital Efficiency:** models spot notional + short-perp collateral
   (``capital_efficiency = 1 / (1 + 1 / perp_leverage)``), preventing phantom
   free-leverage APR inflation.
3. **Short-Leg Liquidation Risk:** flags if a perp rally breaches maintenance
   margin on the short perp leg (even when hedged by spot, exchange margin is isolated).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from ..domain.costs import (
    CRYPTO_PERP_DEFAULT_COSTS,
    CRYPTO_SPOT_DEFAULT_COSTS,
    CostModel,
    ExecutionLiquidity,
)


@dataclass
class CarrySimulationResult:
    symbol: str = ""
    n_periods: int = 0
    n_changes: int = 0
    exposure: float = 0.0
    capital_efficiency: float = 1.0
    gross_funding_pct: float = 0.0
    basis_pnl_pct: float = 0.0
    cost_pct: float = 0.0
    net_return_pct: float = 0.0
    net_apr_pct: float = 0.0
    sharpe: float = 0.0
    sharpe_per_obs: float = 0.0
    sortino: float = 0.0
    max_drawdown_pct: float = 0.0
    win_rate: float = 0.0
    max_adverse_perp_rally_pct: float = 0.0
    short_leg_margin_breach: bool = False
    used_real_basis: bool = False
    bar_returns: pd.Series | None = field(default=None, repr=False)
    equity: pd.Series | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "n_periods": self.n_periods,
            "n_changes": self.n_changes,
            "exposure": round(self.exposure, 4),
            "capital_efficiency": round(self.capital_efficiency, 4),
            "gross_funding_pct": round(self.gross_funding_pct, 4),
            "basis_pnl_pct": round(self.basis_pnl_pct, 4),
            "cost_pct": round(self.cost_pct, 4),
            "net_return_pct": round(self.net_return_pct, 4),
            "net_apr_pct": round(self.net_apr_pct, 4),
            "sharpe": round(self.sharpe, 4),
            "sharpe_per_obs": round(self.sharpe_per_obs, 6),
            "sortino": round(self.sortino, 4),
            "max_drawdown_pct": round(self.max_drawdown_pct, 4),
            "win_rate": round(self.win_rate, 4),
            "max_adverse_perp_rally_pct": round(self.max_adverse_perp_rally_pct, 2),
            "short_leg_margin_breach": self.short_leg_margin_breach,
            "used_real_basis": self.used_real_basis,
        }


def simulate_carry(
    funding_df: pd.DataFrame,
    positions: pd.Series,
    *,
    perp_df: pd.DataFrame | None = None,
    spot_df: pd.DataFrame | None = None,
    symbol: str = "",
    perp_cost_model: CostModel = CRYPTO_PERP_DEFAULT_COSTS,
    spot_cost_model: CostModel = CRYPTO_SPOT_DEFAULT_COSTS,
    liquidity: ExecutionLiquidity = ExecutionLiquidity.TAKER,
    perp_leverage: float = 2.0,
    margin_mode: str = "isolated",  # "isolated" | "portfolio_margin" (Coin-M / UTA cross-collateralized)
    maintenance_margin_ratio: float = 0.05,
    stress_multiplier: float = 1.0,
    keep_curves: bool = True,
) -> CarrySimulationResult:
    """Simulate a delta-neutral carry strategy over historical funding settlements.

    Position convention:
      ``+1.0`` = long spot + short perp (receives positive funding)
      ``-1.0`` = short spot + long perp (receives negative funding)
      `` 0.0`` = flat

    Margin modes:
      * ``isolated``: spot + isolated USDT perp margin (rally > 1/lev - mm triggers liquidation).
      * ``portfolio_margin``: Unified Trading Account / Coin-M where spot coin itself
        collateralizes the short perp (15% cash buffer -> cap_eff=0.85, zero directional
        rally liquidation since spot gain offsets short perp MtM 1:1).
    """
    if funding_df is None or len(funding_df) < 20:
        return CarrySimulationResult(symbol=symbol, n_periods=0 if funding_df is None else len(funding_df))

    idx = funding_df.index
    rates = funding_df["funding_rate"].to_numpy(dtype=np.float64)
    pos = positions.reindex(idx).fillna(0.0).to_numpy(dtype=np.float64)
    pos = np.clip(np.nan_to_num(pos, nan=0.0), -1.0, 1.0)
    n = len(idx)

    # Capital efficiency
    if margin_mode == "portfolio_margin":
        cap_eff = 0.85  # Spot collateralizes short perp + 15% safety buffer for basis swings
    else:
        cap_eff = 1.0 / (1.0 + 1.0 / max(float(perp_leverage), 1.0))

    # Align real spot-perp basis strictly backward as-of each funding settlement
    used_real_basis = False
    basis_pnl = np.zeros(n, dtype=np.float64)
    max_adverse_rally = 0.0
    margin_breach = False

    if perp_df is not None and spot_df is not None and len(perp_df) > 10 and len(spot_df) > 10:
        f_frame = pd.DataFrame({"timestamp": idx})
        p_close = pd.DataFrame({"timestamp": perp_df.index, "perp_close": perp_df["close"].to_numpy(dtype=np.float64)})
        s_close = pd.DataFrame({"timestamp": spot_df.index, "spot_close": spot_df["close"].to_numpy(dtype=np.float64)})
        merged = pd.merge_asof(f_frame, p_close, on="timestamp", direction="backward")
        merged = pd.merge_asof(merged, s_close, on="timestamp", direction="backward")

        pc = merged["perp_close"].to_numpy(dtype=np.float64)
        sc = merged["spot_close"].to_numpy(dtype=np.float64)
        valid_b = np.isfinite(pc) & np.isfinite(sc) & (sc > 0.0)
        if np.mean(valid_b) > 0.80:
            used_real_basis = True
            basis = np.where(valid_b, (pc - sc) / np.maximum(sc, 1e-12), np.nan)
            basis = pd.Series(basis).ffill().fillna(0.0).to_numpy(dtype=np.float64)
            dbasis = np.zeros(n, dtype=np.float64)
            dbasis[1:] = np.diff(basis)
            # Holding +1 (long spot, short perp): if perp rises relative to spot (dbasis > 0), MtM loses
            basis_pnl = -pos * dbasis

            # Short perp leg liquidation check
            # In portfolio_margin / Coin-M, spot appreciation offsets short perp MtM 1:1 (only extreme basis >15% threatens margin).
            liq_threshold = (1.0 / max(float(perp_leverage), 1.0)) - maintenance_margin_ratio
            entry_perp = np.nan
            for i in range(n):
                if pos[i] > 0.0 and np.isfinite(pc[i]):
                    if not np.isfinite(entry_perp):
                        entry_perp = pc[i]
                    rally = (pc[i] - entry_perp) / max(entry_perp, 1e-12)
                    if rally > max_adverse_rally:
                        max_adverse_rally = float(rally)
                    if margin_mode == "portfolio_margin":
                        if abs(basis[i]) >= 0.15:
                            margin_breach = True
                    elif rally >= liq_threshold:
                        margin_breach = True
                else:
                    entry_perp = np.nan

    # 2-leg entry/exit costs (perp + spot) per unit change in position
    perp_one_way = perp_cost_model.one_way_cost(
        liquidity=liquidity, stress_multiplier=stress_multiplier
    ).total_one_way
    spot_one_way = spot_cost_model.one_way_cost(
        liquidity=liquidity, stress_multiplier=stress_multiplier
    ).total_one_way
    two_leg_change_cost = perp_one_way + spot_one_way

    dpos = np.abs(np.diff(np.concatenate(([0.0], pos))))
    gross_fund = pos * rates
    cost = dpos * two_leg_change_cost
    # Scale returns to total equity deployed (spot + perp collateral)
    net = (gross_fund + basis_pnl - cost) * cap_eff

    eq = np.cumprod(1.0 + np.clip(net, -0.999, 10.0))
    diffs_h = np.diff(idx.as_unit("ns").asi8) / (3600.0 * 1e9)
    med_h = float(np.median(diffs_h)) if diffs_h.size else 8.0
    periods_per_year = (365.0 * 24.0) / max(med_h, 1.0)

    sd = float(np.std(net, ddof=1))
    mean = float(np.mean(net))
    sr_obs = (mean / sd) if sd > 1e-15 else 0.0
    sharpe = sr_obs * math.sqrt(periods_per_year)
    down = net[net < 0.0]
    dstd = float(np.sqrt(np.mean(down**2))) if down.size >= 3 else sd
    sortino = (mean / dstd * math.sqrt(periods_per_year)) if dstd > 1e-15 else 0.0

    peak = np.maximum.accumulate(np.maximum(eq, 1e-12))
    max_dd = float(np.max((peak - eq) / peak) * 100.0)
    years = n / periods_per_year
    tot_ret = float((eq[-1] - 1.0) * 100.0)
    apr = (tot_ret / years) if years > 1e-9 else 0.0

    return CarrySimulationResult(
        symbol=symbol,
        n_periods=n,
        n_changes=int(np.sum(dpos > 1e-12)),
        exposure=float(np.mean(np.abs(pos) > 1e-12)),
        capital_efficiency=cap_eff,
        gross_funding_pct=float(np.sum(gross_fund) * cap_eff * 100.0),
        basis_pnl_pct=float(np.sum(basis_pnl) * cap_eff * 100.0),
        cost_pct=float(np.sum(cost) * cap_eff * 100.0),
        net_return_pct=tot_ret,
        net_apr_pct=apr,
        sharpe=float(sharpe),
        sharpe_per_obs=float(sr_obs),
        sortino=float(sortino),
        max_drawdown_pct=max_dd,
        win_rate=float(np.mean(net > 0.0)),
        max_adverse_perp_rally_pct=max_adverse_rally * 100.0,
        short_leg_margin_breach=margin_breach,
        used_real_basis=used_real_basis,
        bar_returns=pd.Series(net, index=idx, name="carry_return") if keep_curves else None,
        equity=pd.Series(eq, index=idx, name="carry_equity") if keep_curves else None,
    )
