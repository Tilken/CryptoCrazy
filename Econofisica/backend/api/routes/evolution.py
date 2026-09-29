"""
Endpoints da Evolution Engine.

Permite criar, monitorar, cancelar e deployar genomas de estratégias evoluídas.
"""
import uuid
import logging
from typing import Optional, List, Dict

from fastapi import APIRouter, HTTPException, BackgroundTasks, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc

from backend.database.db import get_db
from backend.database.models import EvolutionRun, StrategyGenomeModel, RobotModel, PortfolioResultModel
from backend.core.data.central import get_klines_central
from backend.evolution.core.engine import (
    run_evolution, get_evolution_status, get_best_genomes,
    cancel_evolution, list_active_evolutions,
)
from backend.evolution.validation.walk_forward import WalkForwardConfig
from backend.evolution.portfolio.engine import (
    run_portfolio_evolution, get_portfolio_status,
    cancel_portfolio_evolution,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/evolution", tags=["evolution"])


# ── Schemas ────────────────────────────────────────────────────────────────────

class EvoStartRequest(BaseModel):
    symbol: str = Field(..., examples=["BTCUSDT"])
    timeframe: str = Field("1h", examples=["15m", "1h", "4h"])
    population_size: int = Field(80, ge=5, le=500)
    generations: int = Field(60, ge=5, le=500)
    capital: float = Field(1000.0, gt=0)
    position_size: float = Field(100.0, gt=0)
    days: int = Field(365, ge=30, le=730, description="Dias de histórico (central 5m; min 30, default 365)")
    max_workers: int = Field(1, ge=1, le=4)
    # Walk-forward
    wf_windows: int = Field(5, ge=1, le=10, description="Janelas walk-forward (1=split único)")
    wf_aggregation: str = Field("min", description="Agregação: mean, min, median (min = conservador)")
    # Sprint B: CPCV durante evolução (anti-overfitting)
    use_cpcv: bool = Field(False, description="Usar CPCV em vez de walk-forward simples")


class DeployRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    mode: str = Field("paper", examples=["paper", "real"])
    capital: float = Field(1000.0, gt=0)


class PortfolioStartRequest(BaseModel):
    symbols: List[str] = Field(..., min_length=2, max_length=20)
    timeframe: str = "15m"
    population_size: int = 80
    generations: int = 60
    capital: float = 1000.0
    position_size: float = 100.0
    days: int = 365
    max_workers: int = 1
    portfolio_method: str = "risk_parity"
    wf_windows: int = 5
    wf_aggregation: str = "min"
    use_cpcv: bool = False

    model_config = {"extra": "ignore"}

# Rebuild models to resolve type annotations in Pydantic v2
PortfolioStartRequest.model_rebuild()
EvoStartRequest.model_rebuild()


# ── Endpoints ──────────────────────────────────────────────────────────────────

@router.post("/start")
async def start_evolution(
    req: EvoStartRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Inicia uma evolução MTF em background usando a base 5m.
    """
    # Carrega base 5m pura para permitir resamples MTF internos
    # Cache-first: usa dados existentes sem forcar re-download
    df_base = await get_klines_central(
        symbol=req.symbol.upper(),
        timeframe="5m",
        days=req.days,
        ensure_download=False,
    )
    if df_base is None or df_base.empty or len(df_base) < 1000:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Dados insuficientes para {req.symbol}. "
                f"Obtidos {len(df_base) if df_base is not None else 0} candles 5m. "
                "Sincronize o ativo na aba Ativos ou rode o Coletor primeiro."
            )
        )

    task_id = str(uuid.uuid4())

    # Cria registro no banco
    evo_run = EvolutionRun(
        task_id=task_id,
        symbol=req.symbol.upper(),
        timeframe=req.timeframe,
        config_json=req.model_dump(),
        status="running",
    )
    db.add(evo_run)
    await db.commit()
    await db.refresh(evo_run)
    evo_run_id = evo_run.id

    # Callback de persistência (usa nova sessão para evitar problemas de concorrência)
    from backend.database.db import AsyncSessionLocal

    async def save_genome_fn(tid: str, genome_dict: dict, result_dict: dict):
        async with AsyncSessionLocal() as session:
            model = StrategyGenomeModel(
                evolution_run_id=evo_run_id,
                genome_id=genome_dict.get("genome_id", str(uuid.uuid4())),
                generation=genome_dict.get("generation", 0),
                parent_id=genome_dict.get("parent_id"),
                genome_json=genome_dict,
                fitness=result_dict.get("fitness"),
                sharpe=result_dict.get("sharpe"),
                brier_score=result_dict.get("brier_score"),
                max_drawdown=result_dict.get("max_drawdown"),
                n_trades=result_dict.get("n_trades"),
                profit_factor=result_dict.get("profit_factor"),
            )
            session.add(model)
            # Atualiza o run também
            result = await session.execute(
                select(EvolutionRun).where(EvolutionRun.task_id == tid)
            )
            run = result.scalar_one_or_none()
            if run:
                run.generations_done = genome_dict.get("generation", 0)
                # MED-17 fix: `or -999` treated 0.0 as falsy, losing valid-but-poor peaks.
                prev = run.best_fitness if run.best_fitness is not None else -999.0
                curr = result_dict.get("fitness")
                curr = curr if curr is not None else -999.0
                run.best_fitness = max(prev, curr)
            await session.commit()

    # Walk-forward config (Sprint B: CPCV + WF always active by default)
    wf_config = None
    if req.use_cpcv or req.wf_windows > 1:
        wf_config = WalkForwardConfig(
            n_windows=req.wf_windows,
            aggregation=req.wf_aggregation,
            use_cpcv=req.use_cpcv,
        )

    # Dispara em background
    background_tasks.add_task(
        run_evolution,
        task_id=task_id,
        df_base_5m=df_base,
        symbol=req.symbol.upper(),
        timeframe=req.timeframe,
        population_size=req.population_size,
        generations=req.generations,
        capital=req.capital,
        position_size=req.position_size,
        max_workers=req.max_workers,
        db_save_fn=save_genome_fn,
        wf_config=wf_config,
    )

    return {
        "task_id": task_id,
        "status": "started",
        "symbol": req.symbol.upper(),
        "timeframe": req.timeframe,
        "days": req.days,
        "candles": len(df_base),
    }


@router.get("/active")
async def get_active():
    """Lista IDs de evoluções ativas em memória."""
    return {"active_task_ids": list_active_evolutions()}


@router.get("/history")
async def get_history(db: AsyncSession = Depends(get_db)):
    """Lista histórico de evoluções persistidas no banco."""
    result = await db.execute(
        select(EvolutionRun).order_by(desc(EvolutionRun.created_at)).limit(20)
    )
    runs = result.scalars().all()

    return [
        {
            "id": r.id,
            "task_id": r.task_id,
            "symbol": r.symbol,
            "timeframe": r.timeframe,
            "status": r.status,
            "best_fitness": r.best_fitness,
            "best_sharpe": r.best_sharpe,
            "generations_done": r.generations_done,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "finished_at": r.finished_at.isoformat() if r.finished_at else None,
        }
        for r in runs
    ]


@router.get("/{task_id}/status")
async def get_status(task_id: str):
    """Status em tempo real de uma evolução em memória."""
    status = get_evolution_status(task_id)
    if not status:
        raise HTTPException(status_code=404, detail="Evolution task não encontrada (pode ter expirado após restart)")

    return {
        "task_id": task_id,
        "status": status.status,
        "generation": status.generation,
        "total_generations": status.total_generations,
        "best_fitness": status.best_fitness,
        "avg_fitness": status.avg_fitness,
        "population": status.population[:10],
        "error": status.error,
        "started_at": status.started_at.isoformat() if status.started_at else None,
        "finished_at": status.finished_at.isoformat() if status.finished_at else None,
    }


@router.get("/{task_id}/results")
async def get_results(task_id: str, top_n: int = 10):
    """Top genomas de uma evolução (em memória ou banco)."""
    # Primeiro tenta em memória
    genomes = get_best_genomes(task_id, top_n)
    if genomes:
        return {"task_id": task_id, "source": "memory", "genomes": genomes}

    # Fallback: banco de dados
    # (implementação simplificada — busca por task_id via join)
    raise HTTPException(
        status_code=404,
        detail="Resultados não encontrados. A evolução pode ter expirado após restart do servidor."
    )


@router.post("/{task_id}/cancel")
async def cancel_evo(task_id: str):
    """Cancela uma evolução em andamento."""
    success = cancel_evolution(task_id)
    if not success:
        raise HTTPException(status_code=404, detail="Task não encontrada ou já finalizada")
    return {"task_id": task_id, "status": "cancelling"}


@router.post("/{task_id}/deploy-ensemble")
async def deploy_ensemble(
    task_id: str,
    req: DeployRequest,
    db: AsyncSession = Depends(get_db),
    top_n: int = 5
):
    """
    Deploya o Top N genomas de uma evolução como um único Robô de Consenso (Ensemble).
    """
    # 1. Busca dados da evolução no banco
    result_evo = await db.execute(select(EvolutionRun).where(EvolutionRun.task_id == task_id))
    evo_run = result_evo.scalar_one_or_none()
    if not evo_run:
        raise HTTPException(status_code=404, detail="Evolução não encontrada no banco.")

    # 2. Busca genomas (Top N)
    # Primeiro tenta em memória para pegar os mais frescos, se não busca no DB
    genomes = get_best_genomes(task_id, top_n=top_n)
    if not genomes:
        # Fallback DB
        res_genomes = await db.execute(
            select(StrategyGenomeModel)
            .where(StrategyGenomeModel.evolution_run_id == evo_run.id)
            .order_by(desc(StrategyGenomeModel.fitness))
            .limit(top_n)
        )
        db_genomes = res_genomes.scalars().all()
        if not db_genomes:
            raise HTTPException(status_code=404, detail="Nenhum genoma encontrado para esta evolução.")
        ensemble_list = [g.genome_json for g in db_genomes]
    else:
        ensemble_list = [g["genome"] for g in genomes]
    
    if not ensemble_list:
        raise HTTPException(status_code=404, detail="Falha ao recuperar genomas.")

    best_genome = ensemble_list[0]
    
    # Criar o robô
    robot = RobotModel(
        name=f"{req.name} (Ensemble {len(ensemble_list)})",
        symbol=evo_run.symbol.split(',')[0], # Pega o primeiro se for portfólio
        timeframe=evo_run.timeframe,
        strategy="combined",
        strategy_params=best_genome,
        ensemble_mode=True,
        ensemble_genomes=ensemble_list,
        stop_loss_pct=best_genome.get("stop_loss_pct", 2.0),
        take_profit_pct=best_genome.get("take_profit_pct", 4.0),
        mode=req.mode,
        capital_initial=req.capital,
        capital_current=req.capital,
        status="stopped"
    )
    db.add(robot)
    await db.commit()
    await db.refresh(robot)

    return {
        "robot_id": robot.id,
        "name": robot.name,
        "ensemble_size": len(ensemble_list),
        "status": "created"
    }


@router.post("/{task_id}/deploy/{genome_id}")
async def deploy_genome(
    task_id: str,
    genome_id: str,
    req: DeployRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Deploya um genoma como robô de trading.

    Cria um novo RobotModel com os parâmetros do genoma vencedor.
    """
    # Busca genoma em memória
    genomes = get_best_genomes(task_id, top_n=100)
    target = next((g for g in genomes if g["genome_id"] == genome_id), None)

    if not target:
        raise HTTPException(status_code=404, detail="Genoma não encontrado. Só é possível deployar durante/após a evolução.")

    genome_data = target.get("genome", {})

    # Determina o símbolo do run a partir do banco
    result_evo = await db.execute(select(EvolutionRun).where(EvolutionRun.task_id == task_id))
    evo_run = result_evo.scalar_one_or_none()
    if not evo_run:
        raise HTTPException(status_code=404, detail="EvolutionRun não encontrado para este task_id. Não é possível determinar symbol/timeframe.")
    symbol = evo_run.symbol
    timeframe = evo_run.timeframe

    robot = RobotModel(
        name=req.name,
        symbol=symbol,
        timeframe=timeframe,
        strategy="combined",
        strategy_params={
            "hurst_window": int(genome_data.get("hurst_window", 100)),
            "hurst_trend_threshold": genome_data.get("hurst_trend_threshold", 0.62),
            "hurst_meanrev_threshold": genome_data.get("hurst_meanrev_threshold", 0.38),
            "entropy_threshold": genome_data.get("entropy_threshold", 0.80),
            "process_noise": genome_data.get("kalman_q", 0.001),
            "measurement_noise": genome_data.get("kalman_r", 0.1),
            "k_threshold": genome_data.get("kalman_k", 1.5),
            "fast_ma": int(genome_data.get("trend_fast_ma", 10)),
            "slow_ma": int(genome_data.get("trend_slow_ma", 50)),
            "z_threshold": genome_data.get("meanrev_z_threshold", 1.5),
        },
        stop_loss_pct=genome_data.get("stop_loss_pct", 2.0),
        take_profit_pct=genome_data.get("take_profit_pct", 4.0),
        mode=req.mode,
        capital_initial=req.capital,
        capital_current=req.capital,
    )
    db.add(robot)
    await db.commit()
    await db.refresh(robot)

    logger.info(f"[Evo {task_id[:8]}] Genoma {genome_id[:8]} deployado como robô {robot.id}")

    return {
        "robot_id": robot.id,
        "name": robot.name,
        "symbol": robot.symbol,
        "strategy": robot.strategy,
        "status": "created",
        "fitness": target.get("fitness"),
        "sharpe": target.get("sharpe"),
    }


# ── Portfolio Endpoints ───────────────────────────────────────────────────────

@router.post("/portfolio/start")
async def start_portfolio_evolution(
    req: PortfolioStartRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Inicia evolução multi-moeda para construção de portfolio.

    Download de dados acontece em background (Stage 0).
    Retorna imediatamente com task_id para polling.
    """
    symbols = [s.upper() for s in req.symbols]
    task_id = str(uuid.uuid4())

    # Cria registro no banco PER SYMBOL (fix: combined symbol caused genome-symbol confusion)
    from backend.database.db import AsyncSessionLocal

    evo_run_ids_by_symbol = {}
    for sym in symbols:
        evo_run = EvolutionRun(
            task_id=f"{task_id}:{sym}",
            symbol=sym,
            timeframe=req.timeframe,
            config_json=req.model_dump(),
            status="running",
        )
        db.add(evo_run)
    await db.commit()

    # Fetch all run IDs
    for sym in symbols:
        result = await db.execute(
            select(EvolutionRun).where(EvolutionRun.task_id == f"{task_id}:{sym}")
        )
        run = result.scalar_one_or_none()
        if run:
            evo_run_ids_by_symbol[sym] = run.id

    # Walk-forward config (Sprint B: CPCV + WF)
    wf_config = None
    if getattr(req, 'use_cpcv', False) or req.wf_windows > 1:
        wf_config = WalkForwardConfig(
            n_windows=req.wf_windows,
            aggregation=req.wf_aggregation,
            use_cpcv=getattr(req, 'use_cpcv', False),
        )

    # Callback para salvar genomas no banco (uses _evolved_symbol from genome_dict)
    async def save_genome_fn(tid: str, genome_dict: dict, result_dict: dict):
        evolved_sym = genome_dict.get("_evolved_symbol", "")
        run_id = evo_run_ids_by_symbol.get(evolved_sym)
        if not run_id:
            # Fallback: use first available run
            run_id = next(iter(evo_run_ids_by_symbol.values()), None)
        if not run_id:
            return
        async with AsyncSessionLocal() as session:
            model = StrategyGenomeModel(
                evolution_run_id=run_id,
                genome_id=genome_dict.get("genome_id", str(uuid.uuid4())),
                generation=genome_dict.get("generation", 0),
                parent_id=genome_dict.get("parent_id"),
                genome_json=genome_dict,
                fitness=result_dict.get("fitness"),
                sharpe=result_dict.get("sharpe"),
                brier_score=result_dict.get("brier_score"),
                max_drawdown=result_dict.get("max_drawdown"),
                n_trades=result_dict.get("n_trades"),
                profit_factor=result_dict.get("profit_factor"),
            )
            session.add(model)
            await session.commit()

    # Callback para salvar resultado do portfolio no banco
    async def save_portfolio_fn(tid: str, portfolio_dict: dict, successful_symbols: list):
        first_run_id = next(iter(evo_run_ids_by_symbol.values()), None)
        async with AsyncSessionLocal() as session:
            model = PortfolioResultModel(
                task_id=tid,
                evolution_run_id=first_run_id,
                symbols=successful_symbols,
                weights=portfolio_dict.get("weights", {}),
                method=portfolio_dict.get("method", ""),
                portfolio_sharpe=portfolio_dict.get("portfolio_sharpe"),
                portfolio_return=portfolio_dict.get("portfolio_return"),
                portfolio_volatility=portfolio_dict.get("portfolio_volatility"),
                max_drawdown=portfolio_dict.get("max_drawdown"),
                diversification_ratio=portfolio_dict.get("diversification_ratio"),
                correlation_matrix=portfolio_dict.get("correlation_matrix"),
            )
            session.add(model)
            # Mark all per-symbol evolution runs as done
            for sym in symbols:
                sym_task_id = f"{tid}:{sym}"
                result = await session.execute(
                    select(EvolutionRun).where(EvolutionRun.task_id == sym_task_id)
                )
                run = result.scalar_one_or_none()
                if run:
                    run.status = "done"
                    run.best_fitness = portfolio_dict.get("portfolio_sharpe")
                    from datetime import datetime, timezone
                    run.finished_at = datetime.now(timezone.utc)
            await session.commit()

    background_tasks.add_task(
        run_portfolio_evolution,
        task_id=task_id,
        symbols=symbols,
        timeframe=req.timeframe,
        days=req.days,
        population_size=req.population_size,
        generations=req.generations,
        capital=req.capital,
        position_size=req.position_size,
        portfolio_method=req.portfolio_method,
        wf_config=wf_config,
        db_save_fn=save_genome_fn,
        db_save_portfolio_fn=save_portfolio_fn,
    )

    return {
        "task_id": task_id,
        "status": "started",
        "symbols": symbols,
    }


@router.get("/portfolio/{task_id}/status")
async def get_portfolio_evo_status(task_id: str):
    """
    Status detalhado de evolução de portfolio.

    Sprint 10: Now includes `symbol_validation` field with per-symbol
    validation results (WFM + MC + SPP) when status is "validating" or "done".
    """
    status = get_portfolio_status(task_id)
    if not status:
        raise HTTPException(status_code=404, detail="Portfolio evolution not found")

    # Atualiza progresso dos simbolos em andamento
    for symbol, evo_tid in status.symbol_task_ids.items():
        if status.symbol_status.get(symbol) == "running":
            evo_status = get_evolution_status(evo_tid)
            if evo_status:
                status.symbol_generation[symbol] = evo_status.generation
                status.symbol_best_fitness[symbol] = evo_status.best_fitness

    result = status.to_dict()

    # Ensure numpy types in symbol_validation are JSON-serializable
    if result.get("symbol_validation"):
        import json

        def _numpy_safe(obj):
            """Convert numpy types to native Python types."""
            if hasattr(obj, "item"):
                return obj.item()
            if hasattr(obj, "tolist"):
                return obj.tolist()
            raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

        try:
            # Round-trip through json to catch and convert numpy types
            result["symbol_validation"] = json.loads(
                json.dumps(result["symbol_validation"], default=_numpy_safe)
            )
        except Exception:
            pass  # Fallback: return as-is, frontend handles gracefully

    return result


@router.get("/portfolio/{task_id}/results")
async def get_portfolio_results(task_id: str):
    """Resultados completos do portfolio: pesos, correlação, genomas por moeda."""
    status = get_portfolio_status(task_id)
    if not status:
        raise HTTPException(status_code=404, detail="Portfolio evolution not found")
    if status.status != "done":
        raise HTTPException(status_code=400, detail=f"Portfolio still {status.status}")

    return {
        "task_id": task_id,
        "portfolio": status.portfolio_result,
        "genomes_per_symbol": {
            s: genomes[:3] for s, genomes in status.best_genomes_per_symbol.items()
        },
    }


@router.post("/portfolio/{task_id}/cancel")
async def cancel_portfolio(task_id: str):
    """Cancela evolução de portfolio."""
    success = cancel_portfolio_evolution(task_id)
    if not success:
        raise HTTPException(status_code=404, detail="Portfolio evolution not found")
    return {"task_id": task_id, "status": "cancelling"}


# ── Reality Check (White's Permutation Test) ─────────────────────────────

class RealityCheckRequest(BaseModel):
    symbol: str
    genome_dict: dict
    n_permutations: int = Field(default=100, ge=10, le=500)
    days: int = Field(default=90, ge=7, le=730)


_reality_check_results: Dict[str, dict] = {}


@router.post("/reality-check/start")
async def start_reality_check(req: RealityCheckRequest, bg: BackgroundTasks):
    """Lança permutation test em background para validar genoma."""
    from backend.evolution.validation.reality_check import permutation_test
    from backend.evolution.core.genome import StrategyGenome

    task_id = str(uuid.uuid4())
    genome = StrategyGenome.from_dict(req.genome_dict)

    async def _run_check():
        import asyncio
        try:
            if len(_reality_check_results) > 100:
                keys = list(_reality_check_results.keys())[:50]
                for k in keys:
                    del _reality_check_results[k]
            _reality_check_results[task_id] = {"status": "running"}
            df = await get_klines_central(
                req.symbol, "15m", days=req.days, ensure_download=True,
            )
            if df is None or len(df) < 500:
                _reality_check_results[task_id] = {
                    "status": "error",
                    "error": f"Dados insuficientes: {len(df) if df is not None else 0} bars",
                }
                return
            result = await asyncio.to_thread(
                permutation_test, genome, df,
                n_permutations=req.n_permutations,
            )
            result["status"] = "done"
            _reality_check_results[task_id] = result
        except Exception as e:
            logger.error(f"Reality check failed: {e}", exc_info=True)
            _reality_check_results[task_id] = {"status": "error", "error": str(e)}

    bg.add_task(_run_check)
    return {"task_id": task_id, "status": "started", "n_permutations": req.n_permutations}


@router.get("/reality-check/{task_id}")
async def get_reality_check(task_id: str):
    """Retorna resultado do permutation test."""
    result = _reality_check_results.get(task_id)
    if not result:
        raise HTTPException(status_code=404, detail="Reality check não encontrado")
    return result


# ── Validation Pipeline (WFM + MC + SPP) ─────────────────────────────────────

class ValidateStartRequest(BaseModel):
    symbol: str
    genomes: List[dict]
    days: int = Field(default=90, ge=30, le=730)
    capital: float = Field(default=1000.0, gt=0)
    position_size: float = Field(default=100.0, gt=0)


@router.post("/validate/start")
async def start_validation(req: ValidateStartRequest, bg: BackgroundTasks):
    """Lança pipeline de validação em background (WFM → MC → SPP)."""
    from backend.evolution.validation.robustness import run_validation_pipeline

    task_id = str(uuid.uuid4())
    bg.add_task(
        run_validation_pipeline,
        task_id, req.genomes, req.symbol,
        req.days, req.capital, req.position_size,
    )
    return {
        "task_id": task_id,
        "status": "started",
        "n_genomes": len(req.genomes),
        "symbol": req.symbol,
    }


@router.get("/validate/{task_id}")
async def get_validation(task_id: str):
    """Retorna status/resultado do pipeline de validação."""
    from backend.evolution.validation.robustness import get_validation_status, _serialize_pipeline

    result = get_validation_status(task_id)
    if not result:
        raise HTTPException(status_code=404, detail="Validação não encontrada")
    return _serialize_pipeline(result)


# ══════════════════════════════════════════════════════════════════════════════
# TURBO EVOLUTION ENGINE (Sprint 18)
# ══════════════════════════════════════════════════════════════════════════════

class TurboStartRequest(BaseModel):
    symbol: str = Field(..., examples=["BTCUSDT"])
    timeframe: str = Field("1h", examples=["1h", "4h"])
    days: int = Field(180, ge=30, le=730)
    population_size: int = Field(100, ge=5, le=500)
    generations: int = Field(100, ge=5, le=500)
    capital: float = Field(1000.0, gt=0)
    use_surrogate: bool = Field(True)
    use_gpu: bool = Field(False)


@router.post("/turbo/start")
async def start_turbo_evolution(req: TurboStartRequest, bg: BackgroundTasks):
    """Launch Turbo Evolution Engine (vectorized + surrogate model)."""
    from backend.evolution.core.vectorized_engine import TurboEvolutionEngine, get_turbo_status

    task_id = str(uuid.uuid4())

    engine = TurboEvolutionEngine(
        symbol=req.symbol.upper(),
        timeframe=req.timeframe,
        days=req.days,
        popsize=req.population_size,
        max_generations=req.generations,
        capital=req.capital,
        use_surrogate=req.use_surrogate,
        use_gpu=req.use_gpu,
        task_id=task_id,
    )

    bg.add_task(engine.run)

    return {
        "task_id": task_id,
        "status": "started",
        "symbol": req.symbol.upper(),
        "config": {
            "popsize": req.population_size,
            "generations": req.generations,
            "days": req.days,
            "surrogate": req.use_surrogate,
            "gpu": req.use_gpu,
        },
    }


@router.get("/turbo/status/{task_id}")
async def get_turbo_evolution_status(task_id: str):
    """Poll Turbo Evolution Engine progress."""
    from backend.evolution.core.vectorized_engine import get_turbo_status

    status = get_turbo_status(task_id)
    if status is None:
        raise HTTPException(status_code=404, detail="Turbo task not found")

    return {
        "task_id": status.task_id,
        "status": status.status,
        "symbol": status.symbol,
        "generation": status.generation,
        "max_generations": status.max_generations,
        "best_fitness": round(status.best_fitness, 4),
        "best_sharpe": round(status.best_sharpe, 2),
        "evaluations_total": status.evaluations_total,
        "surrogate_skips": status.surrogate_skips,
        "wall_time_seconds": round(status.wall_time_seconds, 1),
        "phase": status.phase,
    }


@router.get("/turbo/list")
async def list_turbo_evolutions():
    """List all active/completed turbo evolution tasks."""
    from backend.evolution.core.vectorized_engine import list_turbo_tasks

    tasks = list_turbo_tasks()
    return [
        {
            "task_id": s.task_id,
            "status": s.status,
            "symbol": s.symbol,
            "generation": s.generation,
            "best_fitness": round(s.best_fitness, 4),
            "phase": s.phase,
        }
        for s in tasks
    ]


@router.post("/turbo/{task_id}/cancel")
async def cancel_turbo_evolution(task_id: str):
    """Cancel a running turbo evolution."""
    from backend.evolution.core.vectorized_engine import cancel_turbo_task

    ok = cancel_turbo_task(task_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Task not found or already finished")
    return {"task_id": task_id, "status": "cancelled"}


# ── Turbo Portfolio Endpoints ─────────────────────────────────────────────

class TurboPortfolioStartRequest(BaseModel):
    symbols: List[str] = Field(..., min_length=2, max_length=20)
    timeframe: str = Field("1h", examples=["1h", "4h"])
    days: int = Field(180, ge=30, le=730)
    population_size: int = Field(100, ge=5, le=500)
    generations: int = Field(100, ge=5, le=500)
    capital: float = Field(1000.0, gt=0)
    use_surrogate: bool = Field(True)

    model_config = {"extra": "ignore"}

TurboPortfolioStartRequest.model_rebuild()


@router.post("/turbo/portfolio/start")
async def start_turbo_portfolio_evolution(
    req: TurboPortfolioStartRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Launch turbo portfolio evolution (vectorized engine, multi-symbol).

    Uses TurboEvolutionEngine per symbol for 20-70x faster evaluations.
    """
    from backend.evolution.core.vectorized_engine import run_turbo_portfolio
    from backend.database.db import AsyncSessionLocal

    symbols = [s.upper() for s in req.symbols]
    task_id = str(uuid.uuid4())

    # Create per-symbol EvolutionRun records in DB
    evo_run_ids_by_symbol = {}
    for sym in symbols:
        evo_run = EvolutionRun(
            task_id=f"{task_id}:{sym}",
            symbol=sym,
            timeframe=req.timeframe,
            config_json=req.model_dump(),
            status="running",
        )
        db.add(evo_run)
    await db.commit()

    for sym in symbols:
        result = await db.execute(
            select(EvolutionRun).where(EvolutionRun.task_id == f"{task_id}:{sym}")
        )
        run = result.scalar_one_or_none()
        if run:
            evo_run_ids_by_symbol[sym] = run.id

    # Callback to save genomes to DB
    async def save_genome_fn(tid: str, genome_dict: dict, result_dict: dict):
        evolved_sym = genome_dict.get("_evolved_symbol", "")
        run_id = evo_run_ids_by_symbol.get(evolved_sym)
        if not run_id:
            run_id = next(iter(evo_run_ids_by_symbol.values()), None)
        if not run_id:
            return
        async with AsyncSessionLocal() as session:
            model = StrategyGenomeModel(
                evolution_run_id=run_id,
                genome_id=genome_dict.get("genome_id", str(uuid.uuid4())),
                generation=genome_dict.get("generation", 0),
                parent_id=genome_dict.get("parent_id"),
                genome_json=genome_dict,
                fitness=result_dict.get("fitness"),
                sharpe=result_dict.get("sharpe"),
                max_drawdown=result_dict.get("max_drawdown"),
                n_trades=result_dict.get("n_trades"),
                profit_factor=result_dict.get("profit_factor"),
            )
            session.add(model)
            await session.commit()

    # Callback to save portfolio result
    async def save_portfolio_fn(tid: str, portfolio_dict: dict, successful_symbols: list):
        first_run_id = next(iter(evo_run_ids_by_symbol.values()), None)
        async with AsyncSessionLocal() as session:
            model = PortfolioResultModel(
                task_id=tid,
                evolution_run_id=first_run_id,
                symbols=successful_symbols,
                weights=portfolio_dict.get("weights", {}),
                method=portfolio_dict.get("method", ""),
                portfolio_sharpe=portfolio_dict.get("portfolio_sharpe"),
                portfolio_return=portfolio_dict.get("portfolio_return"),
                portfolio_volatility=portfolio_dict.get("portfolio_volatility"),
                max_drawdown=portfolio_dict.get("max_drawdown"),
                diversification_ratio=portfolio_dict.get("diversification_ratio"),
                correlation_matrix=portfolio_dict.get("correlation_matrix"),
            )
            session.add(model)
            from datetime import datetime, timezone
            now = datetime.now(timezone.utc)
            # Mark successful symbols as done with per-symbol fitness
            for sym in successful_symbols:
                sym_task_id = f"{tid}:{sym}"
                result = await session.execute(
                    select(EvolutionRun).where(EvolutionRun.task_id == sym_task_id)
                )
                run = result.scalar_one_or_none()
                if run:
                    run.status = "done"
                    # Use per-symbol fitness from genome, not portfolio sharpe
                    sym_fitness = portfolio_dict.get("per_symbol_fitness", {}).get(sym)
                    run.best_fitness = sym_fitness if sym_fitness is not None else portfolio_dict.get("portfolio_sharpe")
                    run.generations_done = portfolio_dict.get("per_symbol_generations", {}).get(sym, 0)
                    run.finished_at = now
            # Mark failed symbols as error
            failed = [s for s in symbols if s not in successful_symbols]
            for sym in failed:
                sym_task_id = f"{tid}:{sym}"
                result = await session.execute(
                    select(EvolutionRun).where(EvolutionRun.task_id == sym_task_id)
                )
                run = result.scalar_one_or_none()
                if run and run.status != "done":
                    run.status = "error"
                    run.finished_at = now
            await session.commit()

    background_tasks.add_task(
        run_turbo_portfolio,
        task_id=task_id,
        symbols=symbols,
        days=req.days,
        generations=req.generations,
        population_size=req.population_size,
        capital=req.capital,
        timeframe=req.timeframe,
        use_surrogate=req.use_surrogate,
        db_save_fn=save_genome_fn,
        db_save_portfolio_fn=save_portfolio_fn,
    )

    return {
        "task_id": task_id,
        "status": "started",
        "symbols": symbols,
        "config": {
            "popsize": req.population_size,
            "generations": req.generations,
            "days": req.days,
            "surrogate": req.use_surrogate,
        },
    }


@router.get("/turbo/portfolio/status/{task_id}")
async def get_turbo_portfolio_evo_status(task_id: str):
    """Poll turbo portfolio evolution progress."""
    from backend.evolution.core.vectorized_engine import get_turbo_portfolio_status

    status = get_turbo_portfolio_status(task_id)
    if status is None:
        raise HTTPException(status_code=404, detail="Turbo portfolio task not found")

    result = status.to_dict()

    # Ensure numpy types are JSON-serializable
    import json

    def _numpy_safe(obj):
        if hasattr(obj, "item"):
            return obj.item()
        if hasattr(obj, "tolist"):
            return obj.tolist()
        raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

    try:
        result = json.loads(json.dumps(result, default=_numpy_safe))
    except Exception:
        pass

    return result


@router.post("/turbo/portfolio/{task_id}/cancel")
async def cancel_turbo_portfolio_evo(task_id: str):
    """Cancel a running turbo portfolio evolution."""
    from backend.evolution.core.vectorized_engine import cancel_turbo_portfolio

    ok = cancel_turbo_portfolio(task_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Turbo portfolio task not found or already finished")
    return {"task_id": task_id, "status": "cancelled"}
