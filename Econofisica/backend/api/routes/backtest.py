"""
Rota de Backtest.

Executa um backtest completo de uma estratégia em dados históricos.
Inclui P(win) por trade (TradeScorer) e métricas de calibração (Brier, ECE, bins).
"""
import logging
from typing import Optional
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.core.strategies import get_strategy
from backend.core.strategies.base import BaseStrategy
from backend.core.execution.bybit_client import public_client
from backend.core.probability.scorer import TradeScorer
from backend.core.probability.calibration import ProbabilityCalibrator
from backend.core.physics.features import PhysicsFeatures

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/backtest", tags=["backtest"])


def _backtest_physics_features(df_slice: pd.DataFrame, current_price: float, params: dict) -> dict:
    """Features físicas para TradeScorer no backtest."""
    close_arr = df_slice["close"].values.astype(float)
    if len(close_arr) < 20:
        return {
            "hurst": 0.5, "entropy": 0.5, "dfa_alpha": 0.5,
            "vol_ratio": 1.0, "regime_stability": 0.5, "levy_tail": 3.0,
            "kalman_deviation": 0.0,
        }
    returns_arr = np.diff(np.log(close_arr + 1e-10))

    hurst_window = int(params.get("hurst_window", 100))
    hurst_win = min(hurst_window, len(close_arr))
    hurst = BaseStrategy.hurst_exponent(close_arr[-hurst_win:])
    entropy = BaseStrategy.shannon_entropy(returns_arr[-min(50, len(returns_arr)):])

    dfa_alpha = 0.5
    vol_ratio = 1.0
    regime_stability = 0.5
    levy_tail = 3.0

    if len(returns_arr) >= 40:
        dfa_alpha = PhysicsFeatures.dfa(returns_arr)
    if len(close_arr) >= 65:
        vol_reg = PhysicsFeatures.volatility_regime(close_arr)
        vol_ratio = vol_reg.vol_ratio
    if len(close_arr) >= 30:
        ms_h = PhysicsFeatures.multi_scale_hurst(close_arr)
        regime_stability = ms_h.regime_stability
    if len(returns_arr) >= 20:
        levy_tail = PhysicsFeatures.levy_tail_index(returns_arr)

    # Novas features (astronomia/oceanografia)
    tsallis_entropy = 0.5
    psd_beta = 1.0
    if len(returns_arr) >= 10:
        tsallis_entropy = PhysicsFeatures.tsallis_entropy(returns_arr)
    if len(returns_arr) >= 32:
        psd_beta = PhysicsFeatures.psd_beta(returns_arr)

    q = float(params.get("process_noise", 0.001))
    r = float(params.get("measurement_noise", 0.1))
    k = float(params.get("k_threshold", 1.5))
    kalman_xs, _ = BaseStrategy.kalman_filter(close_arr, q, r)
    fair_price = kalman_xs[-1]
    kalman_std = max(np.std(close_arr[-20:]) * k, 1e-10)
    kalman_deviation = (current_price - fair_price) / kalman_std

    return {
        "hurst": hurst, "entropy": entropy, "dfa_alpha": dfa_alpha,
        "vol_ratio": vol_ratio, "regime_stability": regime_stability,
        "levy_tail": levy_tail, "kalman_deviation": kalman_deviation,
        "tsallis_entropy": tsallis_entropy,
        "lyapunov_exponent": 0.0,  # Omitido no backtest (custo alto por barra)
        "psd_beta": psd_beta,
    }


class BacktestRequest(BaseModel):
    symbol: str = Field(..., examples=["BTCUSDT"])
    timeframe: str = Field("1h", examples=["15m", "1h", "4h"])
    strategy: str = Field("kalman_fair", examples=["kalman_fair", "regime_filter", "combined"])
    strategy_params: dict = Field(default_factory=dict)
    capital: float = Field(1000.0, gt=0, description="Capital inicial em USDT")
    position_size: float = Field(100.0, gt=0)
    position_size_type: str = Field("fixed", examples=["fixed", "percent"])
    stop_loss_pct: float = Field(2.0, ge=0)
    take_profit_pct: float = Field(4.0, ge=0)
    limit: int = Field(500, ge=100, le=1000, description="Número de candles históricos")


def _compute_sharpe(returns: list, periods_per_year: int = 252) -> float:
    """Calcula Sharpe Ratio anualizado."""
    if len(returns) < 2:
        return 0.0
    r = np.array(returns)
    mean = np.mean(r)
    std = np.std(r, ddof=1)
    if std == 0:
        return 0.0
    return float((mean / std) * np.sqrt(periods_per_year))


def _compute_max_drawdown(equity_curve: list) -> float:
    """Calcula drawdown máximo em %."""
    if not equity_curve:
        return 0.0
    peak = equity_curve[0]
    max_dd = 0.0
    for val in equity_curve:
        if val > peak:
            peak = val
        dd = (peak - val) / peak * 100 if peak > 0 else 0
        max_dd = max(max_dd, dd)
    return round(max_dd, 2)


@router.post("/run")
async def run_backtest(req: BacktestRequest):
    """
    Executa backtest de uma estratégia em dados históricos.

    Retorna:
      - Lista de trades simulados
      - Equity curve
      - Métricas (Sharpe, drawdown, win rate, etc.)
    """
    # 1. Busca dados
    df = await public_client.get_klines(
        symbol=req.symbol.upper(),
        interval=req.timeframe,
        limit=req.limit,
    )
    if df.empty or len(df) < 100:
        raise HTTPException(status_code=404, detail=f"Dados insuficientes para {req.symbol}")

    df = df.reset_index(drop=False)
    prices = df["close"].values
    highs = df["high"].values
    lows = df["low"].values
    timestamps = df["timestamp"].values

    # 2. Inicializa estratégia e scorer
    try:
        strategy = get_strategy(req.strategy, req.strategy_params)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    scorer = TradeScorer()
    params = req.strategy_params or {}

    # 3. Simula
    capital = req.capital
    position = None
    trades = []
    equity_curve = [{"timestamp": int(timestamps[0]), "equity": capital}]
    trade_returns = []
    p_win_predictions = []
    outcomes = []

    warmup = strategy.params.get("warmup", 50) + 10

    for i in range(warmup, len(df)):
        sub_df = df.iloc[:i + 1].copy()
        signal = strategy.compute(sub_df)

        current_price = float(prices[i])
        high_price = float(highs[i])
        low_price = float(lows[i])
        ts = int(timestamps[i])

        # Verifica stops se há posição
        if position:
            if position["direction"] == "long":
                sl_hit = position["sl"] and low_price <= position["sl"]
                tp_hit = position["tp"] and high_price >= position["tp"]
            else:
                sl_hit = position["sl"] and high_price >= position["sl"]
                tp_hit = position["tp"] and low_price <= position["tp"]

            if sl_hit or tp_hit:
                exit_price = position["sl"] if sl_hit else position["tp"]
                reason = "sl" if sl_hit else "tp"
                pnl = _close_position(position, exit_price)
                capital += pnl["usdt_returned"]
                trade = {**pnl, "exit_price": exit_price, "exit_time": ts, "exit_reason": reason}
                trades.append(trade)
                trade_returns.append(pnl["pnl_pct"] / 100)
                if position.get("p_win") is not None:
                    p_win_predictions.append(position["p_win"])
                    outcomes.append(1 if pnl["pnl"] > 0 else 0)
                equity_curve.append({"timestamp": ts, "equity": round(capital, 2)})
                position = None
                continue

        # Executa sinal
        if signal.action == "buy" and position is None:
            if req.position_size_type == "percent":
                usdt = capital * req.position_size / 100
            else:
                usdt = min(req.position_size, capital)

            qty = usdt / current_price
            sl = current_price * (1 - req.stop_loss_pct / 100) if req.stop_loss_pct else None
            tp = current_price * (1 + req.take_profit_pct / 100) if req.take_profit_pct else None

            features = _backtest_physics_features(sub_df, current_price, params)
            p_win, _ = scorer.score(features, "buy")

            position = {
                "direction": "long",
                "entry_price": current_price,
                "entry_time": ts,
                "quantity": qty,
                "usdt_in": usdt,
                "sl": sl,
                "tp": tp,
                "signal_reason": signal.reason,
                "p_win": p_win,
            }
            capital -= usdt

        elif signal.action == "sell" and position and position["direction"] == "long":
            pnl = _close_position(position, current_price)
            capital += pnl["usdt_returned"]
            trade = {**pnl, "exit_price": current_price, "exit_time": ts, "exit_reason": "signal"}
            trades.append(trade)
            trade_returns.append(pnl["pnl_pct"] / 100)
            if position.get("p_win") is not None:
                p_win_predictions.append(position["p_win"])
                outcomes.append(1 if pnl["pnl"] > 0 else 0)
            equity_curve.append({"timestamp": ts, "equity": round(capital, 2)})
            position = None

    # Fecha posição aberta ao final
    if position:
        last_price = float(prices[-1])
        pnl = _close_position(position, last_price)
        capital += pnl["usdt_returned"]
        trades.append({**pnl, "exit_price": last_price, "exit_time": int(timestamps[-1]), "exit_reason": "end"})
        trade_returns.append(pnl["pnl_pct"] / 100)
        if position.get("p_win") is not None:
            p_win_predictions.append(position["p_win"])
            outcomes.append(1 if pnl["pnl"] > 0 else 0)

    equity_curve.append({"timestamp": int(timestamps[-1]), "equity": round(capital, 2)})

    # 4. Calcula métricas
    won = [t for t in trades if t["pnl"] > 0]
    total_pnl = capital - req.capital
    equities = [e["equity"] for e in equity_curve]

    periods_map = {"1m": 525600, "5m": 105120, "15m": 35040, "30m": 17520, "1h": 8760, "4h": 2190, "1d": 365}
    periods_year = periods_map.get(req.timeframe, 365)

    calibration = None
    if p_win_predictions and outcomes:
        calibration = ProbabilityCalibrator().compute_calibration(p_win_predictions, outcomes, n_bins=10)

    result = {
        "symbol": req.symbol.upper(),
        "timeframe": req.timeframe,
        "strategy": req.strategy,
        "capital_initial": req.capital,
        "capital_final": round(capital, 2),
        "total_pnl": round(total_pnl, 2),
        "total_pnl_pct": round(total_pnl / req.capital * 100, 2),
        "total_trades": len(trades),
        "win_trades": len(won),
        "loss_trades": len(trades) - len(won),
        "win_rate": round(len(won) / len(trades) * 100, 2) if trades else 0,
        "sharpe_ratio": round(_compute_sharpe(trade_returns, periods_year), 3),
        "max_drawdown_pct": _compute_max_drawdown(equities),
        "avg_pnl_per_trade": round(total_pnl / len(trades), 4) if trades else 0,
        "equity_curve": equity_curve,
        "trades": trades,
        "candles_used": len(df),
    }
    if calibration is not None:
        result["calibration"] = calibration
    return result


def _close_position(position: dict, exit_price: float) -> dict:
    """Calcula P&L de fechamento de posição."""
    qty = position["quantity"]
    direction = position["direction"]
    entry = position["entry_price"]
    usdt_in = position["usdt_in"]

    if direction == "long":
        pnl = (exit_price - entry) * qty
    else:
        pnl = (entry - exit_price) * qty

    usdt_returned = usdt_in + pnl
    pnl_pct = (pnl / usdt_in) * 100

    return {
        "direction": direction,
        "entry_price": entry,
        "entry_time": position["entry_time"],
        "quantity": qty,
        "pnl": round(pnl, 4),
        "pnl_pct": round(pnl_pct, 4),
        "usdt_returned": usdt_returned,
    }
