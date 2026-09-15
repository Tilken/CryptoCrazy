"""Strategy Lab — bateria de testes LP+hedge (range × hedge ratio × regime).

POST /api/strategy-lab → matriz completa + robustez (DSR/PBO)

Diferença para /api/simulate: o simulador roda UM config; o lab varre o
espaço e responde se algum config tem edge que sobrevive a bootstrap,
mudança de regime e correção por multiple testing.
"""
from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from core.simulator.data import PAIRS, load_market, make_windows, slice_window
from core.simulator.engine import CostParams
from core.simulator.lab import (
    DEFAULT_HEDGE_RATIOS, DEFAULT_WIDTHS_PCT, LabConfig, MIN_DAYS_FOR_LAB, run_lab,
)

logger = logging.getLogger(__name__)
router = APIRouter()

DISCLAIMER = (
    "Bateria de testes sobre dados históricos reais. Os resultados incluem "
    "medidas de fragilidade (DSR, PBO, dispersão entre regimes) justamente "
    "porque o melhor config de uma varredura é, por construção, o mais "
    "contaminado por sorte. Não é recomendação de investimento; a ferramenta "
    "não custodia nem movimenta capital."
)


class LabCosts(BaseModel):
    pool_fee_pct: float = Field(0.05, ge=0, le=5)
    slippage_pct: float = Field(0.05, ge=0, le=5)
    rebalance_cost_pct: float = Field(0.15, ge=0, le=5)
    perp_fee_pct: float = Field(0.045, ge=0, le=1)
    gas_per_tx_usd: float = Field(0.03, ge=0, le=100)
    min_order_usd: float = Field(10.0, ge=0, le=10_000)
    margin_frac: float = Field(0.20, ge=0.05, le=0.9)
    delta_drift_max_pct: float = Field(25.0, ge=1, le=100)


class LabRequest(BaseModel):
    pair: str = "ETH/USDC"
    pool: str = "uniswap_v3_base"
    capital_usd: float = Field(1000.0, ge=10, le=10_000_000)
    window: str = "last_12m"
    fee_haircut_pct: float = Field(100.0, ge=10, le=100)
    include_asymmetric: bool = True
    n_paths: int = Field(150, ge=50, le=400)
    horizon_days: int = Field(180, ge=30, le=365)
    segment_days: int = Field(90, ge=45, le=180)
    seed: int = Field(42, ge=0, le=10_000_000)
    selected_range_key: Optional[str] = None
    # meia-largura do LP médio do pool (base do apyBase). 0 = sem ajuste.
    concentration_ref_pct: float = Field(17.5, ge=0, le=100)
    include_dynamic: bool = True
    dynamic_warmup_days: int = Field(120, ge=40, le=400)
    costs: LabCosts = LabCosts()


@router.get("/meta")
async def lab_meta() -> dict:
    """Eixos varridos + defaults (a UI monta os controles a partir daqui)."""
    return {
        "widths_pct": list(DEFAULT_WIDTHS_PCT),
        "hedge_ratios": list(DEFAULT_HEDGE_RATIOS),
        "defaults": LabRequest().model_dump(),
        "min_days": MIN_DAYS_FOR_LAB,
        "disclaimer": DISCLAIMER,
    }


@router.post("")
async def strategy_lab(req: LabRequest) -> dict:
    try:
        market = await load_market(req.pair, req.pool)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"falha ao obter dados: {e}")

    series_all = market["series"]
    windows = make_windows(series_all)
    win_meta = next((w for w in windows if w["key"] == req.window), None)
    window_fallback = False
    window_key = req.window
    if win_meta is None:
        win_meta = next((w for w in windows if w["key"] == "full"), None)
        if win_meta is None:
            raise HTTPException(status_code=400, detail=f"janela inválida: {req.window}")
        window_key, window_fallback = "full", True
    series = slice_window(series_all, window_key)
    # Dias imediatamente ANTES da janela: só alimentam os sinais do hedge
    # dinâmico (EMA/Hurst). Não entram no resultado e não são look-ahead.
    n_before = len(series_all) - len(series)
    warmup = series_all[max(0, n_before - req.dynamic_warmup_days):n_before]

    if len(series) < MIN_DAYS_FOR_LAB:
        raise HTTPException(
            status_code=400,
            detail=f"janela com {len(series)}d — o lab precisa de {MIN_DAYS_FOR_LAB}d")

    cfg = LabConfig(
        capital_usd=req.capital_usd,
        costs=CostParams(**req.costs.model_dump()),
        fee_haircut=req.fee_haircut_pct / 100.0,
        model=market.get("model", "univ3"),
        model_params=market.get("model_params") or {},
        include_asym=req.include_asymmetric,
        n_paths=req.n_paths,
        horizon_days=req.horizon_days,
        segment_days=req.segment_days,
        seed=req.seed,
        concentration_ref=(req.concentration_ref_pct / 100.0
                           if req.concentration_ref_pct > 0 else None),
        include_dynamic=req.include_dynamic,
        dynamic_warmup_days=req.dynamic_warmup_days,
    )

    try:
        out = await asyncio.to_thread(run_lab, series, cfg,
                                      req.selected_range_key, warmup)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("strategy lab falhou")
        raise HTTPException(status_code=500, detail=f"lab falhou: {e}")

    return {
        "disclaimer": DISCLAIMER,
        "inputs": req.model_dump(),
        "market": {
            "pair": req.pair, "pool": req.pool,
            "pool_label": PAIRS[req.pair]["pools"][req.pool]["label"],
            "model": cfg.model, "chain": market.get("chain", ""),
            "window": win_meta, "window_fallback": window_fallback,
            "data_notes": market.get("data_notes", []),
            "data_fetched_at": market.get("fetched_at_iso"),
            "sources": market.get("sources"),
        },
        **out,
    }
