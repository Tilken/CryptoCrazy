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

import logging
import re
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from core.portfolio_tracker.aggregator import scan_all_positions, compute_summary
from core.portfolio_tracker.scheduler import run_snapshot_cycle
from core.portfolio_tracker.storage import (
    get_equity_history, get_latest_per_position, get_recent_alerts,
)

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


@router.get("/latest")
async def get_latest_snapshot(wallet: str = Query(...)) -> dict:
    """Último snapshot persistido (sem rescan). Útil pra UI rápida."""
    w = _validate_wallet(wallet)
    latest = get_latest_per_position(w)
    return {"wallet": w, "positions": list(latest.values())}
