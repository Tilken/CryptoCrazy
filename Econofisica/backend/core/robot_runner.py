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
from backend.core.risk.manager import RiskManager, CircuitBreakerResult
from backend.core.probability.scorer import TradeScorer, ScorerWeights
from backend.core.physics.features import PhysicsFeatures
from backend.api.websocket.manager import ws_manager
from backend.core.alerts import send_alert, alert_error
from backend.core.decay_detector import DecayDetector, HealthStatus

logger = logging.getLogger(__name__)


def _compute_physics_base_features(df: pd.DataFrame, timeframe: str = "1h") -> dict:
    """Genome-INDEPENDENT physics features. Safe to cache once per tick
    and reuse across all genomes in an ensemble vote.

    MED-11: extracted from `_compute_physics_features` so ensemble mode no
    longer recomputes identical base features N+1 times per tick.
    """
    close_arr = df["close"].values.astype(float)
    if len(close_arr) < 20:
        return {
            "entropy": 0.5, "dfa_alpha": 0.5, "vol_ratio": 1.0,
            "regime_stability": 0.5, "levy_tail": 3.0,
            "tsallis_entropy": 0.5, "lyapunov_exponent": 0.0,
            "psd_beta": 1.0, "yz_vol": 0.0,
            "_close_arr": close_arr,
        }
    returns_arr = np.diff(np.log(close_arr + 1e-10))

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

    tsallis_entropy = 0.5
    lyapunov_exponent = 0.0
    psd_beta = 1.0
    if len(returns_arr) >= 10:
        tsallis_entropy = PhysicsFeatures.tsallis_entropy(returns_arr)
    if len(returns_arr) >= 32:
        psd_beta = PhysicsFeatures.psd_beta(returns_arr)
    if len(close_arr) >= 30:
        lyapunov_exponent = PhysicsFeatures.lyapunov_exponent(close_arr)

    yz_vol = 0.0
    if len(close_arr) >= 25 and "high" in df.columns and "low" in df.columns and "open" in df.columns:
        yz_vol = PhysicsFeatures.yang_zhang_volatility(
            df["open"].values.astype(float),
            df["high"].values.astype(float),
            df["low"].values.astype(float),
            close_arr,
            window=20,
            timeframe=timeframe,
        )

    return {
        "entropy": entropy, "dfa_alpha": dfa_alpha, "vol_ratio": vol_ratio,
        "regime_stability": regime_stability, "levy_tail": levy_tail,
        "tsallis_entropy": tsallis_entropy,
        "lyapunov_exponent": lyapunov_exponent,
        "psd_beta": psd_beta,
        "yz_vol": yz_vol,
        "_close_arr": close_arr,  # cached for genome-specific Hurst/Kalman
    }


def _compute_physics_features(
    df: pd.DataFrame,
    current_price: float,
    params: dict,
    micro_data: Optional[dict] = None,
    timeframe: str = "1h",
    base_cache: Optional[dict] = None,
) -> dict:
    """Full physics features for the TradeScorer.

    If `base_cache` (from `_compute_physics_base_features`) is provided,
    skips genome-independent computations and only evaluates Hurst (depends
    on genome's hurst_window) and Kalman deviation (depends on kalman params).
    """
    if base_cache is None:
        base_cache = _compute_physics_base_features(df, timeframe=timeframe)

    close_arr = base_cache.get("_close_arr")
    if close_arr is None or len(close_arr) < 20:
        return {
            "hurst": 0.5, "entropy": 0.5, "dfa_alpha": 0.5,
            "vol_ratio": 1.0, "regime_stability": 0.5, "levy_tail": 3.0,
            "kalman_deviation": 0.0,
        }

    # Hurst depends on params["hurst_window"] → recompute per genome
    hurst_window = int(params.get("hurst_window", 100))
    hurst_win = min(hurst_window, len(close_arr))
    hurst = BaseStrategy.hurst_exponent(close_arr[-hurst_win:])

    # Kalman depends on params (process_noise, measurement_noise, k_threshold)
    q = float(params.get("process_noise", 0.001))
    r = float(params.get("measurement_noise", 0.1))
    k = float(params.get("k_threshold", 1.5))
    kalman_xs, _ = BaseStrategy.kalman_filter(close_arr, q, r)
    fair_price = kalman_xs[-1]
    kalman_std = max(np.std(close_arr[-20:]) * k, 1e-10)
    kalman_deviation = (current_price - fair_price) / kalman_std

    res = {
        "hurst": hurst,
        "entropy": base_cache["entropy"],
        "dfa_alpha": base_cache["dfa_alpha"],
        "vol_ratio": base_cache["vol_ratio"],
        "regime_stability": base_cache["regime_stability"],
        "levy_tail": base_cache["levy_tail"],
        "kalman_deviation": kalman_deviation,
        "tsallis_entropy": base_cache["tsallis_entropy"],
        "lyapunov_exponent": base_cache["lyapunov_exponent"],
        "psd_beta": base_cache["psd_beta"],
        "yz_vol": base_cache["yz_vol"],
    }

    if micro_data:
        res.update({
            "obi": micro_data.get("obi", 0.0),
            "tfi": micro_data.get("tfi", 0.0),
            "vpin": micro_data.get("vpin", 0.0),
            "oi_change": micro_data.get("oi_change", 0.0),
        })

    return res

def _build_scorer(params: dict) -> TradeScorer:
    """Create TradeScorer with evolved weights from genome params if available."""
    weight_keys = ["w_hurst", "w_entropy", "w_kalman", "w_dfa", "w_vol", "w_stability",
                   "w_tsallis", "w_lyapunov", "w_psd", "w_autocorr", "w_ising_chi",
                   "w_obi", "w_tfi", "w_vpin", "w_oi"]
    # Only use custom weights if params actually have evolved weights
    if any(k in params for k in weight_keys):
        return TradeScorer(ScorerWeights(
            w_hurst=float(params.get("w_hurst", 0.8)),
            w_entropy=float(params.get("w_entropy", -0.6)),
            w_kalman=float(params.get("w_kalman", 0.5)),
            w_dfa=float(params.get("w_dfa", 0.7)),
            w_vol=float(params.get("w_vol", -0.4)),
            w_stability=float(params.get("w_stability", 0.6)),
            w_tsallis=float(params.get("w_tsallis", 0.4)),
            w_lyapunov=float(params.get("w_lyapunov", -0.5)),
            w_psd=float(params.get("w_psd", 0.3)),
            w_autocorr=float(params.get("w_autocorr", 0.0)),
            w_ising_chi=float(params.get("w_ising_chi", -0.3)),
            w_obi=float(params.get("w_obi", 0.6)),
            w_tfi=float(params.get("w_tfi", 0.5)),
            w_vpin=float(params.get("w_vpin", -0.4)),
            w_oi=float(params.get("w_oi", 0.3)),
        ))
    return TradeScorer()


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
_decay_eval_times: Dict[str, datetime] = {}  # robot_id → last decay evaluation time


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

            lock = _running_robots.get(robot_id, {}).get("lock")
            if not lock:
                await asyncio.sleep(1)
                continue

            async with lock:
                if executor.is_flat:
                    break
                pos_id = executor.position.id
                stop_trade = executor.check_and_apply_stops(current_price, current_price, current_price)

            if stop_trade:
                outcome_up = {"trade_id": pos_id, "outcome": 1 if stop_trade["pnl"] > 0 else 0, "pnl": stop_trade["pnl"]}
                await db_save_fn(robot_id, stop_trade, executor.equity, outcome_update=outcome_up)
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


_agg_equity_peak: Optional[float] = None  # Pico do equity agregado (kill-switch global)
_agg_equity_peak_set: Optional[frozenset] = None  # Bug D fix: conjunto de robot_ids do peak


def _reset_agg_equity_peak():
    """Reset do peak agregado — quando watchdog reinicia ou todos os robôs param."""
    global _agg_equity_peak, _agg_equity_peak_set
    _agg_equity_peak = None
    _agg_equity_peak_set = None


async def _global_watchdog_loop():
    """
    Monitora a saúde global do sistema via DD do equity AGREGADO.

    Equity agregado = soma de (capital livre + margem bloqueada + unrealized PnL) de
    todos os robôs ativos. Mantém um peak running; DD = (peak - eq)/peak. Dispara
    kill-switch se DD > settings.max_global_drawdown_pct.

    Bug D fix: peak é tracked junto com o `frozenset(robot_ids)` ativos no momento
    do peak. Se o set muda (bot adicionado/removido via stop/start/delete), o peak
    é resetado e recomputado com a nova base — evita falso-positivo quando equity
    cai apenas porque um bot foi removido do conjunto.

    Substitui o cálculo antigo (soma de DDs individuais), que escalava com nº de
    robôs e disparava trivialmente com alavancagem.
    """
    from backend.config.settings import settings
    global _agg_equity_peak, _agg_equity_peak_set

    logger.info("Watchdog global iniciado (modo: agg-equity DD com set-aware reset)")
    _reset_agg_equity_peak()
    while True:
        try:
            if _running_robots:
                agg_equity = 0.0
                active_count = 0
                active_ids = []

                for rid, entry in list(_running_robots.items()):
                    executor: PaperExecutor = entry.get("executor")
                    if executor and not entry["task"].done():
                        agg_equity += float(executor.equity)
                        active_count += 1
                        active_ids.append(rid)

                if active_count > 0:
                    current_set = frozenset(active_ids)

                    # Bug D fix: se o set mudou (bot added/removed), reset peak.
                    # Peak antigo é incomparável com novo equity de set diferente.
                    if _agg_equity_peak_set is not None and current_set != _agg_equity_peak_set:
                        added = current_set - _agg_equity_peak_set
                        removed = _agg_equity_peak_set - current_set
                        logger.info(
                            f"Watchdog: set de robôs mudou (added={len(added)} "
                            f"removed={len(removed)}) — reset peak agg_equity de "
                            f"${_agg_equity_peak:.2f} para ${agg_equity:.2f}"
                        )
                        _agg_equity_peak = agg_equity
                        _agg_equity_peak_set = current_set
                    elif _agg_equity_peak is None:
                        _agg_equity_peak = agg_equity
                        _agg_equity_peak_set = current_set
                    elif agg_equity > _agg_equity_peak:
                        _agg_equity_peak = agg_equity
                        # set não mudou — não atualiza _agg_equity_peak_set

                    agg_dd_pct = 0.0
                    if _agg_equity_peak and _agg_equity_peak > 0:
                        agg_dd_pct = max(0.0, (_agg_equity_peak - agg_equity) / _agg_equity_peak * 100.0)

                    # Log periódico de saúde (a cada 5 min aprox se loop=60s)
                    if int(time.time()) % 300 < 60:
                        logger.info(
                            f"Watchdog: {active_count} robos. Agg equity=${agg_equity:.2f} "
                            f"peak=${_agg_equity_peak:.2f} DD={agg_dd_pct:.2f}%"
                        )

                    if agg_dd_pct > settings.max_global_drawdown_pct:
                        logger.error(
                            f"!!! KILL-SWITCH GLOBAL !!! Agg equity DD ({agg_dd_pct:.2f}%) "
                            f"excedeu limite ({settings.max_global_drawdown_pct}%) | "
                            f"peak=${_agg_equity_peak:.2f} now=${agg_equity:.2f}"
                        )
                        asyncio.create_task(send_alert(
                            f"🚨 *KILL-SWITCH GLOBAL ATIVADO*\n"
                            f"DD Equity Agregado: {agg_dd_pct:.2f}%\n"
                            f"Limite: {settings.max_global_drawdown_pct}%\n"
                            f"Peak: ${_agg_equity_peak:.2f} | Atual: ${agg_equity:.2f}\n"
                            f"Todos os robôs foram parados por segurança.",
                            level="ERROR"
                        ))
                        await stop_all_robots()
                        _reset_agg_equity_peak()
            else:
                _reset_agg_equity_peak()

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
    try:
        wallet = await bybit.get_wallet_balance()
        if wallet:
            total_equity = float(wallet.get("totalEquity", 0))
            if total_equity > 0:
                logger.info(f"[Robot {robot_id}] Equity Bybit: ${total_equity:.2f} (executor: ${executor.capital:.2f})")
                # Se a diferença for > 5%, ajusta capital do executor
                diff_pct = abs(total_equity - executor.capital) / max(executor.capital, 1.0)
                if diff_pct > 0.05:
                    logger.warning(f"[Robot {robot_id}] Ajustando capital: ${executor.capital:.2f} → ${total_equity:.2f}")
                    executor.capital = total_equity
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

    # Genome TF override (2026-05-15): if genome evolved a timeframe_idx,
    # respect it instead of the robot's stored timeframe. Keeps backward compat
    # for bots created before this gene existed (TF stays as user configured).
    tf_idx_raw = strategy_params.get("timeframe_idx")
    if tf_idx_raw is not None:
        TF_POLL_MAP = {"5": "5m", "15": "15m", "60": "1h", "240": "4h"}
        TF_MIN_LIST = ["5", "15", "60", "240"]
        try:
            tf_idx = max(0, min(int(float(tf_idx_raw)), len(TF_MIN_LIST) - 1))
            genome_tf = TF_POLL_MAP[TF_MIN_LIST[tf_idx]]
            if genome_tf != timeframe:
                logger.info(
                    f"[Robot {robot_id}] Timeframe override via genome: "
                    f"{timeframe} -> {genome_tf} (timeframe_idx={tf_idx})"
                )
                timeframe = genome_tf
        except (TypeError, ValueError):
            pass

    interval_secs = POLL_INTERVAL.get(timeframe, 900)
    strategy = get_strategy(strategy_name, strategy_params)

    # Usa pesos evoluídos do genoma se disponíveis (não defaults!)
    scorer = _build_scorer(strategy_params)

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

    # Initialize decay detector with baselines from strategy params
    detector = DecayDetector(
        sortino_baseline=float(strategy_params.get("sortino_baseline", 2.0)),
        max_dd_baseline=float(strategy_params.get("max_dd_baseline", 5.0)),
        expected_trades_per_day=float(strategy_params.get("expected_trades_per_day", 0.5)),
        cusum_drift=float(strategy_params.get("mean_return_pct", 0.0)),
    )

    _running_robots[robot_id]["executor"] = executor
    _running_robots[robot_id]["watchdog_task"] = None
    _running_robots[robot_id]["decay_detector"] = detector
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
                await db_save_fn(robot_id, trade, executor.equity, outcome_update=outcome_up)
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
    executor.update_price(current_price)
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
    lock = _running_robots.get(robot_id, {}).get("lock")
    if not executor.is_flat:
        async with lock:
            if executor.is_flat:
                stop_trade = None
            else:
                pos_id = executor.position.id
                stop_trade = executor.check_and_apply_stops(current_price, high_price, low_price)
        if stop_trade:
            outcome_up = {"trade_id": pos_id, "outcome": 1 if stop_trade["pnl"] > 0 else 0, "pnl": stop_trade["pnl"]}
            await db_save_fn(robot_id, stop_trade, executor.equity, outcome_update=outcome_up)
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

            # Feed trade to decay detector
            _detector = _running_robots.get(robot_id, {}).get("decay_detector")
            if _detector:
                _pnl_pct = stop_trade.get("pnl_pct", 0.0)
                _detector.add_trade(float(_pnl_pct))

    # 2b. Robô pausado: stops já checados na seção 2 acima.
    # HIGH-05 fix: remove duplicate `check_and_apply_stops` that ran with
    # `pos_id_p = stop_trade.get("trade_id", "unknown")` — the returned trade
    # dict uses key "id", not "trade_id", so pos_id was always "unknown",
    # breaking outcome tracking in TradeScoreHistory. Also double-checking
    # produced duplicate logs and redundant work within a single tick.
    if robot_id in _paused_robots:
        stats = executor.get_stats(current_price=current_price)
        stats["last_signal"] = "hold"
        stats["last_price"] = current_price
        stats["timestamp"] = datetime.now(timezone.utc).isoformat()
        stats["paused"] = True
        stats["has_open_position"] = not executor.is_flat
        await ws_manager.broadcast({"event": "robot_status", "robot_id": robot_id, "data": stats})
        return

    # 2c. Circuit Breaker evaluation
    # CRIT-06: pass capital_day_start so daily DD is relative to today's start, not since inception.
    capital_initial = config.get("capital_initial", executor.initial_capital)
    cb_result = risk.evaluate_circuit_breaker(
        capital_initial, executor.equity, executor.daily_pnl,
        capital_day_start=executor.capital_day_start,
    )

    if cb_result.must_close_all:
        # TIER 3: Emergency close
        if not executor.is_flat:
            async with lock:
                if executor.is_flat:
                    trade = None
                else:
                    pos_id = executor.position.id
                    trade = executor.close_position(current_price, reason="circuit_breaker_t3")
            if trade:
                outcome_up = {"trade_id": pos_id, "outcome": 1 if trade["pnl"] > 0 else 0, "pnl": trade["pnl"]}
                await db_save_fn(robot_id, trade, executor.equity, outcome_update=outcome_up)
                await ws_manager.send_trade(robot_id, trade)
        # Pause robot
        _paused_robots.add(robot_id)
        logger.error(f"[Robot {robot_id}] CIRCUIT BREAKER TIER 3: {cb_result.reason}")
        asyncio.create_task(send_alert(
            f"*CIRCUIT BREAKER TIER 3*\n"
            f"Robo: {config['name']}\n"
            f"{cb_result.reason}\n"
            f"Robo pausado por seguranca.",
            level="ERROR"
        ))
        stats = executor.get_stats(current_price=current_price)
        stats["circuit_breaker"] = {"tier": cb_result.tier.value, "reason": cb_result.reason}
        await ws_manager.broadcast({"event": "robot_status", "robot_id": robot_id, "data": stats})
        return

    if not cb_result.can_open_new and executor.is_flat:
        # TIER 2: No new positions allowed
        logger.warning(f"[Robot {robot_id}] CIRCUIT BREAKER TIER 2: {cb_result.reason}")
        stats = executor.get_stats(current_price=current_price)
        stats["circuit_breaker"] = {"tier": cb_result.tier.value, "reason": cb_result.reason}
        await ws_manager.broadcast({"event": "robot_status", "robot_id": robot_id, "data": stats})
        return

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

    # MED-11: compute genome-independent base features ONCE for the tick.
    # All ensemble candidates reuse this; only Hurst (genome's hurst_window) and
    # Kalman (genome's kalman params) are recomputed per candidate.
    base_cache = _compute_physics_base_features(df, timeframe=timeframe)
    features_main = None

    for cand_params in candidates:
        # Each genome gets its own scorer with evolved weights
        cand_scorer = _build_scorer(cand_params)
        s = get_strategy(config.get("strategy", "combined"), cand_params)
        sig = s.compute(df)

        feat = _compute_physics_features(df, current_price, cand_params, micro_data=micro_data, timeframe=timeframe, base_cache=base_cache)
        if features_main is None:
            features_main = feat  # reuse first candidate's features for WS broadcast
        p_w, _ = cand_scorer.score(feat, sig.action)

        if sig.action == "buy" and p_w >= float(cand_params.get("p_min_threshold", 0.5)):
            votes_buy += 1
            confidences.append(p_w)
        elif sig.action == "sell" and p_w >= float(cand_params.get("p_min_threshold", 0.5)):
            votes_sell += 1
            confidences.append(p_w)

        reasons.append(sig.reason)

    # 4. Decisão por Consenso
    final_action = "hold"
    final_p_win = 0.5
    consensus_reached = False

    threshold_ratio = 0.6 # 60% de consenso necessário

    if total_voters == 0:
        logger.debug(f"[Robot {robot_id}] Sem candidatos para votação")
        return

    if votes_buy / total_voters >= threshold_ratio:
        final_action = "buy"
        final_p_win = float(np.mean(confidences)) if confidences else 0.5
        consensus_reached = True
    elif votes_sell / total_voters >= threshold_ratio:
        final_action = "sell"
        final_p_win = float(np.mean(confidences)) if confidences else 0.5
        consensus_reached = True

    # Metadados para o WebSocket — reutiliza o feat do primeiro candidato (MED-11).
    # Se por algum motivo features_main não foi populado (lista vazia), recomputa.
    if features_main is None:
        features_main = _compute_physics_features(df, current_price, params, micro_data=micro_data, timeframe=timeframe, base_cache=base_cache)
    hurst = features_main.get("hurst", 0.5)
    regime = "trending" if hurst > 0.6 else "mean_reverting" if hurst < 0.4 else "random"

    # Hard regime filter (2026-05-14): in strong trending regimes, block
    # counter-trend trades. Genomes can opt in to counter-trend via
    # `allow_counter_trend`. Default behavior is to block, because the prod
    # incident (3 paper bots opening shorts in a BTC rally) was caused
    # precisely by this not being enforced.
    hurst_filter_thr = float(params.get("hurst_filter_threshold", 0.65))
    allow_counter_trend = float(params.get("allow_counter_trend", 0.0)) >= 0.5
    if hurst > hurst_filter_thr and not allow_counter_trend and final_action in ("buy", "sell"):
        # Trend direction: compare last close to 20 bars ago.
        try:
            close_arr = df["close"].values.astype(float)
            if len(close_arr) >= 21:
                trend_up = close_arr[-1] > close_arr[-20]
            else:
                trend_up = None
        except Exception:
            trend_up = None
        if trend_up is True and final_action == "sell":
            logger.info(
                f"[Robot {robot_id}] Regime filter: blocked SELL in uptrend "
                f"(hurst={hurst:.3f} > {hurst_filter_thr:.3f})"
            )
            final_action = "hold"
        elif trend_up is False and final_action == "buy":
            logger.info(
                f"[Robot {robot_id}] Regime filter: blocked BUY in downtrend "
                f"(hurst={hurst:.3f} > {hurst_filter_thr:.3f})"
            )
            final_action = "hold"

    # Lateralidade ressonante / chop filter (2026-05-15): mercado lateral
    # com Hurst próximo da saturação + vol baixa = setup de whipsaw. Esse foi
    # o padrão dos 16 trades que destruíram os bots BTC v2 (forensic 2026-05-15):
    # Hurst=1.0 detectava "trending" falsamente em range ~0.4% lateral, e o
    # leverage amplificava cada micro-reversão.
    if final_action in ("buy", "sell"):
        try:
            close_arr = df["close"].values.astype(float)
            if len(close_arr) >= 50:
                # Realized range nas últimas 20 barras
                recent = close_arr[-20:]
                pct_range = (recent.max() - recent.min()) / max(abs(recent.mean()), 1e-9)
                # Hurst alto + range estreito = chop ressonante
                chop_hurst_min = float(params.get("chop_hurst_min", 0.85))
                chop_range_max = float(params.get("chop_range_max", 0.005))  # 0.5%
                if hurst > chop_hurst_min and pct_range < chop_range_max:
                    logger.info(
                        f"[Robot {robot_id}] Chop filter: blocked {final_action.upper()} "
                        f"(hurst={hurst:.3f}>={chop_hurst_min}, range={pct_range:.4f}<{chop_range_max})"
                    )
                    final_action = "hold"
        except Exception:
            pass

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
    mode = config.get("mode", "paper")

    # Helper para abrir posição com leverage e risk check
    async def _open_position(direction: str, side: str):
        can_open, risk_reason = risk.can_open_position(
            capital_initial, executor.capital, executor.daily_pnl,
            capital_day_start=executor.capital_day_start,  # CRIT-06
        )
        if not can_open:
            return
        max_lev = float(params.get("max_leverage", 1.0))
        conf_floor = float(params.get("leverage_confidence_floor", 0.55))
        effective_leverage = 1.0
        if max_lev > 1.01:
            max_lev_allowed = min(max_lev, 20.0)
            p_excess = max(0.0, final_p_win - conf_floor)
            p_range = max(0.01, 1.0 - conf_floor)
            effective_leverage = 1.0 + (max_lev_allowed - 1.0) * (p_excess / p_range)
        # Leverage agora é responsabilidade do executor: notional = capital * lev * (pos_size%/100),
        # margem debitada = notional / lev. pos_size aqui é a fração do capital alocada
        # como margem-base (antes da multiplicação por leverage no executor). Circuit-breaker
        # scale ajusta a fração para baixo em regimes de risco.
        if config.get("position_size_type", "fixed") == "percent":
            pos_size = 100.0 * cb_result.position_scale
        else:
            pos_size = config.get("position_size", 100.0) * cb_result.position_scale
        async with lock:
            trade_open = executor.open_position(
                direction=direction,
                current_price=current_price,
                position_size=pos_size,
                position_size_type=config.get("position_size_type", "fixed"),
                stop_loss_pct=config.get("stop_loss_pct"),
                take_profit_pct=config.get("take_profit_pct"),
                leverage=effective_leverage,
            )
        if trade_open:
            if mode == "real":
                order = await bybit.place_order(
                    symbol=symbol, side=side, qty=round(trade_open["quantity"], 6),
                    stop_loss=trade_open.get("stop_loss"), take_profit=trade_open.get("take_profit"),
                )
                if not order:
                    async with lock:
                        pos = executor.position
                        if pos:
                            entry_fee = pos.entry_price * pos.quantity * executor._fee_rate
                            executor.capital += pos.usdt_in + entry_fee
                            executor.position = None
                    return
            # Persist score on open (Bug 5 fix, 2026-05-14): without this,
            # trade_score_history stays empty and no forensic analysis is
            # possible after the fact.
            try:
                _, _contribs = scorer.score(features_main, final_action)
            except Exception:
                _contribs = {}
            score_record = {
                "action": final_action,
                "p_win": final_p_win,
                "feature_json": features_main,
                "contributions_json": _contribs,
                "regime": regime,
                "regime_confidence": float(features_main.get("regime_stability", 0.5)),
                "trade_id": trade_open["id"],
            }
            await db_save_fn(robot_id, {"type": "open", **trade_open}, executor.equity, score_record=score_record)
            await ws_manager.send_trade(robot_id, {"type": "open", **trade_open})
            wd_task = asyncio.create_task(_stop_watchdog_loop(robot_id, symbol, bybit, executor, db_save_fn, config))
            _running_robots[robot_id]["watchdog_task"] = wd_task

    async def _close_position(side: str):
        async with lock:
            if executor.is_flat:
                return
            pos_id = executor.position.id
            if mode == "real":
                # CRIT-04 fix: if Bybit close fails, keep the local position open
                # so we don't end up with an orphan position on the exchange
                # (executor flat ↔ exchange still open). Symmetric to _open_position
                # rollback. Caller may retry on next tick.
                order = await bybit.place_order(
                    symbol=symbol, side=side, qty=round(executor.position.quantity, 6)
                )
                if not order:
                    logger.error(
                        f"[Robot {robot_id}] Bybit CLOSE failed — keeping local position OPEN "
                        f"(prevents orphan on exchange). Will retry next tick."
                    )
                    asyncio.create_task(send_alert(
                        f"*ORDEM DE FECHAMENTO FALHOU*\n"
                        f"Robo: {config['name']}\n"
                        f"Posicao mantida aberta para evitar dessincronia com a exchange.\n"
                        f"Sera tentada novamente no proximo tick.",
                        level="ERROR",
                    ))
                    return
            trade_close = executor.close_position(current_price, reason="signal")
        if trade_close:
            wd_task = _running_robots[robot_id].get("watchdog_task")
            if wd_task and not wd_task.done():
                wd_task.cancel()
                _running_robots[robot_id]["watchdog_task"] = None
            outcome_up = {"trade_id": pos_id, "outcome": 1 if trade_close["pnl"] > 0 else 0, "pnl": trade_close["pnl"]}
            await db_save_fn(robot_id, trade_close, executor.equity, outcome_update=outcome_up)
            await ws_manager.send_trade(robot_id, trade_close)

            # Feed trade to decay detector
            _detector = _running_robots.get(robot_id, {}).get("decay_detector")
            if _detector:
                _pnl_pct = trade_close.get("pnl_pct", 0.0)
                _detector.add_trade(float(_pnl_pct))

    # OPEN LONG
    if final_action == "buy" and executor.is_flat:
        await _open_position("long", "Buy")

    # CLOSE LONG (sell signal when long)
    elif final_action == "sell" and not executor.is_flat and executor.position.direction == "long":
        await _close_position("Sell")

    # OPEN SHORT (sell signal when flat)
    elif final_action == "sell" and executor.is_flat:
        await _open_position("short", "Sell")

    # CLOSE SHORT (buy signal when short)
    elif final_action == "buy" and not executor.is_flat and executor.position.direction == "short":
        await _close_position("Buy")


    # Broadcast status geral (com preço atual para P&L não realizado)
    _running_robots[robot_id]["last_price"] = current_price
    stats = executor.get_stats(current_price=current_price)
    stats["last_signal"] = final_action
    stats["last_price"] = current_price
    stats["timestamp"] = datetime.now(timezone.utc).isoformat()
    stats["circuit_breaker"] = {"tier": cb_result.tier.value, "reason": cb_result.reason}

    # Include slippage summary in broadcast
    if hasattr(executor, 'get_slippage_report'):
        slip_report = executor.get_slippage_report()
        stats["total_fees"] = slip_report.get("total_fees", 0.0)
        stats["avg_slippage_pct"] = slip_report.get("avg_slippage_pct", 0.0)

    await ws_manager.broadcast({"event": "robot_status", "robot_id": robot_id, "data": stats})

    # --- Decay Detector: update equity and evaluate daily ---
    _dd = _running_robots.get(robot_id, {}).get("decay_detector")
    if _dd:
        _dd.update_equity(executor.capital)

        now = datetime.now(timezone.utc)
        last_eval = _decay_eval_times.get(robot_id)
        if last_eval is None or (now - last_eval).total_seconds() >= 86400:
            report = _dd.evaluate()
            _decay_eval_times[robot_id] = now

            # Log Time to Decay (Shadow Mode monitoring)
            ttd = report.time_to_decay
            if ttd:
                ttd_msg = (
                    f"[Robot {robot_id}] Time-to-Decay: "
                    f"sortino={ttd.get('current_sortino', '?')}, "
                    f"trend={ttd.get('trend_direction', '?')}, "
                    f"days_to_yellow={ttd.get('days_to_yellow', 'N/A')}, "
                    f"days_to_red={ttd.get('days_to_red', 'N/A')}"
                )
                logger.info(ttd_msg)

            if report.status == HealthStatus.RED:
                logger.error(f"[Robot {robot_id}] DECAY RED: {report.reason}")
                _paused_robots.add(robot_id)
                ttd_info = ""
                if ttd and ttd.get("days_to_red") is not None:
                    ttd_info = f"\nTime to Decay: {ttd['days_to_red']:.0f} days"
                asyncio.create_task(send_alert(
                    f"*DECAY RED* - Robot {config.get('name', robot_id)}\n"
                    f"Reason: {report.reason}{ttd_info}\n"
                    f"Recommendations: {'; '.join(report.recommendations)}",
                    level="ERROR"
                ))
            elif report.status == HealthStatus.YELLOW:
                logger.warning(f"[Robot {robot_id}] DECAY YELLOW: {report.reason}")
                ttd_info = ""
                if ttd and ttd.get("days_to_red") is not None:
                    ttd_info = f"\nTime to Decay: ~{ttd['days_to_red']:.0f} days to RED"
                asyncio.create_task(send_alert(
                    f"*DECAY YELLOW* - Robot {config.get('name', robot_id)}\n"
                    f"Reason: {report.reason}{ttd_info}\n"
                    f"Recommendations: {'; '.join(report.recommendations)}",
                    level="WARNING"
                ))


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
    _running_robots[robot_id] = {"task": task, "executor": None, "config": robot_config, "lock": asyncio.Lock()}
    return True


def stop_robot(robot_id: str) -> bool:
    """Para o loop de um robô completamente."""
    _paused_robots.discard(robot_id)
    _decay_eval_times.pop(robot_id, None)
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
    entry = _running_robots[robot_id]
    executor: PaperExecutor = entry.get("executor")
    if not executor:
        return None
    # Usa o último preço conhecido (gravado pelo broadcast no _tick)
    last_price = entry.get("last_price")
    return executor.get_stats(current_price=last_price)


def get_robot_circuit_breaker(robot_id: str) -> Optional[dict]:
    """Retorna status do circuit breaker de um robo ativo."""
    if robot_id not in _running_robots:
        return None
    entry = _running_robots[robot_id]
    executor: PaperExecutor = entry.get("executor")
    config = entry.get("config", {})
    if not executor:
        return None
    capital_initial = config.get("capital_initial", executor.initial_capital)
    risk = RiskManager(
        max_daily_drawdown_pct=config.get("max_daily_drawdown_pct", 5.0),
        max_drawdown_pct=config.get("max_drawdown_pct", 15.0),
    )
    cb = risk.evaluate_circuit_breaker(
        capital_initial, executor.equity, executor.daily_pnl,
        capital_day_start=executor.capital_day_start,  # CRIT-06
    )
    return {
        "tier": cb.tier.value,
        "position_scale": cb.position_scale,
        "can_open_new": cb.can_open_new,
        "must_close_all": cb.must_close_all,
        "reason": cb.reason,
        "capital_initial": capital_initial,
        "capital_current": executor.equity,
        "daily_pnl": executor.daily_pnl,
    }


async def stop_all_robots() -> list:
    """
    Kill-switch: para TODOS os robos imediatamente E sincroniza o DB.

    Esta função é o único caminho de kill — tanto o endpoint REST `/kill-switch`
    quanto o `_global_watchdog_loop` interno chamam aqui. Por isso ela precisa
    atualizar o DB para `status='stopped'`, senão o estado do runner diverge
    do que o frontend mostra.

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

    # Sincronizar DB: status -> 'stopped' para todos os IDs cancelados.
    if stopped:
        try:
            from backend.database.db import AsyncSessionLocal
            from backend.database.models import RobotModel
            from sqlalchemy import update
            from datetime import datetime, timezone
            async with AsyncSessionLocal() as db:
                await db.execute(
                    update(RobotModel)
                    .where(RobotModel.id.in_(stopped))
                    .values(status="stopped", updated_at=datetime.now(timezone.utc))
                )
                await db.commit()
            logger.warning(f"KILL-SWITCH: DB atualizado para {len(stopped)} robôs → status=stopped")
        except Exception as e:
            logger.error(f"KILL-SWITCH: falha ao sincronizar DB ({e}) — runner parou, "
                         f"mas DB pode estar inconsistente")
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
