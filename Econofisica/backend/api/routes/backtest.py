"""
Rota de Backtest V5 — Evolution-Aligned.

Usa EXATAMENTE a mesma lógica de trade do motor de evolução (fitness.py):
  - Mesmos pesos de scorer (evoluídos, não defaults)
  - Mesmas 16+ features físicas + microestrutura
  - Mesmos trades LONG + SHORT com SL/TP
  - Mesmas fees, slippage, leverage, risk modifiers
"""
import json
import logging
import time
from typing import Optional, List, Dict, Any
from collections import defaultdict

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.database.db import get_db
from backend.database.models import StrategyGenomeModel, SavedPortfolioModel, EvolutionRun
from backend.core.strategies import get_strategy
from backend.core.strategies.base import BaseStrategy
from backend.core.data.central import get_klines_central
from backend.core.probability.scorer import TradeScorer, ScorerWeights
from backend.core.probability.calibration import ProbabilityCalibrator
from backend.core.physics.features import PhysicsFeatures
from backend.core.logging_config import get_logger
from backend.evolution.core.genome import StrategyGenome
from backend.evolution.fitness import (
    _compute_physics_block,
    _PHYSICS_INTERVAL,
    _MICRO_INTERVAL,
    _DEFAULT_FEE_RATE,
)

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

# ── Core Backtest Engine (aligned with fitness.py) ───────────────────────────

def _backtest_single_genome(
    genome: StrategyGenome,
    df: pd.DataFrame,
    capital: float = 1000.0,
    position_size: float = 100.0,
    timeframe: str = "1h",
) -> dict:
    """
    Roda backtest usando EXATAMENTE a mesma lógica de _evaluate_single_window()
    do motor de evolução (fitness.py), mas captura timestamps e detalhes de trades.

    Returns dict com: capital_final, trades, equity_curve, candles_used, fees_total.
    """
    strategy_params = genome.get_strategy_params()
    strategy = get_strategy("combined", strategy_params)

    # Scorer com pesos EVOLUÍDOS (não defaults!)
    scorer = TradeScorer(ScorerWeights(
        w_hurst=genome.w_hurst,
        w_entropy=genome.w_entropy,
        w_kalman=genome.w_kalman,
        w_dfa=genome.w_dfa,
        w_vol=genome.w_vol,
        w_stability=genome.w_stability,
        w_tsallis=genome.w_tsallis,
        w_lyapunov=genome.w_lyapunov,
        w_psd=genome.w_psd,
        w_autocorr=genome.w_autocorr,
        w_ising_chi=genome.w_ising_chi,
        w_obi=genome.w_obi,
        w_tfi=genome.w_tfi,
        w_vpin=genome.w_vpin,
        w_oi=genome.w_oi,
    ))

    n = len(df)
    warmup = max(strategy.params.get("warmup", 50) + 10, int(genome.hurst_window) + 10)
    lookback = max(500, warmup + 50)

    prices = df["close"].values.astype(np.float64)
    highs = df["high"].values.astype(np.float64)
    lows = df["low"].values.astype(np.float64)
    opens = df["open"].values.astype(np.float64)
    volumes = df["volume"].values.astype(np.float64) if "volume" in df.columns else np.ones(n, dtype=np.float64)
    timestamps = df.index  # DatetimeIndex

    # Pre-computation (same as fitness.py)
    returns_full = np.diff(np.log(prices + 1e-10))
    kalman_xs_full, _ = BaseStrategy.kalman_filter(prices, genome.kalman_q, genome.kalman_r)

    # State
    cap = capital
    position = None
    trades = []
    equity_curve = [{"timestamp": _ts_ms(timestamps[0]), "equity": capital}]
    _phys_cache = {}
    _micro_cache = {}
    fees_total = 0.0

    _fee = _DEFAULT_FEE_RATE

    for i in range(warmup, n):
        current_price = float(prices[i])
        high_price = float(highs[i])
        low_price = float(lows[i])
        ts_ms = _ts_ms(timestamps[i])

        # ── SL/TP Check (same logic as fitness.py lines 687-712) ──
        if position:
            sl_hit = tp_hit = False
            if position["direction"] == "long":
                sl_hit = position["sl"] > 0 and low_price <= position["sl"]
                tp_hit = position["tp"] > 0 and high_price >= position["tp"]
            else:  # short
                sl_hit = position["sl"] > 0 and high_price >= position["sl"]
                tp_hit = position["tp"] > 0 and low_price <= position["tp"]

            if sl_hit or tp_hit:
                exit_price = position["sl"] if sl_hit else position["tp"]
                reason = "stop_loss" if sl_hit else "take_profit"
                # FEE on CAPITAL (not on price) — fixes B1
                exit_fee = exit_price * position["quantity"] * _fee
                if position["direction"] == "long":
                    gross_pnl = (exit_price - position["entry_price"]) * position["quantity"]
                else:
                    gross_pnl = (position["entry_price"] - exit_price) * position["quantity"]
                pnl = gross_pnl - position["entry_fee"] - exit_fee
                fees_total += position["entry_fee"] + exit_fee
                cap += position["usdt_in"] + pnl
                pnl_pct = pnl / max(position["usdt_in"], 1e-8) * 100
                trades.append({
                    "direction": position["direction"],
                    "entry_time": position["entry_time"],
                    "entry_price": round(position["raw_entry"], 4),
                    "exit_time": str(timestamps[i]),
                    "exit_price": round(exit_price, 4),
                    "pnl": round(float(pnl), 4),
                    "pnl_pct": round(float(pnl_pct), 2),
                    "reason": reason,
                })
                equity_curve.append({"timestamp": ts_ms, "equity": round(cap, 2)})
                position = None
                continue

        # ── Strategy signal (same as fitness.py line 680) ──
        lb_start = max(0, i + 1 - lookback)
        sub_df = df.iloc[lb_start:i + 1]
        signal = strategy.compute(sub_df)

        # ── Physics features with cache (same as fitness.py lines 716-731) ──
        # ANTI-LOOK-AHEAD: _compute_physics_block uses only data up to bar i inclusive
        # (prices[:i+1] for close, returns_full[:i] for returns). Verified in fitness.py.
        block = i // _PHYSICS_INTERVAL
        if block not in _phys_cache:
            _phys_cache[block] = _compute_physics_block(
                genome, prices, returns_full, i,
                highs=highs, lows=lows, opens=opens, volumes=volumes,
                global_cache=None,  # No shared cache in standalone backtest
                timeframe=timeframe,
            )

        hurst, entropy, dfa_alpha, vol_ratio, regime_stability, levy_tail, \
            tsallis_s, lyap, psd_b, autocorr, skewness, illiquidity, ising_chi = _phys_cache[block]

        # Kalman deviation (same as fitness.py lines 734-742)
        fair_price = float(kalman_xs_full[i])
        if not np.isfinite(fair_price):
            fair_price = current_price
        kalman_std = max(
            np.std(prices[max(0, i - 20):i + 1]) * genome.kalman_k, 1e-10
        )
        kalman_deviation = (current_price - fair_price) / kalman_std
        if not np.isfinite(kalman_deviation):
            kalman_deviation = 0.0

        features = {
            "hurst": hurst, "entropy": entropy, "dfa_alpha": dfa_alpha,
            "vol_ratio": vol_ratio, "regime_stability": regime_stability,
            "levy_tail": levy_tail, "kalman_deviation": kalman_deviation,
            "tsallis_entropy": tsallis_s, "lyapunov_exponent": lyap,
            "psd_beta": psd_b, "autocorrelation": autocorr,
            "ising_susceptibility": ising_chi,
        }

        # Microstructure proxies (same as fitness.py lines 756-777)
        micro_block = i // _MICRO_INTERVAL
        if micro_block not in _micro_cache:
            _micro_cache[micro_block] = (
                PhysicsFeatures.obi_proxy(opens[:i + 1], highs[:i + 1], lows[:i + 1], prices[:i + 1]),
                PhysicsFeatures.tfi_proxy(opens[:i + 1], highs[:i + 1], lows[:i + 1], prices[:i + 1], volumes[:i + 1]),
                PhysicsFeatures.vpin_proxy_ohlcv(opens[:i + 1], highs[:i + 1], lows[:i + 1], prices[:i + 1], volumes[:i + 1]),
                PhysicsFeatures.oi_change_from_series(None, i),
            )
        obi, tfi, vpin, oi_change = _micro_cache[micro_block]
        features["obi"] = obi
        features["tfi"] = tfi
        features["vpin"] = vpin
        features["oi_change"] = oi_change

        if i >= 1:
            delta_price = prices[i] - prices[i - 1]
            features["oi_price_divergence"] = float(np.sign(oi_change) * np.sign(delta_price))
        else:
            features["oi_price_divergence"] = 0.0

        p_win, _ = scorer.score(features, signal.action)

        # ── Risk modifiers (same as fitness.py lines 794-805) ──
        risk_mult = 1.0
        if skewness < -1.0:
            risk_mult *= 0.75
        if vpin > 0.5:
            vpin_scale = 1.0 - 0.75 * min(1.0, (vpin - 0.5) / 0.5)
            risk_mult *= max(0.25, vpin_scale)
        slippage_extra = 0.001 if illiquidity > 0.7 else 0.0

        # ── Leverage (same as fitness.py lines 781-792) ──
        effective_leverage = 1.0
        if genome.max_leverage > 1.01:
            max_lev = min(float(genome.max_leverage), 10.0)
            p_excess = max(0.0, p_win - genome.leverage_confidence_floor)
            p_range = max(0.01, 1.0 - genome.leverage_confidence_floor)
            lev_ratio = min(1.0, p_excess / p_range)
            effective_leverage = float(np.clip(1.0 + (max_lev - 1.0) * lev_ratio, 1.0, 10.0))

        # ── Trade execution: LONG + SHORT (same as fitness.py lines 811-878) ──

        # OPEN LONG — fees on CAPITAL (not price) — fixes B1/B3
        if signal.action == "buy" and position is None and p_win >= genome.p_min_threshold:
            max_usdt = cap / (1 + _fee)  # reserve room for entry fee
            usdt = min(position_size * effective_leverage * risk_mult, max_usdt)
            if usdt > 1.0:
                entry_p = current_price * (1 + slippage_extra)  # slippage on price only
                qty = usdt / entry_p
                entry_fee = usdt * _fee  # fee deducted from capital
                cap -= usdt + entry_fee
                position = {
                    "direction": "long",
                    "entry_price": entry_p,
                    "raw_entry": current_price,
                    "quantity": qty,
                    "usdt_in": usdt,
                    "entry_fee": entry_fee,
                    "sl": current_price * (1 - genome.stop_loss_pct / 100),
                    "tp": current_price * (1 + genome.take_profit_pct / 100),
                    "p_win": p_win,
                    "entry_time": str(timestamps[i]),
                }

        # CLOSE LONG — fees on CAPITAL — fixes B1
        elif signal.action == "sell" and position is not None and position["direction"] == "long":
            exit_p = current_price * (1 - slippage_extra)  # slippage on price only
            exit_fee = exit_p * position["quantity"] * _fee
            gross_pnl = (exit_p - position["entry_price"]) * position["quantity"]
            pnl = gross_pnl - position["entry_fee"] - exit_fee
            fees_total += position["entry_fee"] + exit_fee
            cap += position["usdt_in"] + pnl
            pnl_pct = pnl / max(position["usdt_in"], 1e-8) * 100
            trades.append({
                "direction": "long",
                "entry_time": position["entry_time"],
                "entry_price": round(position["raw_entry"], 4),
                "exit_time": str(timestamps[i]),
                "exit_price": round(current_price, 4),
                "pnl": round(float(pnl), 4),
                "pnl_pct": round(float(pnl_pct), 2),
                "reason": "signal",
            })
            equity_curve.append({"timestamp": ts_ms, "equity": round(cap, 2)})
            position = None

        # OPEN SHORT — fees on CAPITAL — fixes B1/B3 (was reducing entry price!)
        elif signal.action == "sell" and position is None and p_win >= genome.p_min_threshold:
            max_usdt = cap / (1 + _fee)  # reserve room for entry fee
            usdt = min(position_size * effective_leverage * risk_mult, max_usdt)
            if usdt > 1.0:
                entry_p = current_price * (1 - slippage_extra)  # slippage: sell at slightly lower
                qty = usdt / entry_p
                entry_fee = usdt * _fee  # fee deducted from capital
                cap -= usdt + entry_fee
                position = {
                    "direction": "short",
                    "entry_price": entry_p,
                    "raw_entry": current_price,
                    "quantity": qty,
                    "usdt_in": usdt,
                    "entry_fee": entry_fee,
                    "sl": current_price * (1 + genome.stop_loss_pct / 100),
                    "tp": current_price * (1 - genome.take_profit_pct / 100),
                    "p_win": p_win,
                    "entry_time": str(timestamps[i]),
                }

        # CLOSE SHORT — fees on CAPITAL — fixes B1
        elif signal.action == "buy" and position is not None and position["direction"] == "short":
            exit_p = current_price * (1 + slippage_extra)  # slippage: buy back at slightly higher
            exit_fee = exit_p * position["quantity"] * _fee
            gross_pnl = (position["entry_price"] - exit_p) * position["quantity"]
            pnl = gross_pnl - position["entry_fee"] - exit_fee
            fees_total += position["entry_fee"] + exit_fee
            cap += position["usdt_in"] + pnl
            pnl_pct = pnl / max(position["usdt_in"], 1e-8) * 100
            trades.append({
                "direction": "short",
                "entry_time": position["entry_time"],
                "entry_price": round(position["raw_entry"], 4),
                "exit_time": str(timestamps[i]),
                "exit_price": round(current_price, 4),
                "pnl": round(float(pnl), 4),
                "pnl_pct": round(float(pnl_pct), 2),
                "reason": "signal",
            })
            equity_curve.append({"timestamp": ts_ms, "equity": round(cap, 2)})
            position = None

    # ── Close remaining position at end of data ──
    if position:
        last_price = float(prices[-1])
        ts_ms = _ts_ms(timestamps[-1])
        exit_fee = last_price * position["quantity"] * _fee
        if position["direction"] == "long":
            gross_pnl = (last_price - position["entry_price"]) * position["quantity"]
        else:
            gross_pnl = (position["entry_price"] - last_price) * position["quantity"]
        pnl = gross_pnl - position["entry_fee"] - exit_fee
        fees_total += position["entry_fee"] + exit_fee
        cap += position["usdt_in"] + pnl
        pnl_pct = pnl / max(position["usdt_in"], 1e-8) * 100
        trades.append({
            "direction": position["direction"],
            "entry_time": position["entry_time"],
            "entry_price": round(position["raw_entry"], 4),
            "exit_time": str(timestamps[-1]),
            "exit_price": round(last_price, 4),
            "pnl": round(float(pnl), 4),
            "pnl_pct": round(float(pnl_pct), 2),
            "reason": "end_of_data",
        })
        equity_curve.append({"timestamp": ts_ms, "equity": round(cap, 2)})

    # Validation — sanity checks (B3)
    # SEC-05: use explicit raise, not `assert` (asserts are compiled out with `python -O`
    # and would silently let NaN/negative-capital slip through to the user).
    eq_vals = [p["equity"] for p in equity_curve]
    if any(np.isnan(v) for v in eq_vals):
        raise ValueError("NaN na equity curve — bug de calculo")
    if cap < 0:
        raise ValueError(f"Capital negativo: {cap} — bug nos fees")

    return {
        "capital_final": cap,
        "trades": trades,
        "equity_curve": equity_curve,
        "candles_used": n,
        "fees_total": fees_total,
    }


def _ts_ms(ts) -> int:
    """Convert pandas Timestamp or numpy datetime64 to milliseconds."""
    try:
        return int(pd.Timestamp(ts).timestamp() * 1000)
    except Exception:
        return int(time.time() * 1000)


def _genome_from_dict(d: dict) -> StrategyGenome:
    """Create StrategyGenome from a genome_json dict (handles both raw and strategy_params formats)."""
    try:
        return StrategyGenome.from_dict(d)
    except Exception as e:
        log.warning("genome_from_dict_fallback", error=str(e), genome_keys=list(d.keys()) if d else [])
        return StrategyGenome()


# ── Helpers ──────────────────────────────────────────────────────────────────

def _compute_stats(trades: list, equity_curve: list, capital: float, final_cap: float) -> dict:
    """Compute aggregate stats from detailed trade list."""
    total_trades = len(trades)
    win_trades = len([t for t in trades if t["pnl"] > 0])
    loss_trades = total_trades - win_trades
    win_rate = round((win_trades / total_trades * 100) if total_trades > 0 else 0.0, 2)

    # Sharpe from equity returns
    if len(equity_curve) >= 3:
        eq_vals = np.array([p["equity"] for p in equity_curve], dtype=float)
        eq_rets = np.diff(eq_vals) / np.maximum(eq_vals[:-1], 1e-10)
        std_r = float(np.std(eq_rets))
        sharpe = round(float((np.mean(eq_rets) / std_r) * np.sqrt(252)) if std_r > 1e-9 else 0.0, 3)
    else:
        sharpe = 0.0

    # Max drawdown
    eq_vals = [p["equity"] for p in equity_curve]
    peak = eq_vals[0]
    mdd = 0.0
    for v in eq_vals:
        peak = max(peak, v)
        dd = (peak - v) / peak * 100 if peak > 0 else 0
        mdd = max(mdd, dd)

    return {
        "total_trades": total_trades,
        "win_trades": win_trades,
        "loss_trades": loss_trades,
        "win_rate": win_rate,
        "sharpe_ratio": sharpe,
        "max_drawdown_pct": round(mdd, 2),
    }


def _run_mc(trades: list, cap: float, position_size: float = None, n_simulations: int = 200):
    if len(trades) < 5:
        return {}
    rets = np.array([t["pnl_pct"] / 100 for t in trades if "pnl_pct" in t])
    if len(rets) < 5:
        return {}
    pos_frac = (position_size / cap) if position_size and cap > 0 else 0.1
    final_caps, mdds, sharpes = [], [], []
    for _ in range(n_simulations):
        sim_rets = np.random.choice(rets, size=len(rets), replace=True)
        sim_eq = [cap]
        c = cap
        for r in sim_rets:
            p = c * pos_frac * r
            c += p
            sim_eq.append(c)
        final_caps.append(c)
        peak = sim_eq[0]
        m = 0.0
        for v in sim_eq:
            peak = max(peak, v)
            m = max(m, (peak - v) / peak * 100 if peak > 0 else 0)
        mdds.append(m)
        if np.std(sim_rets) > 1e-6:
            sharpes.append(np.mean(sim_rets) / np.std(sim_rets) * np.sqrt(252))
    return {
        "p50_capital": float(np.percentile(final_caps, 50)),
        "p95_max_drawdown": float(np.percentile(mdds, 95)),
        "p50_sharpe": float(np.percentile(sharpes, 50)) if sharpes else 0.0,
    }


# ── Endpoint ────────────────────────────────────────────────────────────────

@router.post("/run", response_model=BacktestResponse)
async def run_backtest(req: BacktestRequest, db: AsyncSession = Depends(get_db)):
    start_time = time.time()
    try:
        # 1. Load genomes
        raw_list = []
        genome_to_symbol = {}
        portfolio_weights = {}

        if req.portfolio_id:
            p = await db.get(SavedPortfolioModel, req.portfolio_id)
            if not p:
                log.warning("portfolio_not_found", portfolio_id=req.portfolio_id)
                raise HTTPException(404, f"Portfolio nao encontrado: {req.portfolio_id}")
            # Deserialize JSON columns (may be string or native)
            p_genome_ids = p.genome_ids if isinstance(p.genome_ids, list) else json.loads(p.genome_ids) if p.genome_ids else []
            p_weights = p.weights if isinstance(p.weights, dict) else json.loads(p.weights) if p.weights else {}
            portfolio_weights = p_weights
            log.info("portfolio_loaded", portfolio_id=req.portfolio_id, name=p.name, n_genomes=len(p_genome_ids))
            for gid in p_genome_ids:
                res = await db.execute(
                    select(StrategyGenomeModel, EvolutionRun.symbol)
                    .join(EvolutionRun)
                    .where(StrategyGenomeModel.genome_id == gid)
                )
                row = res.first()
                if row:
                    raw_list.append(row[0].genome_json)
                    genome_to_symbol[row[0].genome_id] = row[1]
        elif req.ensemble_genome_ids:
            for gid in req.ensemble_genome_ids:
                res = await db.execute(
                    select(StrategyGenomeModel, EvolutionRun.symbol)
                    .join(EvolutionRun)
                    .where(StrategyGenomeModel.genome_id == gid)
                )
                row = res.first()
                if row:
                    raw_list.append(row[0].genome_json)
                    genome_to_symbol[row[0].genome_id] = row[1]
        elif req.genome_id:
            res = await db.execute(
                select(StrategyGenomeModel).where(StrategyGenomeModel.genome_id == req.genome_id)
            )
            g = res.scalars().first()
            raw_list = [g.genome_json] if g else []
        else:
            raw_list = [req.strategy_params or {}]

        if not raw_list:
            log.warning("no_genomes_loaded", portfolio_id=req.portfolio_id, genome_id=req.genome_id)
            raise HTTPException(400, f"Nenhum genoma carregado (portfolio_id={req.portfolio_id}, genome_id={req.genome_id})")

        # 2. Resolve per-genome symbol (handle comma-separated EvolutionRun.symbol)
        # Legacy portfolio evolutions stored "BTCUSDT,ETHUSDT,..." as combined symbol.
        # Split them and try to assign from genome_json._evolved_symbol or from portfolio.
        resolved_genome_symbols = {}
        for gid, sym in genome_to_symbol.items():
            if "," in sym:
                # Legacy combined symbol — check genome_json for _evolved_symbol
                for gd in raw_list:
                    if gd.get("genome_id") == gid and gd.get("_evolved_symbol"):
                        resolved_genome_symbols[gid] = gd["_evolved_symbol"]
                        break
                else:
                    # Can't determine — leave as-is for now
                    resolved_genome_symbols[gid] = sym.split(",")[0].strip()
            else:
                resolved_genome_symbols[gid] = sym
        genome_to_symbol = resolved_genome_symbols

        # 3. Load data — try cache first, download only if missing
        import asyncio as _aio

        dfs_map = {}
        all_individual_symbols = set()
        for sym in [req.symbol.upper()] + list(genome_to_symbol.values()):
            for s in sym.split(","):
                s = s.strip().upper()
                if s:
                    all_individual_symbols.add(s)
        target_symbols = list(all_individual_symbols)

        async def _load_one(sym):
            try:
                # Try cache first (no download) — fast path
                df_sym = await get_klines_central(sym, req.timeframe, req.days, ensure_download=False)
                if df_sym is not None and not df_sym.empty and len(df_sym) >= 100:
                    return sym, df_sym
                # Cache miss or insufficient — download
                log.info("backtest_downloading", symbol=sym, timeframe=req.timeframe, days=req.days)
                df_sym = await get_klines_central(sym, req.timeframe, req.days, ensure_download=True)
                if df_sym is not None and not df_sym.empty:
                    return sym, df_sym
            except Exception as e:
                log.warning("backtest_download_error", symbol=sym, error=str(e))
            return sym, None

        results = await _aio.gather(*[_load_one(s) for s in target_symbols], return_exceptions=True)
        for r in results:
            if isinstance(r, tuple) and r[1] is not None:
                dfs_map[r[0]] = r[1]
            elif isinstance(r, tuple):
                log.warning("backtest_no_data", symbol=r[0], timeframe=req.timeframe, days=req.days)

        # ─── PORTFOLIO MODE: per-symbol independent backtests ─────────
        if req.portfolio_id and len(set(genome_to_symbol.values())) > 1:
            return await _run_portfolio_multi_symbol(
                req, p, raw_list, genome_to_symbol, portfolio_weights, dfs_map,
            )

        # ─── SINGLE / ENSEMBLE MODE ──────────────────────────────────
        # Handle comma-separated symbol (legacy portfolio symbol format)
        main_sym = req.symbol.upper().split(",")[0].strip()
        df_main = dfs_map.get(main_sym)
        if df_main is None:
            available = list(dfs_map.keys()) if dfs_map else []
            raise HTTPException(404, f"Dados insuficientes para {main_sym} ({req.timeframe}, {req.days}d). Disponiveis: {available}. Baixe os dados na aba Assets.")

        # Run all genomes in parallel threads
        import asyncio as _aio_bt
        all_trades = []
        all_equity_points = defaultdict(float)
        total_fees = 0.0

        async def _bt_genome(gd):
            g = _genome_from_dict(gd)
            r = await _aio_bt.to_thread(
                _backtest_single_genome,
                g, df_main, req.capital / len(raw_list), req.position_size / len(raw_list),
                req.timeframe,
            )
            return g.genome_id, r

        bt_results = await _aio_bt.gather(*[_bt_genome(gd) for gd in raw_list], return_exceptions=True)
        genomes_count = 0
        for r in bt_results:
            if isinstance(r, Exception):
                log.warning("backtest_genome_error", error=str(r))
                continue
            gid, result = r
            genomes_count += 1
            for t in result["trades"]:
                t["genome_id"] = gid
                all_trades.append(t)
            for pt in result["equity_curve"]:
                all_equity_points[pt["timestamp"]] += pt["equity"]
            total_fees += result["fees_total"]

        # Build combined equity curve
        sorted_ts = sorted(all_equity_points.keys())
        equity_curve = [{"timestamp": ts, "equity": round(all_equity_points[ts], 2)} for ts in sorted_ts]
        if not equity_curve:
            equity_curve = [{"timestamp": int(time.time() * 1000), "equity": req.capital}]

        final_capital = equity_curve[-1]["equity"] if equity_curve else req.capital
        # MED-16: _compute_stats + _run_mc são O(n) com n_simulations=200 —
        # rodam fora do event loop pra não bloquear outras requests.
        stats = await _aio_bt.to_thread(_compute_stats, all_trades, equity_curve, req.capital, final_capital)
        monte_carlo = await _aio_bt.to_thread(_run_mc, all_trades, req.capital, req.position_size)

        # Benchmark (buy & hold)
        first_price = float(df_main["close"].values[0])
        last_price = float(df_main["close"].values[-1])
        bh_return_pct = round((last_price / first_price - 1) * 100, 4)
        strategy_return_pct = round((final_capital / req.capital - 1) * 100, 4)

        return {
            "symbol": req.symbol.upper(),
            "timeframe": req.timeframe,
            "strategy": "Ensemble" if genomes_count > 1 else "Evolution",
            "capital_initial": req.capital,
            "capital_final": round(final_capital, 2),
            "total_pnl": round(final_capital - req.capital, 2),
            "total_pnl_pct": strategy_return_pct,
            "total_trades": stats["total_trades"],
            "win_trades": stats["win_trades"],
            "loss_trades": stats["loss_trades"],
            "win_rate": stats["win_rate"],
            "sharpe_ratio": stats["sharpe_ratio"],
            "max_drawdown_pct": stats["max_drawdown_pct"],
            "equity_curve": equity_curve,
            "benchmark": {
                "bh_return_pct": bh_return_pct,
                "bh_final_capital": round(req.capital * (1 + bh_return_pct / 100), 2),
                "strategy_return_pct": strategy_return_pct,
                "alpha": round(strategy_return_pct - bh_return_pct, 4),
            },
            "transaction_costs": {
                "fees": round(total_fees, 4),
                "slippage": 0.0,
                "funding": 0.0,
                "pct": round(total_fees / max(req.capital, 1) * 100, 4),
            },
            "trades": all_trades,
            "calibration": None,
            "monte_carlo": monte_carlo,
            "ensemble_mode": genomes_count > 1,
            "voters_count": genomes_count,
            "candles_used": len(df_main),
        }
    except HTTPException:
        raise
    except Exception as e:
        log.error("backtest_failed", error=str(e), exc_info=True)
        raise HTTPException(500, f"Erro interno na simulacao: {str(e)}")


async def _run_portfolio_multi_symbol(
    req: BacktestRequest,
    portfolio: SavedPortfolioModel,
    raw_list: list,
    genome_to_symbol: dict,
    portfolio_weights: dict,
    dfs_map: dict,
) -> dict:
    """Multi-symbol portfolio: independent backtest per symbol, aggregated results."""

    # Group genomes by symbol
    symbol_genomes: Dict[str, List[dict]] = defaultdict(list)
    symbol_weight: Dict[str, float] = defaultdict(float)

    p_genome_ids = portfolio.genome_ids if isinstance(portfolio.genome_ids, list) else json.loads(portfolio.genome_ids) if portfolio.genome_ids else []
    for idx, gid in enumerate(p_genome_ids):
        sym = genome_to_symbol.get(gid)
        if sym and idx < len(raw_list):
            symbol_genomes[sym].append(raw_list[idx])
            symbol_weight[sym] += portfolio_weights.get(gid, 1.0 / max(len(p_genome_ids), 1))

    # Normalize weights
    total_w = sum(symbol_weight.values()) or 1.0
    for sym in symbol_weight:
        symbol_weight[sym] /= total_w

    # Run independent backtest per symbol
    all_trades = []
    all_equity_points = defaultdict(float)
    total_fees = 0.0
    total_candles = 0

    # Run all genome backtests in parallel threads
    import asyncio as _aio_pf

    async def _bt_one(sym, genome_dict, cap, pos):
        genome = _genome_from_dict(genome_dict)
        return sym, await _aio_pf.to_thread(_backtest_single_genome, genome, dfs_map[sym], cap, pos, req.timeframe)

    tasks = []
    for sym, genomes in symbol_genomes.items():
        df = dfs_map.get(sym)
        if df is None or df.empty:
            log.warning("portfolio_backtest_skip", symbol=sym, reason="no data")
            continue

        sym_capital = req.capital * symbol_weight[sym]
        sym_pos_size = req.position_size * symbol_weight[sym]

        for genome_dict in genomes:
            per_genome_cap = sym_capital / len(genomes)
            per_genome_pos = sym_pos_size / len(genomes)
            tasks.append(_bt_one(sym, genome_dict, per_genome_cap, per_genome_pos))

    bt_results = await _aio_pf.gather(*tasks, return_exceptions=True)
    for r in bt_results:
        if isinstance(r, Exception):
            log.warning("portfolio_backtest_genome_error", error=str(r))
            continue
        sym, result = r
        total_candles = max(total_candles, result["candles_used"])
        total_fees += result["fees_total"]

        for t in result["trades"]:
            t["symbol"] = sym
            all_trades.append(t)

        for pt in result["equity_curve"]:
            all_equity_points[pt["timestamp"]] += pt["equity"]

    # Build aggregated equity curve
    if not all_equity_points:
        all_equity_points[int(time.time() * 1000)] = req.capital
    sorted_ts = sorted(all_equity_points.keys())
    equity_curve = [{"timestamp": ts, "equity": round(all_equity_points[ts], 2)} for ts in sorted_ts]

    final_capital = equity_curve[-1]["equity"] if equity_curve else req.capital
    # MED-16: _compute_stats + _run_mc fora do event loop
    stats = await _aio_pf.to_thread(_compute_stats, all_trades, equity_curve, req.capital, final_capital)
    monte_carlo = await _aio_pf.to_thread(_run_mc, all_trades, req.capital, req.position_size)

    strategy_return_pct = round((final_capital / req.capital - 1) * 100, 4)

    # Benchmark: weighted average B&H
    bh_return_pct = 0.0
    for sym in symbol_genomes:
        df = dfs_map.get(sym)
        if df is not None and len(df) > 1:
            sym_bh = (float(df["close"].values[-1]) / float(df["close"].values[0]) - 1) * 100
            bh_return_pct += sym_bh * symbol_weight.get(sym, 0)

    return {
        "symbol": "+".join(symbol_genomes.keys()),
        "timeframe": req.timeframe,
        "strategy": "Portfolio",
        "capital_initial": req.capital,
        "capital_final": round(final_capital, 2),
        "total_pnl": round(final_capital - req.capital, 2),
        "total_pnl_pct": strategy_return_pct,
        "total_trades": stats["total_trades"],
        "win_trades": stats["win_trades"],
        "loss_trades": stats["loss_trades"],
        "win_rate": stats["win_rate"],
        "sharpe_ratio": stats["sharpe_ratio"],
        "max_drawdown_pct": stats["max_drawdown_pct"],
        "equity_curve": equity_curve,
        "benchmark": {
            "bh_return_pct": round(bh_return_pct, 4),
            "bh_final_capital": round(req.capital * (1 + bh_return_pct / 100), 2),
            "strategy_return_pct": strategy_return_pct,
            "alpha": round(strategy_return_pct - bh_return_pct, 4),
        },
        "transaction_costs": {
            "fees": round(total_fees, 4),
            "slippage": 0.0,
            "funding": 0.0,
            "pct": round(total_fees / max(req.capital, 1) * 100, 4),
        },
        "trades": all_trades,
        "calibration": None,
        "monte_carlo": monte_carlo,
        "ensemble_mode": True,
        "voters_count": len(symbol_genomes),
        "candles_used": total_candles,
    }


BacktestRequest.model_rebuild()
BacktestResponse.model_rebuild()
