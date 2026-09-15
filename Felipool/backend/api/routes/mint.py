"""Montar posição — plano de transação NÃO-CUSTODIAL.

GET  /api/mint/pools  → pools que o fluxo sabe montar
POST /api/mint/plan   → plano verificado on-chain + calls para a carteira assinar

O que este router NUNCA faz: assinar, enviar, ou guardar chave. Ele devolve
o que precisa ser assinado; a carteira do usuário faz o resto.
Ver `docs/ARQUITETURA_FEE_INTEGRADOR.md`.
"""
from __future__ import annotations

import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from core.mint.config import (
    CHAINS, INTEGRATOR_FEE_BPS, MAX_FEE_BPS, MIN_FEE_USD, MINTABLE_POOLS,
    fee_recipient,
)
from core.mint.plan import build_mint_plan, verify_pool
from core.mint.config import get_pool

logger = logging.getLogger(__name__)
router = APIRouter()

ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")


@router.get("/pools")
async def list_pools() -> dict:
    """Pools montáveis + parâmetros do fee (para a UI ser explícita)."""
    return {
        "pools": [
            {"key": p.key, "label": p.label, "chain_id": p.chain_id,
             "chain": CHAINS[p.chain_id].name,
             "is_testnet": CHAINS[p.chain_id].is_testnet,
             "token_a": p.token_a, "token_b": p.token_b,
             "fee_tier": p.fee_tier,
             "pair_key": p.pair_key, "pool_key": p.pool_key}
            for p in MINTABLE_POOLS.values()
        ],
        "fee": {
            "bps": INTEGRATOR_FEE_BPS,
            "max_bps": MAX_FEE_BPS,
            "min_usd": MIN_FEE_USD,
            "configured_chains": [cid for cid in CHAINS if fee_recipient(cid)],
            "model": ("fee de integrador embutido na transação que VOCÊ assina; "
                      "o principal nunca passa pelo Felipool"),
        },
    }


@router.get("/verify/{pool_key}")
async def verify(pool_key: str) -> dict:
    """Roda só a verificação on-chain — útil para diagnóstico da config."""
    try:
        pool = get_pool(pool_key)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return (await verify_pool(pool)).to_dict()


class MintPlanRequest(BaseModel):
    pool_key: str
    capital_usd: float = Field(..., ge=10, le=10_000_000)
    range_down_pct: float = Field(10.0, gt=0, lt=95)
    range_up_pct: float = Field(10.0, gt=0, le=500)
    recipient: str
    usd_price_hint: Optional[float] = Field(None, gt=0)
    slippage_bps: int = Field(50, ge=1, le=1000)
    fee_bps: int = Field(INTEGRATOR_FEE_BPS, ge=0, le=MAX_FEE_BPS)

    @field_validator("recipient")
    @classmethod
    def _check_address(cls, v: str) -> str:
        if not ADDRESS_RE.match(v):
            raise ValueError("recipient precisa ser um endereço 0x + 40 hex")
        if int(v, 16) == 0:
            raise ValueError("recipient não pode ser o endereço zero")
        return v


@router.post("/plan")
async def plan(req: MintPlanRequest) -> dict:
    """Plano de mint verificado. NÃO envia nada — devolve o que assinar."""
    try:
        p = await build_mint_plan(
            pool_key=req.pool_key,
            capital_usd=req.capital_usd,
            down=req.range_down_pct / 100.0,
            up=req.range_up_pct / 100.0,
            recipient=req.recipient,
            usd_price_hint=req.usd_price_hint,
            slippage_bps=req.slippage_bps,
            fee_bps=req.fee_bps,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:  # noqa: BLE001
        logger.exception("build_mint_plan falhou")
        raise HTTPException(status_code=502, detail=f"falha ao montar plano: {e}")
    return p.to_dict()
