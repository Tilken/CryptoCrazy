"""Simulador LP + hedge — endpoints.

GET  /api/simulate/meta   → pares, pools, janelas, defaults, disclaimer
POST /api/simulate        → roda a simulação completa com o config do usuário

Posicionamento: calculadora/simulador com dados históricos. NÃO é
recomendação de investimento e a ferramenta nunca toca capital.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from core.simulator.data import PAIRS, load_market, make_windows, slice_window
from core.simulator.engine import (
    CostParams, run_lp_hedge, run_carry, breakeven_curve,
)
from core.simulator.scenarios import scenario_table

logger = logging.getLogger(__name__)
router = APIRouter()

DISCLAIMER = (
    "Simulação com dados históricos reais (preço, funding, fees de pool). "
    "Desempenho passado não garante resultado futuro. Esta ferramenta é uma "
    "calculadora: não constitui recomendação de investimento, não custodia "
    "nem movimenta capital. As decisões e o risco são exclusivamente do usuário."
)

MAX_CURVE_POINTS = 200


class SimCosts(BaseModel):
    pool_fee_pct: float = Field(0.05, ge=0, le=5)
    slippage_pct: float = Field(0.05, ge=0, le=5)
    rebalance_cost_pct: float = Field(0.15, ge=0, le=5)
    perp_fee_pct: float = Field(0.045, ge=0, le=1)
    gas_per_tx_usd: float = Field(0.03, ge=0, le=100)
    min_order_usd: float = Field(10.0, ge=0, le=10_000)
    margin_frac: float = Field(0.20, ge=0.05, le=0.9)
    delta_drift_max_pct: float = Field(25.0, ge=1, le=100)


class SimRequest(BaseModel):
    pair: str = "cbBTC/USDC"
    pool: str = "uniswap_v3_base"
    capital_usd: float = Field(100.0, ge=10, le=10_000_000)
    range_width_pct: float = Field(10.0, ge=0.5, le=90)
    hedge_enabled: bool = True
    hedge_ratio_pct: float = Field(100.0, ge=0, le=100)
    window: str = "last_12m"
    fee_haircut_pct: float = Field(100.0, ge=10, le=100,
                                   description="corte conservador nas fees do pool")
    costs: SimCosts = SimCosts()


def _downsample(curve: list[dict], max_pts: int = MAX_CURVE_POINTS) -> list[dict]:
    if len(curve) <= max_pts:
        return curve
    step = len(curve) / max_pts
    out = [curve[int(i * step)] for i in range(max_pts)]
    if out[-1] is not curve[-1]:
        out.append(curve[-1])
    return out


@router.get("/meta")
async def get_meta() -> dict:
    """Pares/pools/janelas disponíveis + defaults. Carrega dados (com cache).

    Janelas são POR POOL (fee history difere: DeFiLlama ~12-18m, Meteora 90d).
    pairs[].windows mantido = janelas do primeiro pool (compat com a UI).
    """
    pairs_out = []
    for pair_key, cfg in PAIRS.items():
        pools = []
        for k, v in cfg["pools"].items():
            entry = {"key": k, "label": v["label"],
                     "model": v.get("model", "univ3"), "chain": v.get("chain", "")}
            try:
                market = await load_market(pair_key, k)
                entry["windows"] = make_windows(market["series"])
                entry["data_notes"] = market.get("data_notes", [])
            except Exception as e:
                logger.warning(f"meta: load {pair_key}/{k} falhou: {e}")
                entry["windows"] = []
                entry["data_notes"] = [f"dados indisponíveis: {type(e).__name__}"]
            pools.append(entry)
        pairs_out.append({"key": pair_key, "pools": pools,
                          "windows": pools[0].get("windows", []) if pools else []})
    return {
        "pairs": pairs_out,
        "defaults": SimRequest().model_dump(),
        "disclaimer": DISCLAIMER,
    }


@router.post("")
async def simulate(req: SimRequest) -> dict:
    """Roda: backtest do config + cenários + regimes + breakeven + comparação."""
    try:
        market = await load_market(req.pair, req.pool)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"falha ao obter dados: {e}")

    series_all = market["series"]
    if len(series_all) < 60:
        raise HTTPException(status_code=502, detail="série histórica insuficiente")

    model = market.get("model", "univ3")
    model_params = market.get("model_params") or {}

    windows = make_windows(series_all)
    win_meta = next((w for w in windows if w["key"] == req.window), None)
    window_fallback = False
    window_key = req.window
    if win_meta is None:
        # janela indisponível pra este pool (ex.: Meteora só tem 90d) →
        # cai pro histórico disponível e SINALIZA na resposta
        win_meta = next((w for w in windows if w["key"] == "full"), None)
        if win_meta is None:
            raise HTTPException(status_code=400,
                                detail=f"janela inválida: {req.window} "
                                       f"(opções: {[w['key'] for w in windows]})")
        window_key = "full"
        window_fallback = True
    series = slice_window(series_all, window_key)

    costs = CostParams(**req.costs.model_dump())
    ratio = (req.hedge_ratio_pct / 100.0) if req.hedge_enabled else 0.0
    haircut = req.fee_haircut_pct / 100.0

    # 1) resultado principal
    main = run_lp_hedge(req.capital_usd, req.range_width_pct / 100.0, series,
                        costs, ratio, haircut, model=model, model_params=model_params)

    # 2) cenários estáticos
    lp_usd = req.capital_usd * ((1 - costs.margin_frac) if ratio > 0 else 1.0)
    scenarios = scenario_table(lp_usd, series[-1]["close"],
                               req.range_width_pct / 100.0, ratio,
                               model=model, model_params=model_params)

    # 3) mesmo config em todas as janelas de regime + comparação de estratégias
    windows_out = []
    for w in windows:
        s = slice_window(series_all, w["key"])
        lp_only = run_lp_hedge(req.capital_usd, req.range_width_pct / 100.0, s,
                               costs, 0.0, haircut, model=model, model_params=model_params)
        lp_hedge = run_lp_hedge(req.capital_usd, req.range_width_pct / 100.0, s,
                                costs, ratio if ratio > 0 else 1.0, haircut,
                                model=model, model_params=model_params)
        carry = run_carry(req.capital_usd, s, costs)
        windows_out.append({
            **w,
            "lp_only_ann_pct": lp_only.annualized_pct,
            "lp_hedge_ann_pct": lp_hedge.annualized_pct,
            "carry_ann_pct": carry.annualized_pct,
        })

    # 4) breakeven de capital do config
    breakeven = breakeven_curve(req.range_width_pct / 100.0, series, costs,
                                ratio, haircut, model=model, model_params=model_params)

    # 5) comparação detalhada na janela escolhida
    lp_only_w = run_lp_hedge(req.capital_usd, req.range_width_pct / 100.0, series,
                             costs, 0.0, haircut, model=model, model_params=model_params)
    carry_w = run_carry(req.capital_usd, series, costs)

    return {
        "disclaimer": DISCLAIMER,
        "inputs": req.model_dump(),
        "market": {
            "pair": req.pair, "pool": req.pool,
            "pool_label": PAIRS[req.pair]["pools"][req.pool]["label"],
            "model": model, "chain": market.get("chain", ""),
            "window": win_meta,
            "window_fallback": window_fallback,
            "data_notes": market.get("data_notes", []),
            "data_fetched_at": market.get("fetched_at_iso"),
            "sources": market.get("sources"),
        },
        "result": {
            **main.to_dict(include_curve=False),
            "equity_curve": _downsample(main.equity_curve),
        },
        "scenarios": scenarios,
        "windows": windows_out,
        "breakeven": breakeven,
        "comparison": {
            "lp_only": lp_only_w.to_dict(include_curve=False),
            "lp_hedge": main.to_dict(include_curve=False),
            "carry": carry_w.to_dict(include_curve=False),
        },
    }
