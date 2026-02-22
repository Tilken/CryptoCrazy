"""
Rota de Backtest Profissional (Versão Otimizada V3 - Resiliente).
Foco: Multi-Ativo e Prevenção de Erro 500.
"""
import logging
import asyncio
import time
import json
from typing import Optional, List, Dict, Any
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc

from backend.database.db import get_db
from backend.database.models import StrategyGenomeModel, SavedPortfolioModel, PinnedSymbolModel, EvolutionRun
from backend.core.strategies import get_strategy
from backend.core.strategies.base import BaseStrategy
from backend.core.execution.realistic_executor import RealisticExecutor
from backend.core.data.central import get_klines_central
from backend.core.probability.scorer import TradeScorer
from backend.core.probability.calibration import ProbabilityCalibrator
from backend.core.logging_config import get_logger

log = get_logger(__name__)
router = APIRouter(prefix="/backtest", tags=["backtest"])

# ── Schemas ──────────────────────────────────────────────────────────────────

class BacktestRequest(BaseModel):
    symbol: str
    timeframe: str
    strategy: Optional[str] = None
    strategy_params: Optional[dict] = None
    genome_id: Optional[str] = None
    ensemble_genome_ids: Optional[List[str]] = None
    portfolio_id: Optional[str] = None
    capital: float = 1000.0
    position_size: float = 100.0
    position_size_type: str = "fixed"
    stop_loss_pct: Optional[float] = None
    take_profit_pct: Optional[float] = None
    days: int = 30

class BacktestResponse(BaseModel):
    symbol: str
    timeframe: str
    strategy: str
    capital_initial: float
    capital_final: float
    total_pnl: float
    total_pnl_pct: float
    total_trades: int
    win_trades: int
    loss_trades: int
    win_rate: float
    sharpe_ratio: float
    max_drawdown_pct: float
    equity_curve: List[Dict[str, Any]]
    benchmark: Dict[str, Any]
    transaction_costs: Dict[str, Any]
    trades: List[Dict[str, Any]]
    calibration: Optional[Dict[str, Any]] = None
    monte_carlo: Optional[Dict[str, Any]] = None
    ensemble_mode: bool = False
    voters_count: int = 1
    candles_used: int

# ── Helpers ──────────────────────────────────────────────────────────────────

def _sanitize(p: dict) -> dict:
    keys = ["hurst_window", "trend_fast_ma", "trend_slow_ma", "hull_period", "warmup", "fast_ma", "slow_ma"]
    new_p = p.copy()
    for k in keys:
        if k in new_p and new_p[k] is not None:
            try: new_p[k] = int(round(float(new_p[k])))
            except (ValueError, TypeError): pass
    return new_p

def _run_mc(trades: list, cap: float, position_size: float = None, n_simulations: int = 200):
    if len(trades) < 5: return {}
    rets = np.array([t["pnl_pct"] / 100 for t in trades if "pnl_pct" in t])
    if len(rets) < 5: return {}
    pos_frac = (position_size / cap) if position_size and cap > 0 else 0.1
    final_caps, mdds, sharpes = [], [], []
    for _ in range(n_simulations):
        sim_rets = np.random.choice(rets, size=len(rets), replace=True)
        sim_eq = [cap]; c = cap
        for r in sim_rets:
            p = c * pos_frac * r
            c += p; sim_eq.append(c)
        final_caps.append(c)
        peak = sim_eq[0]; m = 0.0
        for v in sim_eq:
            peak = max(peak, v)
            m = max(m, (peak - v) / peak * 100 if peak > 0 else 0)
        mdds.append(m)
        if np.std(sim_rets) > 1e-6: sharpes.append(np.mean(sim_rets)/np.std(sim_rets)*np.sqrt(252))
    return {
        "p50_capital": float(np.percentile(final_caps, 50)),
        "p95_max_drawdown": float(np.percentile(mdds, 95)),
        "p50_sharpe": float(np.percentile(sharpes, 50)) if sharpes else 0.0
    }

# ── Endpoint ────────────────────────────────────────────────────────────────

@router.post("/run", response_model=BacktestResponse)
async def run_backtest(req: BacktestRequest, db: AsyncSession = Depends(get_db)):
    start_time = time.time()
    try:
        # 1. Carrega Estratégias e Moedas
        raw_list = []
        genome_to_symbol = {}
        
        if req.portfolio_id:
            p = await db.get(SavedPortfolioModel, req.portfolio_id)
            if not p: raise HTTPException(404, "Portfólio não encontrado")
            for gid in p.genome_ids:
                res = await db.execute(select(StrategyGenomeModel, EvolutionRun.symbol).join(EvolutionRun).where(StrategyGenomeModel.genome_id == gid))
                row = res.first()
                if row:
                    raw_list.append(row[0].genome_json)
                    genome_to_symbol[row[0].genome_id] = row[1]
        elif req.ensemble_genome_ids:
            for gid in req.ensemble_genome_ids:
                res = await db.execute(select(StrategyGenomeModel, EvolutionRun.symbol).join(EvolutionRun).where(StrategyGenomeModel.genome_id == gid))
                row = res.first()
                if row:
                    raw_list.append(row[0].genome_json)
                    genome_to_symbol[row[0].genome_id] = row[1]
        elif req.genome_id:
            res = await db.execute(select(StrategyGenomeModel).where(StrategyGenomeModel.genome_id == req.genome_id))
            g = res.scalars().first()
            raw_list = [g.genome_json] if g else []
        else:
            raw_list = [req.strategy_params or {}]

        if not raw_list: raise HTTPException(400, "Nenhum genoma carregado")
        strategies = [_sanitize(s) for s in raw_list]
        main_p = strategies[0] if strategies else {}

        # Cache portfolio object para evitar queries repetidas no loop
        _portfolio_obj = None
        if req.portfolio_id:
            _portfolio_obj = await db.get(SavedPortfolioModel, req.portfolio_id)

        # 2. Dados Centralizados
        dfs_map = {}
        target_symbols = list(set([req.symbol.upper()] + list(genome_to_symbol.values())))
        for sym in target_symbols:
            df_sym = await get_klines_central(sym, req.timeframe, req.days, ensure_download=True)
            if df_sym is not None: dfs_map[sym] = df_sym

        df_main = dfs_map.get(req.symbol.upper())
        if df_main is None: raise HTTPException(404, f"Dados insuficientes para {req.symbol}")
        
        prices, highs, lows, vols = df_main["close"].values, df_main["high"].values, df_main["low"].values, df_main["volume"].values
        timestamps = df_main["timestamp"].values

        # 3. Setup Executor
        stmt_cat = select(PinnedSymbolModel.category).where(PinnedSymbolModel.symbol == req.symbol.upper())
        cat_res = (await db.execute(stmt_cat)).scalar_one_or_none()
        executor = RealisticExecutor(initial_capital=req.capital, category=cat_res or "linear")
        scorer = TradeScorer()
        
        # inst_data: (instance, df_do_ativo, params)
        inst_data = []
        for idx, s_params in enumerate(strategies):
            # Identifica o ID do genoma para pegar o símbolo correto
            gid = None
            if req.portfolio_id and _portfolio_obj:
                gid = _portfolio_obj.genome_ids[idx] if idx < len(_portfolio_obj.genome_ids) else None
            elif req.ensemble_genome_ids and idx < len(req.ensemble_genome_ids):
                gid = req.ensemble_genome_ids[idx]
            
            sym = genome_to_symbol.get(gid, req.symbol.upper())
            inst_data.append((get_strategy("combined", s_params), dfs_map.get(sym, df_main), s_params))

        equity_curve = [{"timestamp": int(timestamps[0]), "equity": req.capital}]
        p_win_preds, outcomes = [], []
        lookback, warmup = 500, 150

        # 4. Loop de Simulação (Performance Máxima)
        last_funding_h = -1
        for i in range(warmup, len(df_main)):
            cp, hp, lp, vp, ts = float(prices[i]), float(highs[i]), float(lows[i]), float(vols[i]), int(timestamps[i])
            ts_dt = df_main.index[i]
            
            if ts_dt.hour in [0, 8, 16] and ts_dt.hour != last_funding_h:
                executor.apply_funding_fee(0.0001, cp)
                last_funding_h = ts_dt.hour

            if not executor.is_flat:
                if stop := executor.check_and_apply_stops(cp, hp, lp, volume=vp):
                    p_win_preds.append(getattr(executor.position, 'p_win', 0.5))
                    outcomes.append(1 if stop["pnl"] > 0 else 0)
                    equity_curve.append({"timestamp": ts, "equity": round(executor.capital, 2)})
                    continue

            v_buy, v_sell, confs = 0, 0, []
            for inst, df_ativo, s_params in inst_data:
                # Sincronia rápida com o tempo mestre
                sub = df_ativo[df_ativo.index <= ts_dt].tail(lookback)
                if sub.empty: continue
                sig = inst.compute(sub)
                
                h_win = int(s_params.get("hurst_window", 100))
                hurst = BaseStrategy.hurst_exponent(sub["close"].values[-h_win:]) if len(sub) >= h_win else 0.5
                p_w, _ = scorer.score({"hurst": hurst, "kalman_deviation": 0}, sig.action)
                
                if sig.action == "buy" and p_w >= s_params.get("p_min_threshold", 0.5):
                    v_buy += 1; confs.append(p_w)
                elif sig.action == "sell" and p_w >= s_params.get("p_min_threshold", 0.5):
                    v_sell += 1; confs.append(p_w)

            total_v = len(inst_data)
            action, p_win = "hold", 0.5
            if total_v > 0:
                if v_buy / total_v >= 0.6: action, p_win = "buy", float(np.mean(confs)) if confs else 0.5
                elif v_sell / total_v >= 0.6: action, p_win = "sell", float(np.mean(confs)) if confs else 0.5

            if action == "buy" and executor.is_flat:
                lev = min(float(main_p.get("max_leverage", 1.0)), 10.0)
                if lev > 1.01:
                    conf_f = float(main_p.get("leverage_confidence_floor", 0.55))
                    lev = 1.0 + (lev - 1.0) * (max(0.0, p_win - conf_f) / max(0.01, 1.0 - conf_f))
                
                trade = executor.open_position("long", cp, req.position_size * lev, "fixed", 
                                             main_p.get("stop_loss_pct", 2.0), main_p.get("take_profit_pct", 4.0), volume=vp)
                if trade: executor.position.p_win = p_win
            elif action == "sell" and not executor.is_flat:
                pos_p = getattr(executor.position, 'p_win', 0.5)
                if close := executor.close_position(cp, "signal", volume=vp):
                    p_win_preds.append(pos_p); outcomes.append(1 if close["pnl"] > 0 else 0)
                    equity_curve.append({"timestamp": ts, "equity": round(executor.capital, 2)})

        # 5. Finalização
        stats = executor.get_stats()
        return {
            "symbol": req.symbol.upper(), "timeframe": req.timeframe, 
            "strategy": "Portfolio" if req.portfolio_id else "Ensemble" if total_v > 1 else "Single",
            "capital_initial": req.capital, "capital_final": round(executor.capital, 2),
            "total_pnl": round(executor.capital - req.capital, 2), "total_pnl_pct": round((executor.capital/req.capital - 1)*100, 2),
            "total_trades": stats["total_trades"], "win_trades": stats["win_trades"], "loss_trades": stats["loss_trades"],
            "win_rate": stats["win_rate"], "sharpe_ratio": stats["sharpe_ratio"],
            "max_drawdown_pct": stats["max_drawdown_pct"], "equity_curve": equity_curve, "benchmark": executor.get_benchmark_bh(float(prices[-1])),
            "transaction_costs": {"fees": stats["total_fees"], "slippage": stats["total_slippage_cost"], "funding": stats.get("total_funding_fees", 0), "pct": stats["costs_pct_of_capital"]},
            "trades": executor.closed_trades, 
            "calibration": ProbabilityCalibrator().compute_calibration(p_win_preds, outcomes) if p_win_preds else None,
            "monte_carlo": _run_mc(executor.closed_trades, req.capital, req.position_size),
            "ensemble_mode": total_v > 1, "voters_count": total_v, "candles_used": len(df_main)
        }
    except Exception as e:
        log.error("backtest_failed", error=str(e), exc_info=True)
        raise HTTPException(500, f"Erro interno na simulação: {str(e)}")

BacktestRequest.model_rebuild()
BacktestResponse.model_rebuild()
