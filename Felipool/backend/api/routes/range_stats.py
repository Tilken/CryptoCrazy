"""Calculadora estatística de range — POST /api/range-stats.

Estatística descritiva (block bootstrap sobre dados reais), NÃO otimizador:
mostra distribuições por largura de range; o usuário decide sozinho.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from core.simulator.data import PAIRS, load_market, make_windows, slice_window
from core.simulator.engine import CostParams
from core.simulator.range_stats import (
    compute_range_stats, regime_summary,
    DEFAULT_HORIZON, DEFAULT_N_PATHS, MAX_N_PATHS, LOW_SAMPLE_DAYS,
)
from routes.simulate import SimCosts, DISCLAIMER

logger = logging.getLogger(__name__)
router = APIRouter()


class RangeStatsRequest(BaseModel):
    pair: str = "cbBTC/USDC"
    pool: str = "uniswap_v3_base"
    window: str = "last_12m"
    capital_usd: float = Field(1000.0, ge=10, le=10_000_000)
    range_width_pct: float = Field(10.0, ge=0.5, le=90)
    hedge_enabled: bool = True
    hedge_ratio_pct: float = Field(100.0, ge=0, le=100)
    horizon_days: int = Field(DEFAULT_HORIZON, ge=14, le=365)
    n_paths: int = Field(DEFAULT_N_PATHS, ge=50, le=MAX_N_PATHS)
    fee_haircut_pct: float = Field(100.0, ge=10, le=100)
    seed: int = Field(42, ge=0)
    costs: SimCosts = SimCosts()


@router.post("")
async def range_stats(req: RangeStatsRequest) -> dict:
    try:
        market = await load_market(req.pair, req.pool)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"falha ao obter dados: {e}")

    series_all = market["series"]
    windows = make_windows(series_all)
    if not windows:
        raise HTTPException(status_code=502, detail="série histórica insuficiente")

    win_meta = next((w for w in windows if w["key"] == req.window), None)
    window_fallback = False
    window_key = req.window
    if win_meta is None:
        win_meta = next((w for w in windows if w["key"] == "full"), windows[0])
        window_key = win_meta["key"]
        window_fallback = True
    series = slice_window(series_all, window_key)

    model = market.get("model", "univ3")
    model_params = market.get("model_params") or {}
    costs = CostParams(**req.costs.model_dump())
    ratio = (req.hedge_ratio_pct / 100.0) if req.hedge_enabled else 0.0
    haircut = req.fee_haircut_pct / 100.0

    sample_days = len(series)
    low_sample = (
        f"Amostra de apenas {sample_days} dias — bandas de confiança "
        f"sub-estimam a incerteza real (poucos regimes observados)."
        if sample_days < LOW_SAMPLE_DAYS else None
    )

    try:
        stats = compute_range_stats(
            series, req.capital_usd, req.range_width_pct / 100.0, costs, ratio,
            haircut, model, model_params,
            horizon_days=req.horizon_days, n_paths=req.n_paths, seed=req.seed,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    regimes = []
    for w in windows:
        s = slice_window(series_all, w["key"])
        summ = regime_summary(s, req.capital_usd, req.range_width_pct / 100.0,
                              costs, ratio, haircut, model, model_params,
                              req.horizon_days, seed=req.seed)
        if summ is not None:
            regimes.append({"key": w["key"], "label": w["label"],
                            "asset_move_pct": w["asset_move_pct"],
                            "days": w["days"], **summ})

    return {
        "disclaimer": DISCLAIMER,
        "inputs": req.model_dump(),
        "market": {
            "pair": req.pair, "pool": req.pool,
            "pool_label": PAIRS[req.pair]["pools"][req.pool]["label"],
            "model": model, "chain": market.get("chain", ""),
            "window": win_meta, "window_fallback": window_fallback,
            "sample_days": sample_days,
            "low_sample_warning": low_sample,
            "data_notes": market.get("data_notes", []),
            "data_fetched_at": market.get("fetched_at_iso"),
        },
        "method": stats["method"],
        "selected": stats["selected"],
        "tradeoff": stats["tradeoff"],
        "regimes": regimes,
    }
