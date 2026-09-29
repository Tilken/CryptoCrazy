"""
Gerenciamento de Portfólios Customizados e Biblioteca de Genomas.
"""
import uuid
import logging
import json
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone

import numpy as np
from fastapi import APIRouter, HTTPException, Depends, status, BackgroundTasks
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, delete

from backend.database.db import get_db
from backend.database.models import StrategyGenomeModel, SavedPortfolioModel, EvolutionRun
from backend.evolution.portfolio.optimizer import build_portfolio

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
        .where(EvolutionRun.symbol == symbol.upper())
        .order_by(desc(StrategyGenomeModel.fitness))
        .limit(n_agents)
    )
    result = await db.execute(stmt)
    genomes = result.scalars().all()

    if not genomes:
        raise HTTPException(404, f"Nenhum genoma encontrado para {symbol}")

    genome_ids = [g.genome_id for g in genomes]

    # P1 fix: use real optimization instead of dummy equal weights
    # Try to get returns data for each genome
    from backend.core.data.central import get_klines_central
    from backend.evolution.core.genome import StrategyGenome
    from backend.evolution.fitness import _evaluate_single_window
    returns_dict = {}
    try:
        df = await get_klines_central(symbol.upper(), "1h", 90, ensure_download=False)
        if df is not None and len(df) > 50:
            test_start = int(len(df) * 0.7)
            test_end = len(df)
            for g in genomes:
                genome = StrategyGenome.from_dict(g.genome_json)
                result = _evaluate_single_window(genome, df, test_start, test_end, 1000, 100)
                if result.n_trades > 0:
                    n_bars = max(test_end - test_start, 1)
                    daily_ret = (1 + result.total_return_pct / 100.0) ** (1.0 / n_bars) - 1
                    returns_dict[g.genome_id] = np.full(n_bars, daily_ret)
    except Exception as e:
        logger.warning(f"compare_methods: could not compute returns, using fitness proxy: {e}")

    methods_result = {}
    for method in ["equal", "risk_parity", "min_variance"]:
        if len(returns_dict) >= 2 and method != "equal":
            p = build_portfolio(returns_dict, method=method)
            weights = p.weights
        else:
            weights = {gid: round(1.0 / len(genome_ids), 4) for gid in genome_ids}

        # P5 fix: ensure weights sum to 1.0
        total_w = sum(weights.values())
        if abs(total_w - 1.0) > 0.01:
            logger.warning(f"compare_methods: {method} weights sum={total_w:.4f}, normalizing")
            weights = {k: v / total_w for k, v in weights.items()}

        methods_result[method] = {
            "genome_ids": genome_ids,
            "weights": {k: round(v, 4) for k, v in weights.items()},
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

@router.post("/auto-architect-compare")
async def auto_architect_compare(req: AutoArchitectRequest, db: AsyncSession = Depends(get_db)):
    """Compara 4 metodos de alocacao para os simbolos selecionados (preview, nao salva)."""
    import asyncio as _aio
    from backend.core.data.central import get_klines_central

    # 1. Buscar log-returns de preco por simbolo (1h, 90 dias)
    returns_dict = {}
    async def _fetch_returns(sym):
        try:
            df = await get_klines_central(sym.upper(), "1h", 90, ensure_download=False)
            if df is not None and len(df) > 50:
                closes = df["close"].values.astype(float)
                return sym.upper(), np.diff(np.log(closes + 1e-10))
        except Exception:
            pass
        return sym.upper(), None

    results = await _aio.gather(*[_fetch_returns(s) for s in req.symbols], return_exceptions=True)
    for r in results:
        if isinstance(r, tuple) and r[1] is not None:
            returns_dict[r[0]] = r[1]

    if len(returns_dict) < 2:
        raise HTTPException(400, f"Dados insuficientes: apenas {len(returns_dict)} simbolos com dados")

    # 2. Comparar 4 metodos
    methods = ["equal", "inverse_variance", "risk_parity", "min_variance"]
    comparison = {}
    best_method = "equal"
    best_sharpe = -999.0

    for method in methods:
        try:
            p = build_portfolio(returns_dict, method=method)
            res = {
                "weights": {k: float(v) for k, v in p.weights.items()},
                "portfolio_sharpe": float(p.portfolio_sharpe),
                "portfolio_return": float(p.portfolio_return),
                "portfolio_volatility": float(p.portfolio_volatility),
                "max_drawdown": float(p.max_drawdown),
                "diversification_ratio": float(p.diversification_ratio),
                "method_label": method.replace("_", " ").title(),
                "method": method,
            }
            comparison[method] = res
            if p.portfolio_sharpe > best_sharpe:
                best_sharpe = p.portfolio_sharpe
                best_method = method
        except Exception as e:
            logger.warning(f"Metodo {method} falhou: {e}")
            comparison[method] = {
                "weights": {s: round(1.0/len(returns_dict), 4) for s in returns_dict},
                "portfolio_sharpe": 0.0, "portfolio_return": 0.0,
                "portfolio_volatility": 0.0, "max_drawdown": 0.0,
                "diversification_ratio": 0.0,
                "method_label": method.replace("_", " ").title(),
                "method": method,
            }

    # 3. Buscar genomas selecionados por simbolo (os que seriam usados no auto-architect)
    n_per_symbol = max(1, req.n_agents // len(req.symbols))
    selected_genomes = []
    for sym in req.symbols:
        try:
            stmt = (
                select(StrategyGenomeModel, EvolutionRun.symbol, EvolutionRun.timeframe)
                .join(EvolutionRun, StrategyGenomeModel.evolution_run_id == EvolutionRun.id)
                .where(EvolutionRun.symbol == sym.upper())
                .order_by(desc(StrategyGenomeModel.fitness))
                .limit(n_per_symbol)
            )
            res_g = await db.execute(stmt)
            for row in res_g.all():
                g = row.StrategyGenomeModel
                selected_genomes.append({
                    "genome_id": g.genome_id,
                    "symbol": row.symbol,
                    "timeframe": row.timeframe,
                    "fitness": round(g.fitness or 0, 4),
                    "sharpe": round(g.sharpe or 0, 2),
                    "n_trades": g.n_trades or 0,
                    "max_drawdown": round(g.max_drawdown or 0, 2),
                    "profit_factor": round(g.profit_factor or 0, 2),
                    "created_at": g.created_at.isoformat() if g.created_at else None,
                })
        except Exception as e:
            logger.warning(f"auto-architect-compare: erro buscando genomas para {sym}: {e}")

    return {
        "comparison": comparison,
        "best_method": best_method,
        "symbols": list(returns_dict.keys()),
        "selected_genomes": selected_genomes,
    }

@router.post("/auto-architect", response_model=PortfolioResponse)
async def auto_architect(req: AutoArchitectRequest, db: AsyncSession = Depends(get_db)):
    all_genome_ids = []
    symbol_for_genome = {}  # genome_id -> symbol
    n_per_symbol = max(1, req.n_agents // len(req.symbols))

    for sym in req.symbols:
        try:
            stmt = (
                select(StrategyGenomeModel)
                .join(EvolutionRun, StrategyGenomeModel.evolution_run_id == EvolutionRun.id)
                .where(EvolutionRun.symbol == sym.upper())
                .order_by(desc(StrategyGenomeModel.fitness))
                .limit(n_per_symbol)
            )
            result = await db.execute(stmt)
            genomes = result.scalars().all()
            for g in genomes:
                all_genome_ids.append(g.genome_id)
                symbol_for_genome[g.genome_id] = sym.upper()
        except Exception as e:
            logger.error(f"Erro ao buscar genomas para {sym}: {e}")

    if not all_genome_ids:
        raise HTTPException(status_code=404, detail="Nenhum genoma encontrado.")

    all_genome_ids = all_genome_ids[:req.n_agents]

    # Compute weights based on method
    if req.method in ("risk_parity", "min_variance", "inverse_variance", "te_weighted") and len(req.symbols) >= 2:
        # Fetch returns per symbol for optimization
        import asyncio as _aio
        from backend.core.data.central import get_klines_central
        returns_dict = {}
        # Parallel download for all symbols
        async def _fetch_returns(sym):
            try:
                df = await get_klines_central(sym.upper(), "1h", 90, ensure_download=False)
                if df is not None and len(df) > 50:
                    closes = df["close"].values.astype(float)
                    return sym.upper(), np.diff(np.log(closes + 1e-10))
            except Exception:
                pass
            return sym.upper(), None
        results = await _aio.gather(*[_fetch_returns(s) for s in req.symbols], return_exceptions=True)
        for r in results:
            if isinstance(r, tuple) and r[1] is not None:
                returns_dict[r[0]] = r[1]

        if len(returns_dict) >= 2:
            # Compute TE matrix if te_weighted
            te_matrix = None
            if req.method == "te_weighted":
                try:
                    from backend.core.physics.transfer_entropy import compute_te_matrix
                    te_result = compute_te_matrix(returns_dict, lag=1)
                    te_matrix = te_result.matrix
                except Exception as e:
                    logger.warning(f"TE computation failed, falling back to risk_parity: {e}")

            symbol_weights = build_portfolio(
                returns_dict, method=req.method, te_matrix=te_matrix,
            ).weights
            # Map symbol weights to genome weights
            weights = {}
            for gid in all_genome_ids:
                sym = symbol_for_genome.get(gid, req.symbols[0].upper())
                n_genomes_for_sym = sum(1 for g in all_genome_ids if symbol_for_genome.get(g) == sym)
                weights[gid] = round(symbol_weights.get(sym, 1.0 / len(req.symbols)) / max(n_genomes_for_sym, 1), 4)
        else:
            weights = {gid: round(1.0 / len(all_genome_ids), 4) for gid in all_genome_ids}
    else:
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

@router.get("/list-detailed")
async def list_portfolios_detailed(db: AsyncSession = Depends(get_db)):
    """Lista portfolios salvos com detalhes dos genomas resolvidos.

    MED-15: antes era 1 + N queries (1 para portfolios + 1 por portfolio para
    resolver seus genomas). Agora 2 queries no total: 1 para portfolios +
    1 bulk IN para todos os genome_ids de uma vez.
    """
    result = await db.execute(select(SavedPortfolioModel).order_by(desc(SavedPortfolioModel.created_at)))
    rows = result.scalars().all()

    # MED-15: coleta TODOS os genome_ids de TODOS os portfolios em um set unificado
    # para fazer uma unica query bulk em vez de 1 query por portfolio.
    all_genome_ids: set = set()
    portfolio_g_ids: list = []  # aligned com rows: [(g_ids, wts), ...]
    for r in rows:
        g_ids = r.genome_ids if isinstance(r.genome_ids, list) else json.loads(r.genome_ids)
        wts = r.weights if isinstance(r.weights, dict) else json.loads(r.weights)
        portfolio_g_ids.append((g_ids, wts))
        if g_ids:
            all_genome_ids.update(g_ids)

    # Uma unica query bulk para TODOS os genomas de TODOS os portfolios
    global_genome_map: dict = {}
    if all_genome_ids:
        stmt = (
            select(StrategyGenomeModel, EvolutionRun.symbol, EvolutionRun.timeframe)
            .join(EvolutionRun, StrategyGenomeModel.evolution_run_id == EvolutionRun.id)
            .where(StrategyGenomeModel.genome_id.in_(list(all_genome_ids)))
        )
        res_g = await db.execute(stmt)
        for row_g in res_g.all():
            g = row_g.StrategyGenomeModel
            raw_sym = row_g.symbol or ""
            resolved_sym = g.genome_json.get("_evolved_symbol") if g.genome_json else None
            legacy_all_symbols = []
            if not resolved_sym:
                if "," in raw_sym:
                    legacy_all_symbols = [s.strip() for s in raw_sym.split(",") if s.strip()]
                    resolved_sym = legacy_all_symbols[0] if legacy_all_symbols else raw_sym
                else:
                    resolved_sym = raw_sym
            global_genome_map[g.genome_id] = {
                "genome_id": g.genome_id,
                "symbol": resolved_sym,
                "_legacy_all_symbols": legacy_all_symbols,
                "timeframe": row_g.timeframe,
                "fitness": round(g.fitness or 0, 4),
                "sharpe": round(g.sharpe or 0, 2),
                "n_trades": g.n_trades or 0,
                "max_drawdown": round(g.max_drawdown or 0, 2),
                "profit_factor": round(g.profit_factor or 0, 2),
            }

    portfolios = []
    for r, (g_ids, wts) in zip(rows, portfolio_g_ids):
        # Build per-portfolio genome list (shallow-copy so weight differs per portfolio)
        genomes_detail = []
        for gid in g_ids:
            g_base = global_genome_map.get(gid)
            if g_base is None:
                continue
            g_entry = dict(g_base)  # copia, mantendo _legacy_all_symbols
            g_entry["weight"] = round(wts.get(gid, 0), 4)
            genomes_detail.append(g_entry)

        # Deduce unique symbols (expand comma-separated legacy symbols)
        symbols_set = dict()
        has_legacy = False
        legacy_symbols = []
        for g in genomes_detail:
            legacy = g.pop("_legacy_all_symbols", [])
            if legacy:
                has_legacy = True
                legacy_symbols = legacy
                for s in legacy:
                    symbols_set[s] = True
            else:
                symbols_set[g["symbol"]] = True
        symbols = list(symbols_set.keys())

        # Legacy fix: distribute genome symbols round-robin across all symbols
        if has_legacy and len(legacy_symbols) > 1:
            all_syms_unique = list(dict.fromkeys(s for s in symbols if s))
            if len(all_syms_unique) > 1:
                for i, g in enumerate(genomes_detail):
                    g["symbol"] = all_syms_unique[i % len(all_syms_unique)]

        portfolios.append({
            "id": r.id,
            "name": r.name,
            "method": r.method,
            "symbols": symbols,
            "n_genomes": len(g_ids),
            "genomes": genomes_detail,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        })

    return portfolios


@router.patch("/{portfolio_id}/rename")
async def rename_portfolio(portfolio_id: str, body: dict, db: AsyncSession = Depends(get_db)):
    """Renomeia um portfolio salvo."""
    new_name = body.get("name", "").strip()
    if not new_name:
        raise HTTPException(400, "Nome nao pode ser vazio")
    p = await db.get(SavedPortfolioModel, portfolio_id)
    if not p:
        raise HTTPException(404, "Portfolio nao encontrado")
    p.name = new_name
    await db.commit()
    return {"status": "renamed", "name": new_name}


@router.delete("/{portfolio_id}")
async def delete_portfolio(portfolio_id: str, db: AsyncSession = Depends(get_db)):
    p = await db.get(SavedPortfolioModel, portfolio_id)
    if p:
        await db.delete(p)
        await db.commit()
    return {"status": "deleted"}

# ── Portfolio Validation (WFM + MC + SPP) ────────────────────────────────────

_portfolio_validations: Dict[str, dict] = {}


class PortfolioValidateRequest(BaseModel):
    days: int = Field(default=90, ge=30, le=730)
    capital: float = Field(default=1000.0, gt=0)
    position_size: float = Field(default=100.0, gt=0)


@router.post("/{portfolio_id}/validate")
async def validate_portfolio(
    portfolio_id: str,
    req: PortfolioValidateRequest,
    bg: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Lanca pipeline de validacao (WFM -> MC -> SPP) para todos os genomas
    de um portfolio, agrupados por simbolo.
    """
    p = await db.get(SavedPortfolioModel, portfolio_id)
    if not p:
        raise HTTPException(404, "Portfolio nao encontrado")

    g_ids = p.genome_ids if isinstance(p.genome_ids, list) else json.loads(p.genome_ids)
    if not g_ids:
        raise HTTPException(400, "Portfolio sem genomas")

    # Load genomes with symbol info
    stmt = (
        select(StrategyGenomeModel, EvolutionRun.symbol)
        .join(EvolutionRun, StrategyGenomeModel.evolution_run_id == EvolutionRun.id)
        .where(StrategyGenomeModel.genome_id.in_(g_ids))
    )
    res = await db.execute(stmt)
    rows = res.all()

    # Group by symbol (handle comma-separated legacy format + _evolved_symbol)
    by_symbol: Dict[str, list] = {}
    all_individual_symbols: list = []  # Track all symbols from comma-separated values

    for row in rows:
        g = row.StrategyGenomeModel
        raw_sym = row.symbol or ""
        # Prefer _evolved_symbol from genome_json
        resolved_sym = g.genome_json.get("_evolved_symbol") if g.genome_json else None
        if not resolved_sym:
            if "," in raw_sym:
                # Legacy combined symbol — collect all individual symbols
                individual = [s.strip() for s in raw_sym.split(",") if s.strip()]
                if individual and not all_individual_symbols:
                    all_individual_symbols = individual
                resolved_sym = individual[0] if individual else raw_sym
            else:
                resolved_sym = raw_sym
        by_symbol.setdefault(resolved_sym, []).append({
            "genome_id": g.genome_id,
            "genome": g.genome_json,
        })

    # Legacy fix: if all genomes ended up under one symbol but we have multiple
    # individual symbols from comma-separated EvolutionRun, distribute genomes
    # across all symbols (round-robin) so validation covers all coins
    if len(by_symbol) == 1 and len(all_individual_symbols) > 1:
        only_key = list(by_symbol.keys())[0]
        all_genomes = by_symbol[only_key]
        by_symbol = {}
        for i, genome_entry in enumerate(all_genomes):
            sym = all_individual_symbols[i % len(all_individual_symbols)]
            by_symbol.setdefault(sym, []).append(genome_entry)
        logger.info(f"validate_portfolio: distributed {len(all_genomes)} genomes across {len(by_symbol)} symbols (legacy fix)")

    if not by_symbol:
        raise HTTPException(400, "Nenhum genoma encontrado no banco")

    # Launch one validation pipeline per symbol
    master_task_id = str(uuid.uuid4())
    sub_tasks = {}

    from backend.evolution.validation.robustness import run_validation_pipeline

    for sym, genomes_list in by_symbol.items():
        sub_id = str(uuid.uuid4())
        sub_tasks[sym] = sub_id
        bg.add_task(
            run_validation_pipeline,
            sub_id,
            genomes_list,
            sym,
            req.days,
            req.capital,
            req.position_size,
        )

    if len(_portfolio_validations) > 100:
        keys = list(_portfolio_validations.keys())[:50]
        for k in keys:
            del _portfolio_validations[k]

    _portfolio_validations[master_task_id] = {
        "portfolio_id": portfolio_id,
        "portfolio_name": p.name,
        "sub_tasks": sub_tasks,  # {symbol: task_id}
        "days": req.days,
        "n_genomes": len(g_ids),
        "symbols": list(by_symbol.keys()),
    }

    return {
        "task_id": master_task_id,
        "status": "started",
        "symbols": list(by_symbol.keys()),
        "n_genomes": len(g_ids),
    }


@router.get("/validate/{task_id}")
async def get_portfolio_validation(task_id: str):
    """Retorna status agregado da validacao de portfolio."""
    from backend.evolution.validation.robustness import get_validation_status, _serialize_pipeline

    meta = _portfolio_validations.get(task_id)
    if not meta:
        raise HTTPException(404, "Validacao nao encontrada")

    sub_tasks = meta["sub_tasks"]
    all_results = []
    overall_status = "done"
    current_phase = "done"
    total_initial = 0
    total_remaining = 0

    for sym, sub_id in sub_tasks.items():
        pipeline = get_validation_status(sub_id)
        if pipeline is None:
            overall_status = "pending"
            current_phase = "waiting"
            continue

        serialized = _serialize_pipeline(pipeline)

        if serialized["status"] == "running":
            overall_status = "running"
            current_phase = serialized["phase"]
        elif serialized["status"] == "error":
            if overall_status != "running":
                overall_status = "error"

        total_initial += serialized["candidates_initial"]
        total_remaining += serialized["candidates_remaining"]

        # Tag results with symbol
        for r in serialized.get("results", []):
            r["symbol"] = sym
            all_results.append(r)

    return {
        "task_id": task_id,
        "portfolio_id": meta["portfolio_id"],
        "portfolio_name": meta["portfolio_name"],
        "status": overall_status,
        "phase": current_phase,
        "candidates_initial": total_initial,
        "candidates_remaining": total_remaining,
        "symbols": meta["symbols"],
        "results": all_results,
    }


@router.get("/{portfolio_id}/correlation-matrix")
async def get_correlation_matrix(portfolio_id: str, days: int = 90, db: AsyncSession = Depends(get_db)):
    """Compute Pearson correlation matrix between genome equity curves."""
    from backend.core.data.central import get_klines_central

    result = await db.execute(
        select(SavedPortfolioModel).where(SavedPortfolioModel.id == portfolio_id)
    )
    portfolio = result.scalar_one_or_none()
    if not portfolio:
        raise HTTPException(404, "Portfolio not found")

    genome_ids = portfolio.genome_ids if isinstance(portfolio.genome_ids, list) else json.loads(portfolio.genome_ids)
    if len(genome_ids) < 2:
        raise HTTPException(400, "Need at least 2 genomes for correlation")

    # Fetch genomes from DB
    genomes_result = await db.execute(
        select(StrategyGenomeModel).where(
            StrategyGenomeModel.genome_id.in_(genome_ids)
        )
    )
    genomes = genomes_result.scalars().all()

    if len(genomes) < 2:
        raise HTTPException(400, "Could not find enough genomes")

    # For each genome, get its symbol and compute simple returns
    returns_dict = {}
    for g in genomes:
        genome_json = g.genome_json or {}
        symbol = genome_json.get("_evolved_symbol", "BTCUSDT")

        try:
            df = await get_klines_central(symbol, "1h", days=days, ensure_download=True)
            if df is None or df.empty or len(df) < 50:
                continue

            close = df["close"].values.astype(float)
            daily_returns = np.diff(close) / close[:-1]

            # Store with genome_id as key
            returns_dict[g.genome_id] = daily_returns[-min(len(daily_returns), days * 24):]
        except Exception as e:
            logger.warning(f"Failed to get data for genome {g.genome_id}: {e}")
            continue

    if len(returns_dict) < 2:
        raise HTTPException(400, "Could not compute returns for enough genomes")

    # Align lengths
    min_len = min(len(r) for r in returns_dict.values())
    aligned = {gid: r[-min_len:] for gid, r in returns_dict.items()}

    # Compute correlation matrix
    gids = list(aligned.keys())
    matrix = np.corrcoef([aligned[gid] for gid in gids])

    # Build response
    corr_matrix = {}
    for i, gi in enumerate(gids):
        corr_matrix[gi] = {}
        for j, gj in enumerate(gids):
            corr_matrix[gi][gj] = round(float(matrix[i][j]), 4)

    # Summary stats
    off_diag = []
    for i in range(len(gids)):
        for j in range(i + 1, len(gids)):
            off_diag.append(float(matrix[i][j]))

    return {
        "portfolio_id": portfolio_id,
        "genome_ids": gids,
        "correlation_matrix": corr_matrix,
        "avg_correlation": round(float(np.mean(off_diag)), 4) if off_diag else 0.0,
        "max_correlation": round(float(max(off_diag)), 4) if off_diag else 0.0,
        "min_correlation": round(float(min(off_diag)), 4) if off_diag else 0.0,
        "diversification_warning": any(c > 0.8 for c in off_diag),
    }


AutoArchitectRequest.model_rebuild()
PortfolioResponse.model_rebuild()
