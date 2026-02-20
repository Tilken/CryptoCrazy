"""
Loop de execução de um robô de trading.

Cada robô roda em uma asyncio.Task independente.
A cada ciclo:
  1. Busca novos dados OHLCV
  2. Verifica stops na posição aberta
  3. Roda a estratégia e gera sinal
  4. TradeScorer calcula P(win) e contribuições; persiste em TradeScoreHistory
  5. Executa trades (paper ou real)
  6. Salva log e envia update via WebSocket
"""
import asyncio
import logging
from datetime import datetime, timezone
from typing import Dict, Optional

import numpy as np
import pandas as pd

from backend.core.strategies import get_strategy
from backend.core.strategies.base import BaseStrategy
from backend.core.execution.bybit_client import BybitClient
from backend.core.execution.paper_executor import PaperExecutor
from backend.core.risk.manager import RiskManager
from backend.core.probability.scorer import TradeScorer
from backend.core.physics.features import PhysicsFeatures
from backend.api.websocket.manager import ws_manager

logger = logging.getLogger(__name__)


def _compute_physics_features(df: pd.DataFrame, current_price: float, params: dict) -> dict:
    """Calcula features físicas para o TradeScorer (Hurst, entropia, DFA, Kalman, vol, multi-scale)."""
    close_arr = df["close"].values.astype(float)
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
    lyapunov_exponent = 0.0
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
        "lyapunov_exponent": lyapunov_exponent,
        "psd_beta": psd_beta,
    }

# Intervalo de polling por timeframe (em segundos)
POLL_INTERVAL = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
}

# Registros em memória de robôs ativos
_running_robots: Dict[str, dict] = {}   # robot_id → {task, executor, db_save_fn}


async def _robot_loop(robot_config: dict, db_save_fn):
    """
    Loop principal de um robô.
    """
    robot_id = robot_config["id"]
    symbol = robot_config["symbol"]
    timeframe = robot_config["timeframe"]
    strategy_name = robot_config["strategy"]
    strategy_params = robot_config.get("strategy_params", {})
    mode = robot_config.get("mode", "paper")

    interval_secs = POLL_INTERVAL.get(timeframe, 900)
    strategy = get_strategy(strategy_name, strategy_params)
    scorer = TradeScorer()

    # Paper executor (também usado como estado de posição para modo real)
    executor = PaperExecutor(initial_capital=robot_config.get("capital_current", 1000.0))

    risk = RiskManager(
        max_daily_drawdown_pct=robot_config.get("max_daily_drawdown_pct", 5.0),
        max_drawdown_pct=robot_config.get("max_drawdown_pct", 15.0),
    )

    bybit = BybitClient(
        api_key=robot_config.get("bybit_api_key") if mode == "real" else None,
        api_secret=robot_config.get("bybit_api_secret") if mode == "real" else None,
    )

    _running_robots[robot_id]["executor"] = executor
    logger.info(f"[Robot {robot_id}] Iniciando | {symbol} {timeframe} | Modo={mode}")

    try:
        while True:
            try:
                await _tick(
                    robot_id, symbol, timeframe, strategy, scorer,
                    executor, risk, bybit, robot_config, db_save_fn
                )
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.error(f"[Robot {robot_id}] Erro no tick: {e}", exc_info=True)
                await ws_manager.send_error(robot_id, str(e))

            await asyncio.sleep(interval_secs)

    except asyncio.CancelledError:
        logger.info(f"[Robot {robot_id}] Parado")
        # Fecha posição aberta ao parar
        if not executor.is_flat:
            current_price = await bybit.get_current_price(symbol) or executor.position.entry_price
            pos_id = executor.position.id
            trade = executor.close_position(current_price, reason="manual")
            if trade:
                outcome_up = {"trade_id": pos_id, "outcome": 1 if trade["pnl"] > 0 else 0, "pnl": trade["pnl"]}
                await db_save_fn(robot_id, trade, executor.capital, outcome_update=outcome_up)
    finally:
        await bybit.close()


async def _tick(robot_id, symbol, timeframe, strategy, scorer, executor, risk, bybit, config, db_save_fn):
    """Um ciclo de execução do robô."""

    # 1. Busca dados históricos
    df = await bybit.get_klines(symbol, timeframe, limit=300)
    if df.empty:
        logger.warning(f"[Robot {robot_id}] Sem dados para {symbol} {timeframe}")
        return

    current_price = float(df["close"].iloc[-1])
    high_price = float(df["high"].iloc[-1])
    low_price = float(df["low"].iloc[-1])
    params = config.get("strategy_params") or {}

    # 2. Verifica stops
    if not executor.is_flat:
        pos_id = executor.position.id
        stop_trade = executor.check_and_apply_stops(current_price, high_price, low_price)
        if stop_trade:
            outcome_up = {"trade_id": pos_id, "outcome": 1 if stop_trade["pnl"] > 0 else 0, "pnl": stop_trade["pnl"]}
            await db_save_fn(robot_id, stop_trade, executor.capital, outcome_update=outcome_up)
            await ws_manager.send_trade(robot_id, stop_trade)
            logger.info(f"[Robot {robot_id}] Stop ativado: {stop_trade['exit_reason']}")

    # 3. Gera sinal
    signal = strategy.compute(df)

    # 4. TradeScorer: P(win) e contribuições
    features = _compute_physics_features(df, current_price, params)
    p_win, contributions = scorer.score(features, signal.action)
    # Regime derivado das features físicas (não dos indicators da estratégia)
    hurst = features.get("hurst", 0.5)
    if hurst > 0.6:
        regime = "trending"
    elif hurst < 0.4:
        regime = "mean_reverting"
    else:
        regime = "random"
    regime_confidence = float(features.get("regime_stability", 0.5))

    signal_data = {
        "action": signal.action,
        "confidence": signal.confidence,
        "reason": signal.reason,
        "indicators": signal.indicators,
        "price": current_price,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "p_win": p_win,
        "feature_contributions": contributions,
        "regime": regime,
        "regime_confidence": regime_confidence,
    }
    await ws_manager.send_signal(robot_id, signal_data)

    # 5. Executa trade
    capital_initial = config.get("capital_initial", executor.initial_capital)

    mode = config.get("mode", "paper")

    if signal.action == "buy" and executor.is_flat:
        can_open, risk_reason = risk.can_open_position(
            capital_initial, executor.capital, executor.daily_pnl
        )
        if can_open:
            trade_open = executor.open_position(
                direction="long",
                current_price=current_price,
                position_size=config.get("position_size", 100.0),
                position_size_type=config.get("position_size_type", "fixed"),
                stop_loss_pct=config.get("stop_loss_pct"),
                take_profit_pct=config.get("take_profit_pct"),
            )
            if trade_open:
                # Real mode: enviar ordem para Bybit
                if mode == "real":
                    order = await bybit.place_order(
                        symbol=symbol,
                        side="Buy",
                        qty=round(trade_open["quantity"], 6),
                        stop_loss=trade_open.get("stop_loss"),
                        take_profit=trade_open.get("take_profit"),
                    )
                    if order is None:
                        logger.error(f"[Robot {robot_id}] FALHA ao enviar ordem REAL Buy — revertendo posicao")
                        executor.close_position(current_price, reason="order_failed")
                        return

                score_record = {
                    "action": "buy",
                    "p_win": p_win,
                    "feature_json": features,
                    "contributions_json": contributions,
                    "regime": regime,
                    "regime_confidence": regime_confidence,
                    "trade_id": trade_open["id"],
                }
                await db_save_fn(
                    robot_id, {"type": "open", **trade_open}, executor.capital,
                    score_record=score_record,
                )
                await ws_manager.send_trade(robot_id, {"type": "open", **trade_open})
        else:
            logger.warning(f"[Robot {robot_id}] Risco bloqueou abertura: {risk_reason}")

    elif signal.action == "sell" and not executor.is_flat and executor.position.direction == "long":
        pos_id = executor.position.id
        # Real mode: enviar ordem de fechamento
        if mode == "real":
            order = await bybit.place_order(
                symbol=symbol,
                side="Sell",
                qty=round(executor.position.quantity, 6),
            )
            if order is None:
                logger.error(f"[Robot {robot_id}] FALHA ao enviar ordem REAL Sell — mantendo posicao")
                return

        trade_close = executor.close_position(current_price, reason="signal")
        if trade_close:
            outcome_up = {"trade_id": pos_id, "outcome": 1 if trade_close["pnl"] > 0 else 0, "pnl": trade_close["pnl"]}
            await db_save_fn(robot_id, trade_close, executor.capital, outcome_update=outcome_up)
            await ws_manager.send_trade(robot_id, trade_close)

    # Broadcast status geral
    stats = executor.get_stats()
    stats["last_signal"] = signal.action
    stats["last_price"] = current_price
    stats["timestamp"] = datetime.now(timezone.utc).isoformat()
    await ws_manager.broadcast({"event": "robot_status", "robot_id": robot_id, "data": stats})


def start_robot(robot_config: dict, db_save_fn) -> bool:
    """
    Inicia o loop de um robô em background.

    Returns True se iniciado com sucesso.
    """
    robot_id = robot_config["id"]
    if robot_id in _running_robots and not _running_robots[robot_id]["task"].done():
        logger.warning(f"[Robot {robot_id}] Já está rodando")
        return False

    task = asyncio.create_task(
        _robot_loop(robot_config, db_save_fn),
        name=f"robot_{robot_id}",
    )
    _running_robots[robot_id] = {"task": task, "executor": None, "config": robot_config}
    return True


def stop_robot(robot_id: str) -> bool:
    """Para o loop de um robô."""
    if robot_id not in _running_robots:
        return False
    entry = _running_robots.pop(robot_id)
    if not entry["task"].done():
        entry["task"].cancel()
    return True


def pause_robot(robot_id: str) -> bool:
    """Pausa um robô (para e mantém posição aberta)."""
    return stop_robot(robot_id)


def get_robot_stats(robot_id: str) -> Optional[dict]:
    """Retorna stats em tempo real de um robô ativo."""
    if robot_id not in _running_robots:
        return None
    executor: PaperExecutor = _running_robots[robot_id].get("executor")
    if not executor:
        return None
    return executor.get_stats()


def stop_all_robots() -> list:
    """
    Kill-switch: para TODOS os robos imediatamente.

    Returns:
        Lista de robot_ids que foram parados.
    """
    stopped = []
    for robot_id in list(_running_robots.keys()):
        entry = _running_robots.pop(robot_id)
        if not entry["task"].done():
            entry["task"].cancel()
            stopped.append(robot_id)
    logger.warning(f"KILL-SWITCH: {len(stopped)} robos parados: {stopped}")
    return stopped


def list_active_robots() -> list:
    """Retorna IDs dos robôs atualmente ativos."""
    return [rid for rid, entry in _running_robots.items() if not entry["task"].done()]
