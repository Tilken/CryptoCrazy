"""REST endpoints — personal portfolio tracker (Felipe pivot 2026-05-25).

GET  /api/portfolio/positions?wallet=0x...
GET  /api/portfolio/summary?wallet=0x...
GET  /api/portfolio/history?wallet=0x...&period=30d
POST /api/portfolio/snapshot?wallet=0x...
GET  /api/portfolio/alerts?wallet=0x...&hours=24
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import json
import logging
import re
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from core.portfolio_tracker.aggregator import scan_all_positions, compute_summary
from core.portfolio_tracker.base import PositionState
from core.portfolio_tracker.scheduler import run_snapshot_cycle
from core.portfolio_tracker.storage import (
    get_equity_history, get_latest_per_position, get_recent_alerts,
)
from core.uniswap_math import hedge_projection

logger = logging.getLogger(__name__)
router = APIRouter()

_WALLET_RE = re.compile(r"^0x[a-fA-F0-9]{40}$")


def _validate_wallet(wallet: str) -> str:
    if not wallet or not _WALLET_RE.match(wallet):
        raise HTTPException(status_code=400, detail="wallet inválido (esperado 0x + 40 hex)")
    return wallet.lower()


_PERIOD_RE = re.compile(r"^(\d+)([dhwm])$")


def _parse_period_to_days(period: str) -> int:
    m = _PERIOD_RE.match(period.strip().lower())
    if not m:
        return 30
    n, unit = int(m.group(1)), m.group(2)
    return {"h": max(1, n // 24), "d": n, "w": n * 7, "m": n * 30}.get(unit, 30)


@router.get("/positions")
async def get_positions(wallet: str = Query(...)) -> dict:
    """Lista posições atuais (snapshot live, não usa cache do DB)."""
    w = _validate_wallet(wallet)
    states = await scan_all_positions(w)
    return {"wallet": w, "positions": [s.to_dict() for s in states]}


@router.get("/summary")
async def get_summary(wallet: str = Query(...)) -> dict:
    """Resumo agregado (live)."""
    w = _validate_wallet(wallet)
    states = await scan_all_positions(w)
    return compute_summary(w, states).to_dict()


@router.get("/history")
async def get_history(
    wallet: str = Query(...),
    period: str = Query("30d"),
) -> dict:
    """Equity curve histórica (do SQLite)."""
    w = _validate_wallet(wallet)
    days = _parse_period_to_days(period)
    return {"wallet": w, "period": period, "points": get_equity_history(w, period_days=days)}


@router.post("/snapshot")
async def force_snapshot(wallet: str = Query(...)) -> dict:
    """Força um snapshot agora + persiste + roda alert diff."""
    w = _validate_wallet(wallet)
    return await run_snapshot_cycle(w)


@router.get("/alerts")
async def get_alerts(
    wallet: str = Query(...),
    hours: int = Query(24, ge=1, le=720),
) -> dict:
    w = _validate_wallet(wallet)
    return {"wallet": w, "hours": hours, "alerts": get_recent_alerts(w, hours=hours)}


def _parse_latest_states(latest_rows: dict[str, dict]) -> tuple[list[PositionState], Optional[str]]:
    """Reconstrói PositionState do raw_json + timestamp do snapshot mais recente."""
    states: list[PositionState] = []
    newest: Optional[str] = None
    for row in latest_rows.values():
        ts = row.get("timestamp")
        if ts and (newest is None or ts > newest):
            newest = ts
        try:
            d = json.loads(row.get("raw_json") or "{}")
            states.append(PositionState(**d))
        except Exception:
            logger.warning(f"latest: raw_json inválido pra {row.get('position_id')}")
    return states, newest


@router.get("/latest")
async def get_latest_snapshot(wallet: str = Query(...)) -> dict:
    """Último snapshot persistido (sem rescan) — carga instantânea da UI.

    Retorna positions completos (parseados do snapshot) + summary computado
    + timestamp do snapshot mais recente (null se nunca houve snapshot).
    """
    w = _validate_wallet(wallet)
    latest = get_latest_per_position(w)
    states, newest = _parse_latest_states(latest)
    summary = compute_summary(w, states).to_dict() if states else None
    return {
        "wallet": w,
        "timestamp": newest,
        "positions": [s.to_dict() for s in states],
        "summary": summary,
    }


@router.get("/hedge")
async def get_hedge(wallet: str = Query(...)) -> dict:
    """Delta + IL projetado + short sugerido pra posição LP concentrada (Gamma).

    Usa o último snapshot persistido (rápido). `available=false` + `note`
    quando não há dados suficientes (sem snapshot, sem range, etc.).
    """
    w = _validate_wallet(wallet)
    latest = get_latest_per_position(w)
    states, _ = _parse_latest_states(latest)

    gamma = next((s for s in states if s.protocol == "gamma_hypervisor"), None)
    base = {"position_id": gamma.position_id if gamma else "gamma_hypervisor",
            "label": gamma.label if gamma else "Gamma LP", "available": False, "note": None}

    if gamma is None:
        base["note"] = "Nenhum snapshot da posição Gamma ainda — rode um snapshot primeiro."
        return base

    rd = gamma.raw_data or {}
    if rd.get("untracked"):
        base["note"] = f"Posição Gamma sem leitura: {rd.get('reason', '?')}"
        return base

    # Lado VOLÁTIL (nunca assumir token0: em pools cbBTC/USDC na Base o
    # USDC é token0 por ordenação de address — shortar "token0" seria
    # shortar USDC). Detector novo grava volatile_*; snapshots antigos
    # caem no fallback token0.
    vol_qty = float(rd.get("volatile_qty") or rd.get("user_amt0") or 0)
    stable_qty = float(rd.get("stable_qty") or rd.get("user_amt1") or 0)
    vol_price = float(rd.get("volatile_price_usd") or rd.get("price0") or 0)
    stable_price = float(rd.get("stable_price_usd") or rd.get("price1") or 1.0)
    lower = rd.get("base_lower_price")
    upper = rd.get("base_upper_price")
    current = rd.get("current_price") or vol_price

    if vol_price <= 0 or (vol_qty <= 0 and stable_qty <= 0):
        base["note"] = "Snapshot Gamma sem composição/preço — refaça o snapshot."
        return base

    lp_val = vol_qty * vol_price + stable_qty * stable_price
    delta_notional = vol_qty * vol_price

    out = {
        **base,
        "available": True,
        "volatile_token": rd.get("volatile_token", "token0"),
        "current_price_usd": round(float(current), 2),
        "in_range": rd.get("in_range"),
        "base_lower_price": round(float(lower), 2) if lower else None,
        "base_upper_price": round(float(upper), 2) if upper else None,
        # token0_qty/token1_qty mantidos por compat de UI: 0 = volátil, 1 = stable
        "token0_qty": vol_qty,
        "token1_qty": stable_qty,
        "lp_value_usd": round(lp_val, 2),
        "hedge": {
            "delta_qty_token0": vol_qty,
            "delta_notional_usd": round(delta_notional, 2),
            "suggested_short_qty": vol_qty,
            "hedge_ratio_pct": round(delta_notional / lp_val * 100, 2) if lp_val > 0 else 0.0,
        },
        "il_projection": [],
    }

    if lower and upper and float(upper) > float(lower) > 0:
        out["il_projection"] = [
            p.to_dict() for p in hedge_projection(vol_qty, stable_qty, float(current), float(lower), float(upper))
        ]
    else:
        out["note"] = "Range do hypervisor indisponível no snapshot — projeção de IL omitida."

    return out
