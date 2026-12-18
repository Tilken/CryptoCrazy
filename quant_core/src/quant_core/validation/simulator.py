"""Deterministic Simulator for Directional and Cross-Sectional Strategies.

Key improvements over Econofisica legacy backtesters:
* Uses **real historical funding rate series** aligned by exact UTC timestamps
  (sums multiple 8h settlements inside a 1d bar; zero flat-constant distortion).
* Explicit **maker/taker** fees, **volatility-scaled slippage** (using lagged
  intrabar range to avoid look-ahead), and configurable **cost stress multiplier**
  (1.0x, 1.5x, 2.0x).
* Explicit liquidation halt if equity hits <= 0.
* Built-in causal Bull / Bear / Sideways regime breakdown.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Mapping

import numpy as np
import pandas as pd

from ..domain.costs import (
    CRYPTO_PERP_DEFAULT_COSTS,
    CostModel,
    ExecutionLiquidity,
)
from ..domain.market_data import Timeframe
from .regimes import RegimeMetrics, classify_regimes, compute_regime_breakdown


@dataclass(frozen=True)
class TradeRecord:
    symbol: str
    side: str              # "long" | "short"
    entry_time: str
    exit_time: str
    entry_price: float
    exit_price: float
    net_return_pct: float
    bars_held: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "side": self.side,
            "entry_time": self.entry_time,
            "exit_time": self.exit_time,
            "entry_price": round(self.entry_price, 6),
            "exit_price": round(self.exit_price, 6),
            "net_return_pct": round(self.net_return_pct, 4),
            "bars_held": self.bars_held,
        }


@dataclass
class SimulationResult:
    n_bars: int = 0
    n_trades: int = 0
    trades_per_year: float = 0.0
    total_return_pct: float = 0.0
    cagr_pct: float = 0.0
    sharpe: float = 0.0
    sharpe_per_obs: float = 0.0
    sortino: float = 0.0
    calmar: float = 0.0
    max_drawdown_pct: float = 0.0
    profit_factor: float = 0.0
    win_rate: float = 0.0
    exposure: float = 0.0
    annual_turnover: float = 0.0
    gross_return_pct: float = 0.0
    fee_and_slippage_pct: float = 0.0
    funding_cost_pct: float = 0.0
    used_historical_funding: bool = False
    liquidated: bool = False
    regime_metrics: dict[str, RegimeMetrics] = field(default_factory=dict)
    bar_returns: pd.Series | None = field(default=None, repr=False)
    equity: pd.Series | None = field(default=None, repr=False)
    trades: list[TradeRecord] = field(default_factory=list, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "n_bars": self.n_bars,
            "n_trades": self.n_trades,
            "trades_per_year": round(self.trades_per_year, 2),
            "total_return_pct": round(self.total_return_pct, 4),
            "cagr_pct": round(self.cagr_pct, 4),
            "sharpe": round(self.sharpe, 4),
            "sharpe_per_obs": round(self.sharpe_per_obs, 6),
            "sortino": round(self.sortino, 4),
            "calmar": round(self.calmar, 4),
            "max_drawdown_pct": round(self.max_drawdown_pct, 4),
            "profit_factor": round(self.profit_factor, 4),
            "win_rate": round(self.win_rate, 4),
            "exposure": round(self.exposure, 4),
            "annual_turnover": round(self.annual_turnover, 2),
            "gross_return_pct": round(self.gross_return_pct, 4),
            "fee_and_slippage_pct": round(self.fee_and_slippage_pct, 4),
            "funding_cost_pct": round(self.funding_cost_pct, 4),
            "used_historical_funding": self.used_historical_funding,
            "liquidated": self.liquidated,
            "regime_metrics": {k: v.to_dict() for k, v in self.regime_metrics.items()},
        }


def apply_rebalance_band(
    pos: np.ndarray,
    *,
    band: float = 0.08,
    grid: float = 0.05,
) -> np.ndarray:
    """Suppress micro-rebalancing churn from continuous volatility targeting."""
    p = np.asarray(pos, dtype=np.float64)
    out = np.zeros_like(p)
    cur = 0.0
    for i in range(p.size):
        tgt = float(p[i])
        if np.sign(tgt) != np.sign(cur) or abs(tgt - cur) > band:
            cur = float(np.round(tgt / grid) * grid) if grid > 0 else tgt
        out[i] = cur
    return out


def align_funding_to_bars(
    bar_index: pd.DatetimeIndex,
    funding_df: pd.DataFrame,
    bar_seconds: int,
) -> np.ndarray:
    """Map exact historical funding settlement events onto each OHLCV bar.

    A funding settlement at timestamp ``t_f`` falls into bar ``i`` covering
    ``[bar_index[i], bar_index[i] + bar_seconds)``. Multiple settlements inside
    a 1d bar (e.g. three 8h settlements) are summed onto that bar.
    """
    n = len(bar_index)
    out = np.zeros(n, dtype=np.float64)
    if n == 0 or funding_df is None or len(funding_df) == 0:
        return out

    bar_starts = bar_index.as_unit("ns").asi8
    bar_ends = bar_starts + int(bar_seconds) * 1_000_000_000

    f_ts = funding_df.index.as_unit("ns").asi8
    f_rates = funding_df["funding_rate"].to_numpy(dtype=np.float64)

    # For each funding timestamp, find rightmost bar start <= f_ts
    idx = np.searchsorted(bar_starts, f_ts, side="right") - 1
    valid = (idx >= 0) & (idx < n)
    idx_v = idx[valid]
    f_ts_v = f_ts[valid]
    f_r_v = f_rates[valid]
    in_bar = f_ts_v < bar_ends[idx_v]
    np.add.at(out, idx_v[in_bar], f_r_v[in_bar])
    return out


def _trade_stats(
    pos: np.ndarray,
    net_returns: np.ndarray,
    *,
    index: pd.DatetimeIndex | None = None,
    close: np.ndarray | None = None,
    symbol: str = "",
    collect_records: bool = False,
) -> tuple[int, np.ndarray, list[TradeRecord]]:
    """Group contiguous same-sign exposure intervals into discrete trades."""
    n = pos.size
    sign = np.sign(pos)
    pnls: list[float] = []
    records: list[TradeRecord] = []
    i = 0
    while i < n:
        if sign[i] == 0.0:
            i += 1
            continue
        cur = sign[i]
        acc = 1.0
        j = i
        while j < n and sign[j] == cur:
            acc *= 1.0 + max(net_returns[j], -0.9999)
            j += 1
        pnl = acc - 1.0
        pnls.append(pnl)
        if collect_records and index is not None and close is not None:
            entry_idx = max(0, i - 1)
            exit_idx = min(n - 1, j - 1)
            records.append(
                TradeRecord(
                    symbol=symbol,
                    side="long" if cur > 0 else "short",
                    entry_time=index[i].strftime("%Y-%m-%dT%H:%MZ"),
                    exit_time=index[exit_idx].strftime("%Y-%m-%dT%H:%MZ"),
                    entry_price=float(close[entry_idx]),
                    exit_price=float(close[exit_idx]),
                    net_return_pct=float(pnl * 100.0),
                    bars_held=int(j - i),
                )
            )
        i = j
    return len(pnls), np.asarray(pnls, dtype=np.float64), records


def _summarize_returns(
    index: pd.DatetimeIndex,
    net: np.ndarray,
    gross: np.ndarray,
    cost: np.ndarray,
    fund: np.ndarray,
    dpos: np.ndarray,
    pos_active: np.ndarray,
    n_trades: int,
    trade_pnls: np.ndarray,
    bars_per_year: float,
    *,
    used_historical_funding: bool,
    regimes: pd.Series | None = None,
    keep_curves: bool = True,
    trades: list[TradeRecord] | None = None,
) -> SimulationResult:
    n = net.size
    if n < 2:
        return SimulationResult(n_bars=n, used_historical_funding=used_historical_funding)

    # Check liquidation (equity <= 0)
    eq = np.empty(n, dtype=np.float64)
    cur_eq = 1.0
    liquidated = False
    eff_net = net.copy()
    for i in range(n):
        if liquidated:
            eff_net[i] = 0.0
            eq[i] = 0.0
            continue
        cur_eq *= 1.0 + eff_net[i]
        if cur_eq <= 0.0:
            cur_eq = 0.0
            liquidated = True
        eq[i] = cur_eq

    total_ret = float((eq[-1] - 1.0) * 100.0)
    years = n / max(bars_per_year, 1e-9)
    cagr = (
        float(((max(eq[-1], 0.0)) ** (1.0 / years) - 1.0) * 100.0)
        if years > 1e-6 and eq[-1] > 0.0
        else (-100.0 if liquidated else 0.0)
    )

    sd = float(np.std(eff_net, ddof=1))
    mean = float(np.mean(eff_net))
    sr_obs = (mean / sd) if sd > 1e-15 else 0.0
    sharpe = sr_obs * math.sqrt(bars_per_year)

    down = eff_net[eff_net < 0.0]
    dstd = float(np.sqrt(np.mean(down**2))) if down.size >= 3 else sd
    sortino = (mean / dstd * math.sqrt(bars_per_year)) if dstd > 1e-15 else 0.0

    peak = np.maximum.accumulate(np.maximum(eq, 1e-12))
    max_dd = float(np.max((peak - eq) / peak) * 100.0)
    calmar = (cagr / max_dd) if max_dd > 1e-6 else 0.0

    if trade_pnls.size > 0:
        wins = float(trade_pnls[trade_pnls > 0.0].sum())
        losses = float(-trade_pnls[trade_pnls < 0.0].sum())
        pf = (wins / losses) if losses > 1e-15 else (float(wins) if wins > 0 else 0.0)
        wr = float(np.mean(trade_pnls > 0.0))
    else:
        pf, wr = 0.0, 0.0

    ret_series = pd.Series(eff_net, index=index, name="bar_return")
    eq_series = pd.Series(eq, index=index, name="equity")
    reg_metrics = (
        compute_regime_breakdown(ret_series, regimes, bars_per_year)
        if regimes is not None
        else {}
    )

    return SimulationResult(
        n_bars=n,
        n_trades=n_trades,
        trades_per_year=float(n_trades / years) if years > 1e-9 else 0.0,
        total_return_pct=total_ret,
        cagr_pct=cagr,
        sharpe=float(sharpe),
        sharpe_per_obs=float(sr_obs),
        sortino=float(sortino),
        calmar=float(calmar),
        max_drawdown_pct=max_dd,
        profit_factor=pf,
        win_rate=wr,
        exposure=float(np.mean(pos_active)),
        annual_turnover=float(np.sum(dpos) / years) if years > 1e-9 else 0.0,
        gross_return_pct=float(np.sum(gross) * 100.0),
        fee_and_slippage_pct=float(np.sum(cost) * 100.0),
        funding_cost_pct=float(np.sum(fund) * 100.0),
        used_historical_funding=used_historical_funding,
        liquidated=liquidated,
        regime_metrics=reg_metrics,
        bar_returns=ret_series if keep_curves else None,
        equity=eq_series if keep_curves else None,
        trades=trades or [],
    )


def simulate_directional(
    df: pd.DataFrame,
    positions: pd.Series,
    timeframe: Timeframe | str,
    *,
    cost_model: CostModel = CRYPTO_PERP_DEFAULT_COSTS,
    funding_df: pd.DataFrame | None = None,
    fallback_funding_8h: float = 0.0,
    liquidity: ExecutionLiquidity = ExecutionLiquidity.TAKER,
    stress_multiplier: float = 1.0,
    rebalance_band: float = 0.08,
    position_grid: float = 0.05,
    trading_days_per_year: float = 365.0,
    compute_regimes: bool = True,
    keep_curves: bool = True,
    symbol: str = "",
    collect_trades: bool = False,
) -> SimulationResult:
    """Simulate a single-asset causal position series with real funding & dynamic costs."""
    tf = Timeframe.parse(timeframe)
    bars_per_year = tf.bars_per_year(trading_days_per_year)
    if len(df) < 10:
        return SimulationResult(n_bars=len(df))

    pos_aligned = positions.reindex(df.index).fillna(0.0).to_numpy(dtype=np.float64)
    pos_aligned = np.clip(np.nan_to_num(pos_aligned, nan=0.0, posinf=0.0, neginf=0.0), -1.0, 1.0)
    if rebalance_band > 0.0:
        pos_aligned = apply_rebalance_band(pos_aligned, band=rebalance_band, grid=position_grid)

    close = df["close"].to_numpy(dtype=np.float64)
    high = df["high"].to_numpy(dtype=np.float64)
    low = df["low"].to_numpy(dtype=np.float64)
    pct = np.zeros_like(close)
    pct[1:] = np.diff(close) / np.maximum(close[:-1], 1e-12)

    # Lagged intrabar range proxy for volatility-scaled slippage (strictly causal)
    bar_range = (high - low) / np.maximum(close, 1e-12)
    lag_vol = np.zeros_like(bar_range)
    lag_vol[1:] = bar_range[:-1]

    dpos = np.abs(np.diff(np.concatenate(([0.0], pos_aligned))))
    cost_arr = np.zeros(len(df), dtype=np.float64)
    for i in range(len(df)):
        if dpos[i] > 1e-12:
            cb = cost_model.one_way_cost(
                liquidity=liquidity,
                bar_volatility=float(lag_vol[i]),
                stress_multiplier=stress_multiplier,
            )
            cost_arr[i] = dpos[i] * cb.total_one_way

    used_hist_funding = funding_df is not None and len(funding_df) > 0
    if used_hist_funding:
        fund_rates = align_funding_to_bars(df.index, funding_df, tf.seconds)
    else:
        fund_rates = np.full(len(df), float(fallback_funding_8h) * (tf.seconds / 28_800.0), dtype=np.float64)

    fund_arr = np.array(
        [cost_model.funding_cashflow_rate(pos_aligned[i], fund_rates[i]) for i in range(len(df))],
        dtype=np.float64,
    )
    gross = pos_aligned * pct
    net = gross - cost_arr - fund_arr

    n_trades, trade_pnls, trade_records = _trade_stats(
        pos_aligned,
        net,
        index=df.index,
        close=close,
        symbol=symbol,
        collect_records=collect_trades,
    )
    regimes = classify_regimes(df["close"], tf) if compute_regimes else None

    return _summarize_returns(
        df.index,
        net,
        gross,
        cost_arr,
        fund_arr,
        dpos,
        np.abs(pos_aligned) > 1e-12,
        n_trades,
        trade_pnls,
        bars_per_year,
        used_historical_funding=used_hist_funding,
        regimes=regimes,
        keep_curves=keep_curves,
        trades=trade_records,
    )


def simulate_cross_sectional(
    panels: Mapping[str, pd.DataFrame],
    positions_map: Mapping[str, pd.Series],
    timeframe: Timeframe | str,
    *,
    cost_model: CostModel = CRYPTO_PERP_DEFAULT_COSTS,
    funding_map: Mapping[str, pd.DataFrame] | None = None,
    liquidity: ExecutionLiquidity = ExecutionLiquidity.TAKER,
    stress_multiplier: float = 1.0,
    rebalance_band: float = 0.05,
    position_grid: float = 0.02,
    trading_days_per_year: float = 365.0,
    benchmark_symbol: str | None = None,
    keep_curves: bool = True,
    collect_trades: bool = False,
) -> SimulationResult:
    """Simulate a multi-asset cross-sectional portfolio with per-asset historical funding."""
    syms = sorted(s for s in panels if s in positions_map)
    if len(syms) < 2:
        return SimulationResult(n_bars=0)

    tf = Timeframe.parse(timeframe)
    bars_per_year = tf.bars_per_year(trading_days_per_year)

    common = panels[syms[0]].index
    for s in syms[1:]:
        common = common.intersection(panels[s].index)
    common = common.sort_values()
    if len(common) < 20:
        return SimulationResult(n_bars=len(common))

    n = len(common)
    gross_tot = np.zeros(n, dtype=np.float64)
    cost_tot = np.zeros(n, dtype=np.float64)
    fund_tot = np.zeros(n, dtype=np.float64)
    dpos_tot = np.zeros(n, dtype=np.float64)
    gross_exp = np.zeros(n, dtype=np.float64)
    total_trades = 0
    all_trade_pnls: list[np.ndarray] = []
    all_trade_records: list[TradeRecord] = []
    used_hist_any = False

    # Normalize total gross exposure <= 1.0 across legs on every bar
    raw_pos = np.column_stack(
        [
            positions_map[s].reindex(common).fillna(0.0).to_numpy(dtype=np.float64)
            for s in syms
        ]
    )
    raw_pos = np.nan_to_num(raw_pos, nan=0.0, posinf=0.0, neginf=0.0)
    gross_sum = np.sum(np.abs(raw_pos), axis=1, keepdims=True)
    scale = np.where(gross_sum > 1.0, 1.0 / np.maximum(gross_sum, 1e-12), 1.0)
    norm_pos = raw_pos * scale

    for j, s in enumerate(syms):
        df_s = panels[s].loc[common]
        pos_s = norm_pos[:, j]
        if rebalance_band > 0.0:
            pos_s = apply_rebalance_band(pos_s, band=rebalance_band, grid=position_grid)
        close = df_s["close"].to_numpy(dtype=np.float64)
        high = df_s["high"].to_numpy(dtype=np.float64)
        low = df_s["low"].to_numpy(dtype=np.float64)
        pct = np.zeros_like(close)
        pct[1:] = np.diff(close) / np.maximum(close[:-1], 1e-12)
        bar_range = (high - low) / np.maximum(close, 1e-12)
        lag_vol = np.zeros_like(bar_range)
        lag_vol[1:] = bar_range[:-1]

        dpos = np.abs(np.diff(np.concatenate(([0.0], pos_s))))
        c_arr = np.zeros(n, dtype=np.float64)
        for i in range(n):
            if dpos[i] > 1e-12:
                cb = cost_model.one_way_cost(
                    liquidity=liquidity,
                    bar_volatility=float(lag_vol[i]),
                    stress_multiplier=stress_multiplier,
                )
                c_arr[i] = dpos[i] * cb.total_one_way

        f_df = funding_map.get(s) if funding_map else None
        if f_df is not None and len(f_df) > 0:
            used_hist_any = True
            f_rates = align_funding_to_bars(common, f_df, tf.seconds)
        else:
            f_rates = np.zeros(n, dtype=np.float64)
        f_arr = np.array(
            [cost_model.funding_cashflow_rate(pos_s[i], f_rates[i]) for i in range(n)],
            dtype=np.float64,
        )
        g_arr = pos_s * pct
        n_arr = g_arr - c_arr - f_arr

        gross_tot += g_arr
        cost_tot += c_arr
        fund_tot += f_arr
        dpos_tot += dpos
        gross_exp += np.abs(pos_s)
        nt, pnls, recs = _trade_stats(
            pos_s,
            n_arr,
            index=common,
            close=close,
            symbol=s,
            collect_records=collect_trades,
        )
        total_trades += nt
        if pnls.size > 0:
            all_trade_pnls.append(pnls)
        if recs:
            all_trade_records.extend(recs)

    net_tot = gross_tot - cost_tot - fund_tot
    merged_pnls = np.concatenate(all_trade_pnls) if all_trade_pnls else np.array([], dtype=np.float64)
    all_trade_records.sort(key=lambda tr: tr.entry_time)

    bench = benchmark_symbol if (benchmark_symbol in panels) else ("BTC" if "BTC" in panels else syms[0])
    regimes = classify_regimes(panels[bench].loc[common, "close"], tf)

    return _summarize_returns(
        common,
        net_tot,
        gross_tot,
        cost_tot,
        fund_tot,
        dpos_tot,
        gross_exp > 1e-12,
        total_trades,
        merged_pnls,
        bars_per_year,
        used_historical_funding=used_hist_any,
        regimes=regimes,
        keep_curves=keep_curves,
        trades=all_trade_records,
    )
