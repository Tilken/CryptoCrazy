"""
src/backtester.py - Motor de Backtest: Simulação linha a linha com Fees, IL e Rebalanceamento.

Roda a simulação LP Long-Only; aplica StrategyConfig; retorna equity, ROI, DD, Sharpe (simplificado).
"""

from typing import Optional

import numpy as np
import pandas as pd

from config import (
    DAYS_PER_YEAR,
    FEE_TIER_DEFAULT,
    GAS_COST_REBALANCE,
    HURST_WINDOW,
    INITIAL_CAPITAL,
    SLIPPAGE_BPS,
)
from src.math_core import UniswapPosition
from src.strategy import StrategyConfig


def _hurst_exponent(series: np.ndarray) -> float:
    """Expoente de Hurst sobre retornos logarítmicos. Retorna 0.5 se insuficiente."""
    arr = np.asarray(series, dtype=float)
    arr = arr[~np.isnan(arr)]
    if len(arr) < 2:
        return 0.5
    log_ret = np.diff(np.log(arr))
    n = len(log_ret)
    if n < 100:
        return 0.5
    lags = [2, 4, 8, 16, 32, 64, 128]
    lags = [x for x in lags if 2 <= x <= n // 2]
    if len(lags) < 2:
        lags = list(range(2, min(20, n // 2 + 1), 2))
    log_n, log_rs = [], []
    for lag in lags:
        n_blocks = n // lag
        if n_blocks < 2:
            continue
        rs_list = []
        for b in range(n_blocks):
            start = b * lag
            block = log_ret[start : start + lag]
            if len(block) < 2:
                continue
            mean_b = np.mean(block)
            y = np.cumsum(block - mean_b)
            R = np.max(y) - np.min(y)
            S = np.std(block)
            if S <= 0 or np.isnan(S):
                continue
            rs_list.append(R / S)
        if rs_list:
            log_n.append(np.log(lag))
            log_rs.append(np.log(np.mean(rs_list)))
    if len(log_n) < 2:
        return 0.5
    slope = np.polyfit(log_n, log_rs, 1)[0]
    return float(np.clip(slope, 0.0, 1.0))


def _estimate_daily_volume_usd(tvl_usd: float, apy_pct: float, fee_tier: float) -> float:
    """Volume diário estimado: (APY/100)*TVL / fee_tier / 365."""
    if tvl_usd <= 0 or fee_tier <= 0:
        return 0.0
    return (apy_pct / 100.0) * tvl_usd / fee_tier / DAYS_PER_YEAR


def run_backtest(
    df: pd.DataFrame,
    strategy_config: StrategyConfig,
    initial_capital: float = INITIAL_CAPITAL,
    tvl_usd: float = 1_000_000,
    apy_pct: float = 10.0,
    pool_fee: float = FEE_TIER_DEFAULT,
) -> dict:
    """
    Executa backtest LP Long-Only.
    Retorna dict: equity_curve (Series), roi_pct, max_dd_pct, num_rebalances, sharpe_simplified, status.
    """
    if df is None or df.empty or "Close" not in df.columns or len(df) < 50:
        return {
            "equity_curve": None,
            "roi_pct": np.nan,
            "max_dd_pct": np.nan,
            "num_rebalances": 0,
            "sharpe_simplified": np.nan,
            "status": "Erro",
        }

    cfg = strategy_config
    # Fee tier dinâmico por categoria (STABLE 0.01%, CORRELATED 0.05%, BLUECHIP 0.30%)
    fee_tier = getattr(cfg, "fee_tier", pool_fee) if hasattr(cfg, "fee_tier") else pool_fee
    close = df["Close"].astype(float)
    daily_vol = _estimate_daily_volume_usd(tvl_usd, apy_pct, fee_tier)
    hourly_vol = daily_vol / 24.0

    first_price = close.iloc[0]
    lower = first_price * (1 - cfg.range_pct)
    upper = first_price * (1 + cfg.range_pct)

    position = UniswapPosition(first_price, lower, upper, initial_capital)
    cash = 0.0
    equity_list = []
    num_rebalances = 0
    last_rebalance_idx = -10**9
    close_vals = close.values

    for i in range(len(df)):
        price = close.iloc[i]

        fee_income = position.estimate_fee_income(
            volume=hourly_vol,
            pool_fee=fee_tier,
            tvl=tvl_usd,
        )
        cash += fee_income

        start_idx = max(0, i - HURST_WINDOW + 1)
        hurst_val = _hurst_exponent(close_vals[start_idx : i + 1])
        in_range = lower <= price <= upper
        out_beyond_buffer = (
            price <= lower * (1 - cfg.rebalance_buffer)
            or price >= upper * (1 + cfg.rebalance_buffer)
        )
        cooldown_ok = (i - last_rebalance_idx) >= cfg.cooldown_hours
        should_rebalance = (
            not in_range
            and out_beyond_buffer
            and (not cfg.use_hurst_for_rebalance or hurst_val > cfg.hurst_threshold)
            and cooldown_ok
        )

        if should_rebalance:
            val_out = position.calculate_current_value(price)
            current_equity = val_out + cash
            slippage_cost = current_equity * (SLIPPAGE_BPS / 10000.0)
            cash += val_out - GAS_COST_REBALANCE - slippage_cost
            num_rebalances += 1
            last_rebalance_idx = i
            lower = price * (1 - cfg.range_pct)
            upper = price * (1 + cfg.range_pct)
            position = UniswapPosition(price, lower, upper, initial_capital)
            cash -= initial_capital

        equity_list.append(position.calculate_current_value(price) + cash)

    equity_curve = pd.Series(equity_list, index=df.index)
    roi_pct = (equity_curve.iloc[-1] - equity_curve.iloc[0]) / equity_curve.iloc[0] * 100.0
    peak = equity_curve.expanding().max()
    dd = (equity_curve - peak) / peak.replace(0, np.nan) * 100.0
    max_dd_pct = float(dd.min()) if not dd.isna().all() else 0.0

    # Sharpe simplificado: retornos horários, anualizado
    ret = equity_curve.pct_change().dropna()
    if len(ret) > 1 and ret.std() > 0:
        sharpe_simplified = float(ret.mean() / ret.std() * np.sqrt(365 * 24))
    else:
        sharpe_simplified = np.nan

    return {
        "equity_curve": equity_curve,
        "roi_pct": float(roi_pct),
        "max_dd_pct": float(max_dd_pct),
        "num_rebalances": num_rebalances,
        "sharpe_simplified": sharpe_simplified,
        "status": "Sucesso",
    }
