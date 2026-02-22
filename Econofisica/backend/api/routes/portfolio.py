"""
Gerenciamento de Portfólios Customizados e Biblioteca de Genomas.
"""
import uuid
import logging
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

@router.get("/available-genomes", response_model=List[GenomeFullBrief])
async def list_available_genomes(db: AsyncSession = Depends(get_db)):
    """Lista todos os genomas com DNA completo para a biblioteca."""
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
    """Remove um genoma específico do banco."""
    stmt = delete(StrategyGenomeModel).where(StrategyGenomeModel.genome_id == genome_id)
    await db.execute(stmt)
    await db.commit()
    return {"status": "deleted"}

@router.delete("/clear-all")
async def clear_all_genomes(db: AsyncSession = Depends(get_db)):
    """Remove todos os genomas e execuções de evolução do banco."""
    await db.execute(delete(StrategyGenomeModel))
    await db.execute(delete(EvolutionRun))
    await db.commit()
    return {"status": "all_cleared"}

@router.get("/compare-methods")
async def compare_methods(symbol: str, n_agents: int = 5, db: AsyncSession = Depends(get_db)):
    stmt = (
        select(StrategyGenomeModel)
        .join(EvolutionRun, StrategyGenomeModel.evolution_run_id == EvolutionRun.id)
        .where(EvolutionRun.symbol.like(f"%{symbol.upper()}%"))
        .order_by(desc(StrategyGenomeModel.fitness))
        .limit(n_agents)
    )
    result = await db.execute(stmt)
    genomes = result.scalars().all()
    if len(genomes) < 2: raise HTTPException(404, "Genomas insuficientes.")

    returns_dict = {}
    for g in genomes:
        vol = 0.02
        mean_ret = (g.sharpe * vol * np.sqrt(252)) / 252 if g.sharpe else 0.0001
        returns_dict[g.genome_id] = np.random.normal(mean_ret, vol, 100)

    methods = ["equal", "inverse_variance", "risk_parity", "min_variance"]
    comparison = {}
    for m in methods:
        res = build_portfolio(returns_dict, method=m)
        comparison[m] = {
            "method_label": m.replace("_", " ").title(),
            "sharpe": res.portfolio_sharpe,
            "return": res.portfolio_return,
            "volatility": res.portfolio_volatility,
            "max_drawdown": res.max_drawdown,
            "diversification": res.diversification_ratio,
            "weights": res.weights
        }
    return {"symbol": symbol, "n_agents": len(genomes), "methods": comparison}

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
            logger.info(f"[Auto-Architect] Encontrados {len(genomes)} genomas para {sym}")
            all_genome_ids.extend([g.genome_id for g in genomes])
        except Exception as e:
            logger.error(f"Erro ao buscar genomas para {sym}: {e}")

    if not all_genome_ids: 
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, 
            detail=f"Nenhum genoma encontrado na biblioteca para os ativos: {req.symbols}. Você precisa rodar a Evolução para esses ativos primeiro."
        )
    
    if len(all_genome_ids) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Para formar um portfólio (comitê), são necessários pelo menos 2 genomas na biblioteca."
        )
    
    all_genome_ids = all_genome_ids[:req.n_agents]
    weights = {gid: round(1.0 / len(all_genome_ids), 4) for gid in all_genome_ids}
    
    new_p = SavedPortfolioModel(
        id=str(uuid.uuid4()), 
        name=req.name, 
        genome_ids=all_genome_ids, 
        weights=weights, 
        method=req.method,
        created_at=datetime.now(timezone.utc)
    )
    
    try:
        db.add(new_p)
        await db.commit()
        await db.refresh(new_p)
        logger.info(f"[Auto-Architect] Portfólio '{req.name}' salvo com sucesso. ID: {new_p.id}")
        return new_p
    except Exception as e:
        await db.rollback()
        logger.error(f"Erro fatal ao salvar portfólio: {e}")
        raise HTTPException(status_code=500, detail=f"Erro de persistência no banco: {str(e)}")

AutoArchitectRequest.model_rebuild()

@router.get("/", response_model=List[PortfolioResponse])
async def list_saved_portfolios(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(SavedPortfolioModel).order_by(desc(SavedPortfolioModel.created_at)))
    return result.scalars().all()

@router.delete("/{portfolio_id}")
async def delete_portfolio(portfolio_id: str, db: AsyncSession = Depends(get_db)):
    p = await db.get(SavedPortfolioModel, portfolio_id)
    if p:
        await db.delete(p)
        await db.commit()
    return {"status": "deleted"}
