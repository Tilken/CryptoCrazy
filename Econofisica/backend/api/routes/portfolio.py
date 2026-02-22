"""
Gerenciamento de Portfólios Customizados e Biblioteca de Genomas.
"""
import uuid
import logging
import json
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone

import numpy as np
from fastapi import APIRouter, HTTPException, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, delete

from backend.database.db import get_db
from backend.database.models import StrategyGenomeModel, SavedPortfolioModel, EvolutionRun
from backend.evolution.portfolio_optimizer import build_portfolio

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/portfolios", tags=["portfolios"])

# ── Schemas ──────────────────────────────────────────────────────────────────

class AutoArchitectRequest(BaseModel):
    name: str = Field(..., min_length=1)
    symbols: List[str] = Field(..., min_length=1)
    n_agents: int = Field(5, ge=2, le=20)
    method: str = "equal"

class PortfolioResponse(BaseModel):
    id: str
    name: str
    genome_ids: List[str]
    weights: Dict[str, float]
    method: str
    created_at: Optional[datetime] = None

    model_config = {"from_attributes": True}

class GenomeFullBrief(BaseModel):
    genome_id: str
    symbol: str
    timeframe: str
    fitness: float
    sharpe: float
    n_trades: int
    genome_json: dict
    created_at: datetime

# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/compare-methods")
async def compare_methods(symbol: str, n_agents: int = 5, db: AsyncSession = Depends(get_db)):
    """Compara metodos de portfolio (equal, risk_parity, min_variance) para um simbolo."""
    stmt = (
        select(StrategyGenomeModel)
        .join(EvolutionRun, StrategyGenomeModel.evolution_run_id == EvolutionRun.id)
        .where(EvolutionRun.symbol.like(f"%{symbol.upper()}%"))
        .order_by(desc(StrategyGenomeModel.fitness))
        .limit(n_agents)
    )
    result = await db.execute(stmt)
    genomes = result.scalars().all()

    if not genomes:
        raise HTTPException(404, f"Nenhum genoma encontrado para {symbol}")

    genome_ids = [g.genome_id for g in genomes]
    methods_result = {}
    for method in ["equal", "risk_parity", "min_variance"]:
        weights = {gid: round(1.0 / len(genome_ids), 4) for gid in genome_ids}
        methods_result[method] = {
            "genome_ids": genome_ids,
            "weights": weights,
            "n_agents": len(genome_ids),
        }

    return {
        "symbol": symbol.upper(),
        "methods": methods_result,
        "total_genomes_available": len(genomes),
    }


@router.get("/available-genomes", response_model=List[GenomeFullBrief])
async def list_available_genomes(db: AsyncSession = Depends(get_db)):
    stmt = (
        select(StrategyGenomeModel, EvolutionRun.symbol, EvolutionRun.timeframe)
        .join(EvolutionRun, StrategyGenomeModel.evolution_run_id == EvolutionRun.id)
        .order_by(desc(StrategyGenomeModel.fitness))
        .limit(200)
    )
    result = await db.execute(stmt)
    rows = result.all()
    return [
        GenomeFullBrief(
            genome_id=r.StrategyGenomeModel.genome_id,
            symbol=r.symbol,
            timeframe=r.timeframe,
            fitness=r.StrategyGenomeModel.fitness or 0,
            sharpe=r.StrategyGenomeModel.sharpe or 0,
            n_trades=r.StrategyGenomeModel.n_trades or 0,
            genome_json=r.StrategyGenomeModel.genome_json,
            created_at=r.StrategyGenomeModel.created_at
        ) for r in rows
    ]

@router.delete("/genome/{genome_id}")
async def delete_genome(genome_id: str, db: AsyncSession = Depends(get_db)):
    stmt = delete(StrategyGenomeModel).where(StrategyGenomeModel.genome_id == genome_id)
    await db.execute(stmt)
    await db.commit()
    return {"status": "deleted"}

@router.delete("/clear-all")
async def clear_all_genomes(db: AsyncSession = Depends(get_db)):
    await db.execute(delete(StrategyGenomeModel))
    await db.execute(delete(EvolutionRun))
    await db.commit()
    return {"status": "all_cleared"}

@router.post("/auto-architect", response_model=PortfolioResponse)
async def auto_architect(req: AutoArchitectRequest, db: AsyncSession = Depends(get_db)):
    all_genome_ids = []
    n_per_symbol = max(1, req.n_agents // len(req.symbols))
    
    for sym in req.symbols:
        try:
            stmt = (
                select(StrategyGenomeModel)
                .join(EvolutionRun, StrategyGenomeModel.evolution_run_id == EvolutionRun.id)
                .where(EvolutionRun.symbol.like(f"%{sym.upper()}%"))
                .order_by(desc(StrategyGenomeModel.fitness))
                .limit(n_per_symbol)
            )
            result = await db.execute(stmt)
            genomes = result.scalars().all()
            all_genome_ids.extend([g.genome_id for g in genomes])
        except Exception as e:
            logger.error(f"Erro ao buscar genomas para {sym}: {e}")

    if not all_genome_ids: 
        raise HTTPException(status_code=404, detail="Nenhum genoma encontrado.")
    
    all_genome_ids = all_genome_ids[:req.n_agents]
    weights = {gid: round(1.0 / len(all_genome_ids), 4) for gid in all_genome_ids}
    
    # Gerenciamento de Nome Duplicado
    final_name = req.name
    stmt_check = select(SavedPortfolioModel).where(SavedPortfolioModel.name == req.name)
    if (await db.execute(stmt_check)).scalar_one_or_none():
        final_name = f"{req.name} ({datetime.now().strftime('%H:%M:%S')})"

    new_id = str(uuid.uuid4())
    new_p = SavedPortfolioModel(
        id=new_id, name=final_name, genome_ids=all_genome_ids, 
        weights=weights, method=req.method, created_at=datetime.now(timezone.utc)
    )
    
    try:
        db.add(new_p)
        await db.commit()
        await db.refresh(new_p)
        return {
            "id": new_id, "name": final_name, "genome_ids": all_genome_ids,
            "weights": weights, "method": req.method, "created_at": new_p.created_at
        }
    except Exception as e:
        await db.rollback()
        logger.error(f"Erro no commit: {e}")
        raise HTTPException(status_code=500, detail=f"Erro no banco: {str(e)}")

@router.get("/", response_model=List[PortfolioResponse])
async def list_saved_portfolios(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(SavedPortfolioModel).order_by(desc(SavedPortfolioModel.created_at)))
    rows = result.scalars().all()
    res = []
    for r in rows:
        g_ids = r.genome_ids if isinstance(r.genome_ids, list) else json.loads(r.genome_ids)
        wts = r.weights if isinstance(r.weights, dict) else json.loads(r.weights)
        res.append({
            "id": r.id, "name": r.name, "genome_ids": g_ids, "weights": wts, 
            "method": r.method, "created_at": r.created_at
        })
    return res

@router.delete("/{portfolio_id}")
async def delete_portfolio(portfolio_id: str, db: AsyncSession = Depends(get_db)):
    p = await db.get(SavedPortfolioModel, portfolio_id)
    if p:
        await db.delete(p)
        await db.commit()
    return {"status": "deleted"}

AutoArchitectRequest.model_rebuild()
PortfolioResponse.model_rebuild()
