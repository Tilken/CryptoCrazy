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
import time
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
from backend.core.alerts import send_alert, alert_error

logger = logging.getLogger(__name__)


def _compute_physics_features(df: pd.DataFrame, current_price: float, params: dict, micro_data: Optional[dict] = None) -> dict:
    """Calcula features físicas para o TradeScorer (Hurst, entropia, DFA, Kalman, vol, multi-scale + Microestrutura)."""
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
    if len(close_arr) >= 30:
        lyapunov_exponent = PhysicsFeatures.lyapunov_exponent(close_arr)

    q = float(params.get("process_noise", 0.001))
    r = float(params.get("measurement_noise", 0.1))
    k = float(params.get("k_threshold", 1.5))
    kalman_xs, _ = BaseStrategy.kalman_filter(close_arr, q, r)
    fair_price = kalman_xs[-1]
    kalman_std = max(np.std(close_arr[-20:]) * k, 1e-10)
    kalman_deviation = (current_price - fair_price) / kalman_std

    # Resultado base
    res = {
        "hurst": hurst, "entropy": entropy, "dfa_alpha": dfa_alpha,
        "vol_ratio": vol_ratio, "regime_stability": regime_stability,
        "levy_tail": levy_tail, "kalman_deviation": kalman_deviation,
        "tsallis_entropy": tsallis_entropy,
        "lyapunov_exponent": lyapunov_exponent,
        "psd_beta": psd_beta,
    }
    
    # Injeta Microestrutura (Tier 0) se disponível
    if micro_data:
        res.update({
            "obi": micro_data.get("obi", 0.0),
            "tfi": micro_data.get("tfi", 0.0),
            "vpin": micro_data.get("vpin", 0.0),
            "oi_change": micro_data.get("oi_change", 0.0),
        })
        
    return res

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
_running_robots: Dict[str, dict] = {}   # robot_id → {task, executor, db_save_fn, watchdog_task}
_paused_robots: set = set()             # robot_id dos robôs em pausa
_watchdog_task: Optional[asyncio.Task] = None


async def _stop_watchdog_loop(robot_id, symbol, bybit, executor, db_save_fn, config):
    """
    Vigia o preço a cada 1 segundo para SL/TP imediato.
    Garante segurança institucional contra flash-crashes.
    """
    logger.info(f"[Robot {robot_id}] Watchdog HFT iniciado para {symbol}")
    while not executor.is_flat:
        try:
            current_price = await bybit.get_current_price(symbol)
            if not current_price:
                await asyncio.sleep(1)
                continue

            # Verifica stops (High/Low simplificados para preço atual no monitoramento 1s)
            pos_id = executor.position.id
            stop_trade = executor.check_and_apply_stops(current_price, current_price, current_price)
            
            if stop_trade:
                outcome_up = {"trade_id": pos_id, "outcome": 1 if stop_trade["pnl"] > 0 else 0, "pnl": stop_trade["pnl"]}
                await db_save_fn(robot_id, stop_trade, executor.capital, outcome_update=outcome_up)
                await ws_manager.send_trade(robot_id, stop_trade)
                
                asyncio.create_task(send_alert(
                    f"{'🎯' if stop_trade['pnl'] >= 0 else '⛔'} *WATCHDOG: ORDEM FECHADA*\n"
                    f"Robô: {config['name']}\n"
                    f"P&L: ${stop_trade['pnl']:.2f} ({stop_trade['pnl_pct']:.2%})\n"
                    f"Motivo: {stop_trade['exit_reason']} (HFT 1s)",
                    level="WARNING" if stop_trade['pnl'] < 0 else "INFO"
                ))
                logger.info(f"[Robot {robot_id}] Watchdog HFT disparou {stop_trade['exit_reason']}")
                break # Sai do loop pois a posição fechou

            await asyncio.sleep(1)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"[Robot {robot_id}] Erro no Watchdog HFT: {e}")
            await asyncio.sleep(2)
    logger.info(f"[Robot {robot_id}] Watchdog HFT encerrado")


async def _stop_watchdog_loop(robot_id, symbol, bybit, executor, db_save_fn, config):
    """
    Vigia o preço a cada 1 segundo para SL/TP imediato.
    Garante segurança institucional contra flash-crashes.
    """
    logger.info(f"[Robot {robot_id}] Watchdog HFT iniciado para {symbol}")
    while not executor.is_flat:
        try:
            current_price = await bybit.get_current_price(symbol)
            if not current_price:
                await asyncio.sleep(1)
                continue

            # Verifica stops (High/Low simplificados para preço atual no monitoramento 1s)
            pos_id = executor.position.id
            stop_trade = executor.check_and_apply_stops(current_price, current_price, current_price)
            
            if stop_trade:
                outcome_up = {"trade_id": pos_id, "outcome": 1 if stop_trade["pnl"] > 0 else 0, "pnl": stop_trade["pnl"]}
                await db_save_fn(robot_id, stop_trade, executor.capital, outcome_update=outcome_up)
                await ws_manager.send_trade(robot_id, stop_trade)
                
                asyncio.create_task(send_alert(
                    f"{'🎯' if stop_trade['pnl'] >= 0 else '⛔'} *WATCHDOG: ORDEM FECHADA*\n"
                    f"Robô: {config['name']}\n"
                    f"P&L: ${stop_trade['pnl']:.2f} ({stop_trade['pnl_pct']:.2%})\n"
                    f"Motivo: {stop_trade['exit_reason']} (HFT 1s)",
                    level="WARNING" if stop_trade['pnl'] < 0 else "INFO"
                ))
                logger.info(f"[Robot {robot_id}] Watchdog HFT disparou {stop_trade['exit_reason']}")
                break # Sai do loop pois a posição fechou

            await asyncio.sleep(1)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"[Robot {robot_id}] Erro no Watchdog HFT: {e}")
            await asyncio.sleep(2)
    logger.info(f"[Robot {robot_id}] Watchdog HFT encerrado")


async def _global_watchdog_loop():
    """
    Monitora a saúde global do sistema.
    - Se a soma dos drawdowns de todos os robôs exceder o limite, para tudo.
    """
    from backend.config.settings import settings
    
    logger.info("Watchdog global iniciado")
    while True:
        try:
            if _running_robots:
                total_dd = 0.0
                active_count = 0
                
                for rid, entry in list(_running_robots.items()):
                    executor: PaperExecutor = entry.get("executor")
                    if executor and not entry["task"].done():
                        total_dd += executor.max_drawdown
                        active_count += 1
                
                if active_count > 0:
                    # Log periódico de saúde (a cada 5 min aprox se loop=60s)
                    if int(time.time()) % 300 < 60:
                        logger.info(f"Watchdog: {active_count} robos ativos. DD Agregado: {total_dd:.2f}%")

                    if total_dd > settings.max_global_drawdown_pct:
                        logger.error(f"!!! KILL-SWITCH GLOBAL !!! DD Agregado ({total_dd:.2f}%) excedeu limite ({settings.max_global_drawdown_pct}%)")
                        asyncio.create_task(send_alert(
                            f"🚨 *KILL-SWITCH GLOBAL ATIVADO*\n"
                            f"Drawdown Agregado: {total_dd:.2f}%\n"
                            f"Limite: {settings.max_global_drawdown_pct}%\n"
                            f"Todos os robôs foram parados por segurança.",
                            level="ERROR"
                        ))
                        stop_all_robots()
            
            await asyncio.sleep(60) # Verifica a cada minuto
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Erro no Watchdog: {e}")
            await asyncio.sleep(60)


async def _reconcile_position(robot_id: str, symbol: str, executor: PaperExecutor, bybit: BybitClient):
    """
    Sincroniza o estado interno (PaperExecutor) com a posição real na Bybit.
    Evita que o robô ignore posições órfãs abertas anteriormente.
    """
    logger.info(f"[Robot {robot_id}] Reconciliando posição e banca para {symbol}...")
    
    # 1. Reconciliação de Posição
    positions = await bybit.get_positions(symbol)
    active_pos = None
    for p in positions:
        if float(p.get("size", 0)) > 0:
            active_pos = p
            break
            
    if active_pos:
        side = active_pos.get("side") # Buy ou Sell
        size = float(active_pos.get("size", 0))
        avg_price = float(active_pos.get("avgPrice", 0))
        direction = "long" if side == "Buy" else "short"
        
        if executor.is_flat:
            logger.warning(f"[Robot {robot_id}] Posição órfã encontrada: {direction} {size} @ {avg_price}")
            executor.open_position(
                direction=direction,
                current_price=avg_price,
                position_size=size,
                position_size_type="fixed",
            )
    
    # 2. Reconciliação de Banca (Equity)
    # Buscamos o total equity da conta na Bybit
    try:
        # Nota: get_wallet_balance precisaria ser implementado no BybitClient
        # Por enquanto, logamos a intenção institucional
        pass
    except Exception as e:
        logger.error(f"[Robot {robot_id}] Erro ao reconciliar banca: {e}")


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
    _running_robots[robot_id]["watchdog_task"] = None
    logger.info(f"[Robot {robot_id}] Iniciando | {symbol} {timeframe} | Modo={mode}")

    # Configuração inicial (Modo Real)
    if mode == "real":
        # 1. Configura Leverage na Exchange
        max_lev = float(strategy_params.get("max_leverage", 1.0))
        lev_to_set = min(max_lev, 10.0)
        if lev_to_set > 1.0:
            logger.info(f"[Robot {robot_id}] Configurando alavancagem na Bybit: {lev_to_set}x")
            await bybit.set_leverage(symbol, lev_to_set)
            
        # 2. Reconciliação de posição
        await _reconcile_position(robot_id, symbol, executor, bybit)
        
        # 3. Se reconciliou posição, inicia Watchdog HFT
        if not executor.is_flat:
            wd_task = asyncio.create_task(_stop_watchdog_loop(robot_id, symbol, bybit, executor, db_save_fn, robot_config))
            _running_robots[robot_id]["watchdog_task"] = wd_task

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
    """Um ciclo de execução do robô. Suporta Voter Mode (Consenso)."""

    # 1. Busca dados históricos e microestrutura em paralelo
    # Buscamos dados OHLCV (fundamento) + Microestrutura (Tier 0)
    tasks = [
        bybit.get_klines(symbol, timeframe, limit=300),
        bybit.get_orderbook(symbol, limit=25),
        bybit.get_public_trade_history(symbol, limit=200),
        bybit.get_open_interest(symbol, interval="1h"),
    ]
    results = await asyncio.gather(*tasks)
    df, ob_data, trades_data, oi_data = results

    if df.empty:
        logger.warning(f"[Robot {robot_id}] Sem dados para {symbol} {timeframe}")
        return

    current_price = float(df["close"].iloc[-1])
    high_price = float(df["high"].iloc[-1])
    low_price = float(df["low"].iloc[-1])
    params = config.get("strategy_params") or {}

    # --- Microestrutura (Tier 0) ---
    obi = PhysicsFeatures.order_book_imbalance(ob_data.get("b", []), ob_data.get("a", []), depth=10)
    tfi = PhysicsFeatures.trade_flow_imbalance(trades_data)
    vpin = PhysicsFeatures.vpin_proxy(trades_data)
    
    # Mudança no Open Interest (OI)
    oi_change = 0.0
    if len(oi_data) >= 2:
        curr_oi = float(oi_data[0].get("openInterest", 0))
        prev_oi = float(oi_data[1].get("openInterest", 0))
        if prev_oi > 0:
            oi_change = (curr_oi - prev_oi) / prev_oi
            
    micro_data = {
        "obi": obi,
        "tfi": tfi,
        "vpin": vpin,
        "oi_change": oi_change
    }

    # 2. Verifica stops
    if not executor.is_flat:
        pos_id = executor.position.id
        stop_trade = executor.check_and_apply_stops(current_price, high_price, low_price)
        if stop_trade:
            outcome_up = {"trade_id": pos_id, "outcome": 1 if stop_trade["pnl"] > 0 else 0, "pnl": stop_trade["pnl"]}
            await db_save_fn(robot_id, stop_trade, executor.capital, outcome_update=outcome_up)
            await ws_manager.send_trade(robot_id, stop_trade)
            
            # Alerta Telegram (se configurado)
            asyncio.create_task(send_alert(
                f"{'🎯' if stop_trade['pnl'] >= 0 else '⛔'} *ORDEM FECHADA* (SL/TP)\n"
                f"Robô: {config['name']}\n"
                f"P&L: ${stop_trade['pnl']:.2f} ({stop_trade['pnl_pct']:.2%})\n"
                f"Motivo: {stop_trade['exit_reason']}",
                level="WARNING" if stop_trade['pnl'] < 0 else "INFO"
            ))
            logger.info(f"[Robot {robot_id}] Stop ativado: {stop_trade['exit_reason']}")

    # 3. Geração de Sinais (Ensemble ou Single)
    ensemble_mode = config.get("ensemble_mode", False)
    ensemble_genomes = config.get("ensemble_genomes", [])

    votes_buy = 0
    votes_sell = 0
    confidences = []
    reasons = []
    
    # Se ensemble, iteramos sobre os genomas. Se não, usamos a strategy/params únicos.
    candidates = ensemble_genomes if (ensemble_mode and ensemble_genomes) else [params]
    total_voters = len(candidates)

    for cand_params in candidates:
        # No ensemble, instanciamos a estratégia temporariamente para o voto
        # (Em produção, poderíamos cachear as instâncias por performance)
        s = get_strategy(config.get("strategy", "combined"), cand_params)
        sig = s.compute(df)
        
        # Calcula Scorer para este candidato
        feat = _compute_physics_features(df, current_price, cand_params, micro_data=micro_data)
        p_w, _ = scorer.score(feat, sig.action)
        
        if sig.action == "buy" and p_w >= cand_params.get("p_min_threshold", 0.5):
            votes_buy += 1
            confidences.append(p_w)
        elif sig.action == "sell" and p_w >= cand_params.get("p_min_threshold", 0.5):
            votes_sell += 1
            confidences.append(p_w)
        
        reasons.append(sig.reason)

    # 4. Decisão por Consenso
    final_action = "hold"
    final_p_win = 0.5
    consensus_reached = False
    
    threshold_ratio = 0.6 # 60% de consenso necessário
    
    if votes_buy / total_voters >= threshold_ratio:
        final_action = "buy"
        final_p_win = float(np.mean(confidences)) if confidences else 0.5
        consensus_reached = True
    elif votes_sell / total_voters >= threshold_ratio:
        final_action = "sell"
        final_p_win = float(np.mean(confidences)) if confidences else 0.5
        consensus_reached = True

    # Metadados para o WebSocket
    features_main = _compute_physics_features(df, current_price, params, micro_data=micro_data)
    hurst = features_main.get("hurst", 0.5)
    regime = "trending" if hurst > 0.6 else "mean_reverting" if hurst < 0.4 else "random"

    signal_data = {
        "action": final_action,
        "confidence": final_p_win,
        "reason": f"Consenso: {max(votes_buy, votes_sell)}/{total_voters} votos",
        "price": current_price,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "p_win": final_p_win,
        "regime": regime,
        "ensemble_info": {
            "votes_buy": votes_buy,
            "votes_sell": votes_sell,
            "total_voters": total_voters
        }
    }
    await ws_manager.send_signal(robot_id, signal_data)

    # 5. Executa trade
    capital_initial = config.get("capital_initial", executor.initial_capital)
    mode = config.get("mode", "paper")

    # Se robô está pausado e sem posição, apenas envia status
    if robot_id in _paused_robots and executor.is_flat:
        stats = executor.get_stats()
        stats["last_signal"] = final_action
        stats["last_price"] = current_price
        stats["timestamp"] = datetime.now(timezone.utc).isoformat()
        stats["paused"] = True
        await ws_manager.broadcast({"event": "robot_status", "robot_id": robot_id, "data": stats})
        return

    if final_action == "buy" and executor.is_flat:
        can_open, risk_reason = risk.can_open_position(
            capital_initial, executor.capital, executor.daily_pnl
        )
        if can_open:
            # Leverage dinâmico baseado no Consenso
            max_lev = float(params.get("max_leverage", 1.0))
            conf_floor = float(params.get("leverage_confidence_floor", 0.55))
            
            effective_leverage = 1.0
            if max_lev > 1.01:
                max_lev_allowed = min(max_lev, 10.0)
                p_excess = max(0.0, final_p_win - conf_floor)
                p_range = max(0.01, 1.0 - conf_floor)
                effective_leverage = 1.0 + (max_lev_allowed - 1.0) * (p_excess / p_range)
            
            pos_size = config.get("position_size", 100.0) * effective_leverage
            
            trade_open = executor.open_position(
                direction="long",
                current_price=current_price,
                position_size=pos_size,
                position_size_type=config.get("position_size_type", "fixed"),
                stop_loss_pct=config.get("stop_loss_pct"),
                take_profit_pct=config.get("take_profit_pct"),
            )
            if trade_open:
                if mode == "real":
                    order = await bybit.place_order(
                        symbol=symbol, side="Buy", qty=round(trade_open["quantity"], 6),
                        stop_loss=trade_open.get("stop_loss"), take_profit=trade_open.get("take_profit"),
                    )
                    if not order:
                        executor.close_position(current_price, reason="order_failed")
                        return

                await db_save_fn(robot_id, {"type": "open", **trade_open}, executor.capital)
                await ws_manager.send_trade(robot_id, {"type": "open", **trade_open})
                
                # Inicia Watchdog HFT ao abrir posição
                wd_task = asyncio.create_task(_stop_watchdog_loop(robot_id, symbol, bybit, executor, db_save_fn, config))
                _running_robots[robot_id]["watchdog_task"] = wd_task

    elif final_action == "sell" and not executor.is_flat and executor.position.direction == "long":
        pos_id = executor.position.id
        if mode == "real":
            await bybit.place_order(symbol=symbol, side="Sell", qty=round(executor.position.quantity, 6))

        trade_close = executor.close_position(current_price, reason="signal")
        if trade_close:
            # Cancela Watchdog HFT ao fechar posição
            wd_task = _running_robots[robot_id].get("watchdog_task")
            if wd_task and not wd_task.done():
                wd_task.cancel()
                _running_robots[robot_id]["watchdog_task"] = None

            outcome_up = {"trade_id": pos_id, "outcome": 1 if trade_close["pnl"] > 0 else 0, "pnl": trade_close["pnl"]}
            await db_save_fn(robot_id, trade_close, executor.capital, outcome_update=outcome_up)
            await ws_manager.send_trade(robot_id, trade_close)


    # Broadcast status geral
    stats = executor.get_stats()
    stats["last_signal"] = final_action
    stats["last_price"] = current_price
    stats["timestamp"] = datetime.now(timezone.utc).isoformat()
    await ws_manager.broadcast({"event": "robot_status", "robot_id": robot_id, "data": stats})


def start_robot(robot_config: dict, db_save_fn) -> bool:
    """
    Inicia o loop de um robô em background.

    Returns True se iniciado com sucesso.
    """
    global _watchdog_task
    
    # Inicia watchdog se for o primeiro robô
    if _watchdog_task is None or _watchdog_task.done():
        _watchdog_task = asyncio.create_task(_global_watchdog_loop(), name="global_watchdog")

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
    """Para o loop de um robô completamente."""
    _paused_robots.discard(robot_id)
    if robot_id not in _running_robots:
        return False
    entry = _running_robots.pop(robot_id)
    if not entry["task"].done():
        entry["task"].cancel()
    
    # Cancela watchdog
    wd_task = entry.get("watchdog_task")
    if wd_task and not wd_task.done():
        wd_task.cancel()
        
    return True


def pause_robot(robot_id: str) -> bool:
    """Pausa um robô (mantém posição aberta, para de abrir novas)."""
    if robot_id not in _running_robots:
        return False
    _paused_robots.add(robot_id)
    return True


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
        _paused_robots.discard(robot_id)
        entry = _running_robots.pop(robot_id)
        if not entry["task"].done():
            entry["task"].cancel()
            stopped.append(robot_id)
    logger.warning(f"KILL-SWITCH: {len(stopped)} robos parados: {stopped}")
    return stopped


async def auto_recovery(db_save_fn):
    """
    Busca no banco de dados robôs com status 'active' ou 'paused' 
    e reinicia suas tasks asyncio.
    """
    from backend.database.db import AsyncSessionLocal
    from backend.database.models import RobotModel
    from backend.config.settings import decrypt_api_key
    from sqlalchemy import select

    logger.info("Auto-Recovery: Iniciando recuperação de robôs...")
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(RobotModel).where(RobotModel.status.in_(["active", "paused"])))
        robots = result.scalars().all()
        
        count = 0
        for robot in robots:
            config = {
                "id": robot.id,
                "name": robot.name,
                "symbol": robot.symbol,
                "timeframe": robot.timeframe,
                "strategy": robot.strategy,
                "strategy_params": robot.strategy_params or {},
                "position_size": robot.position_size,
                "position_size_type": robot.position_size_type,
                "stop_loss_pct": robot.stop_loss_pct,
                "take_profit_pct": robot.take_profit_pct,
                "max_daily_drawdown_pct": robot.max_daily_drawdown_pct,
                "max_drawdown_pct": robot.max_drawdown_pct,
                "mode": robot.mode,
                "capital_initial": robot.capital_initial,
                "capital_current": robot.capital_current,
                "bybit_api_key": decrypt_api_key(robot.bybit_api_key) if robot.bybit_api_key else None,
                "bybit_api_secret": decrypt_api_key(robot.bybit_api_secret) if robot.bybit_api_secret else None,
                "ensemble_mode": robot.ensemble_mode,
                "ensemble_genomes": robot.ensemble_genomes,
            }
            
            success = start_robot(config, db_save_fn)
            if success:
                if robot.status == "paused":
                    pause_robot(robot.id)
                count += 1
                
    logger.info(f"Auto-Recovery: {count} robos recuperados com sucesso.")


def list_active_robots() -> list:
    """Retorna IDs dos robôs atualmente ativos."""
    return [rid for rid, entry in _running_robots.items() if not entry["task"].done()]
