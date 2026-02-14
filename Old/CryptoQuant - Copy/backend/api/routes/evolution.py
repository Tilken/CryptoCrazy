"""
Endpoints de evolução genética (tarefas longas).
"""

import sys
from pathlib import Path

# Garante que o diretório PAI de `CryptoQuant/` esteja no sys.path
# Para este arquivo (backend/api/routes/evolution.py), parents[4] == "CryptoCrazy"
_root = Path(__file__).resolve().parents[4]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

from fastapi import APIRouter, HTTPException, BackgroundTasks
from pydantic import BaseModel
from typing import Optional, Dict, Any
from uuid import uuid4
import asyncio
import threading
import logging

from websocket.events import ws_manager

# DESABILITADO: Não usar Celery por enquanto (requer Redis)
# Para habilitar Celery, mude para True e inicie Redis + Celery worker
USE_CELERY = False
logging.info("Evolution usando threading mode (Celery desabilitado)")

router = APIRouter()

# In-memory task store (use Redis em produção)
evolution_tasks: Dict[str, Dict[str, Any]] = {}


# Models
class EvolutionRequest(BaseModel):
    symbol: str = "BTCUSDT"
    interval: str = "1h"
    days: int = 180

    # Evolution config
    population_size: int = 100
    n_generations: int = 50
    train_split: float = 0.7

    # Filters
    use_filters: bool = True
    min_sharpe: float = 0.5
    min_trades_per_week: float = 1.0

    # Validation
    validate_best: bool = True
    use_monte_carlo: bool = True
    monte_carlo_simulations: int = 100

    # Continuous Mining
    continuous_mode: bool = False
    target_strategies: int = 10  # Quantas estratégias aprovadas queremos
    auto_save: bool = True  # Salvar automaticamente estratégias aprovadas


class EvolutionResponse(BaseModel):
    task_id: str
    status: str
    message: str


class EvolutionStatus(BaseModel):
    task_id: str
    status: str  # "pending", "running", "completed", "failed"
    progress: float  # 0.0 - 1.0
    current_generation: Optional[int] = None
    best_fitness: Optional[float] = None
    message: Optional[str] = None
    result: Optional[Dict[str, Any]] = None


# Endpoints
@router.post("/start", response_model=EvolutionResponse)
async def start_evolution(request: EvolutionRequest, background_tasks: BackgroundTasks):
    """
    Inicia evolução genética em background.

    Returns:
        task_id para acompanhar progresso via WebSocket ou polling
    """
    task_id = str(uuid4())

    # Monta config compacta para Celery
    evolution_config: Dict[str, Any] = {
        "symbol": request.symbol,
        "interval": request.interval,
        "days": request.days,
        "evolution_params": {
            "population_size": request.population_size,
            "n_generations": request.n_generations,
            "train_split": request.train_split,
            "use_filters": request.use_filters,
            "filter_config": {
                "min_sharpe": request.min_sharpe,
                "min_trades_per_week": request.min_trades_per_week,
            },
            "validate_best": request.validate_best,
            "use_monte_carlo": request.use_monte_carlo,
            "monte_carlo_simulations": request.monte_carlo_simulations,
        },
    }

    # Initialize task
    evolution_tasks[task_id] = {
        "status": "pending",
        "progress": 0.0,
        "current_generation": 0,
        "best_fitness": None,
        "message": "Inicializando...",
        "result": None,
    }

    if USE_CELERY:
        # Use Celery if available
        async_result = run_evolution_task.delay(task_id, evolution_config)
        evolution_tasks[task_id]["celery_id"] = async_result.id
        evolution_tasks[task_id]["message"] = "Enfileirado no Celery..."
        evolution_tasks[task_id]["status"] = "queued"
        message = "Evolução enfileirada no Celery"
    else:
        # Use threading mode
        evolution_tasks[task_id]["message"] = "Iniciando em background..."
        evolution_tasks[task_id]["status"] = "running"

        # Simple callback that updates task dict (no async needed)
        def progress_callback(gen: int, fitness: float):
            evolution_tasks[task_id]["current_generation"] = gen
            evolution_tasks[task_id]["best_fitness"] = fitness
            evolution_tasks[task_id]["progress"] = gen / request.n_generations

        # Run in background thread (não usa BackgroundTasks pois precisa de thread real)
        thread = threading.Thread(
            target=run_evolution_sync,
            args=(task_id, request, progress_callback),
            daemon=True
        )
        thread.start()
        message = "Evolução iniciada em background"

    return EvolutionResponse(
        task_id=task_id,
        status=evolution_tasks[task_id]["status"],
        message=f"{message}. Use /status/{{task_id}} ou WebSocket evolution:{{task_id}} para acompanhar.",
    )


async def save_strategy_to_db(genome, result, symbol: str, interval: str):
    """Salva estratégia aprovada no banco de dados"""
    from database.models import Strategy
    from database.database import SessionLocal
    import pickle

    async with SessionLocal() as db:
        # Cria nome único baseado em timestamp
        name = f"strategy_{symbol}_{interval}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        # Serializa o genome
        expression = pickle.dumps(genome).hex()

        # Cria Strategy object
        strategy = Strategy(
            name=name,
            description=f"Auto-evolved strategy for {symbol} {interval}",
            expression=expression,
            generation=result.generation,
            fitness=result.best_train_fitness,
            population_id=result.population_id if hasattr(result, 'population_id') else None,
            sharpe_ratio=result.best_train_fitness,  # Train fitness
            oos_sharpe=result.best_test_fitness,  # Test fitness
            symbol=symbol,
            timeframe=interval,
            is_validated=True,  # Passou pelos filtros
        )

        db.add(strategy)
        await db.commit()
        await db.refresh(strategy)

        logging.info(f"[AutoSave] Strategy saved: {name} (ID: {strategy.id})")
        return strategy.id


def run_evolution_sync(
    task_id: str,
    request: EvolutionRequest,
    progress_callback,
):
    """Executa evolução em background (função síncrona para threading)."""
    try:
        logging.info(f"[Evolution {task_id}] Starting evolution (continuous={request.continuous_mode})")

        from CryptoQuant.evolution import GeneticEvolver, EvolutionConfig
        from database.market_data_cache import download_and_cache_historical_data

        evolution_tasks[task_id]["message"] = "Buscando dados do cache..."
        logging.info(f"[Evolution {task_id}] Fetching data from cache...")

        # Usa cache (com download automático se necessário)
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        data, prices, timestamps, issues = loop.run_until_complete(
            download_and_cache_historical_data(
                symbol=request.symbol,
                interval=request.interval,
                days=request.days
            )
        )

        if issues:
            logging.warning(f"[Evolution {task_id}] Data quality issues: {issues}")
            evolution_tasks[task_id]["message"] = f"Aviso: {len(issues)} problemas de qualidade detectados"

        logging.info(f"[Evolution {task_id}] Data fetched: {len(data)} candles")

        config = EvolutionConfig(
            population_size=request.population_size,
            n_generations=request.n_generations,
            train_split=request.train_split,
            use_filters=request.use_filters,
            filter_config={
                "min_sharpe": request.min_sharpe,
                "min_trades_per_week": request.min_trades_per_week,
            },
            validate_best=request.validate_best,
            use_monte_carlo=request.use_monte_carlo,
            monte_carlo_simulations=request.monte_carlo_simulations,
        )

        # Continuous Mining Loop
        approved_count = 0
        total_runs = 0
        best_fitness_overall = None
        saved_strategy_ids = []

        while True:
            # Verifica se foi cancelado
            if evolution_tasks[task_id].get("status") == "cancelled":
                logging.info(f"[Evolution {task_id}] Mining cancelled by user")
                break

            total_runs += 1
            run_label = f"Run {total_runs}" if request.continuous_mode else "Evolution"

            evolution_tasks[task_id]["message"] = f"{run_label}: Executando evolução..."
            logging.info(f"[Evolution {task_id}] {run_label} starting (approved: {approved_count}/{request.target_strategies})")

            def callback_wrapper(gen: int, avg_f: float, max_f: float, test_f: Optional[float]):
                progress_callback(gen, max_f)
                if request.continuous_mode:
                    # Atualiza mensagem com estatísticas de mining
                    approval_rate = (approved_count / total_runs * 100) if total_runs > 0 else 0
                    evolution_tasks[task_id]["message"] = (
                        f"Mining: {approved_count}/{request.target_strategies} estratégias | "
                        f"Run {total_runs} (Gen {gen}/{request.n_generations}) | "
                        f"Taxa: {approval_rate:.1f}%"
                    )

            evolver = GeneticEvolver(config, on_generation=callback_wrapper)
            result = evolver.evolve(data, prices, timestamps)

            logging.info(f"[Evolution {task_id}] {run_label} completed")

            # Verifica se passou nos filtros e validação
            validation_passed = False
            if result.validation_results:
                validation_passed = result.validation_results.get("passed", False)

            passed_filters = False
            if result.filter_results:
                passed_filters = all(getattr(f, "passed", False) for f in result.filter_results)

            # Atualiza melhor fitness geral
            if best_fitness_overall is None or result.best_train_fitness > best_fitness_overall:
                best_fitness_overall = result.best_train_fitness

            # Salva estratégia se passou nos filtros
            strategy_approved = passed_filters and (validation_passed if request.validate_best else True)

            if strategy_approved and request.auto_save:
                try:
                    strategy_id = loop.run_until_complete(
                        save_strategy_to_db(result.best_genome, result, request.symbol, request.interval)
                    )
                    saved_strategy_ids.append(strategy_id)
                    approved_count += 1
                    logging.info(f"[Evolution {task_id}] Strategy approved and saved (ID: {strategy_id})")
                except Exception as save_error:
                    logging.error(f"[Evolution {task_id}] Failed to save strategy: {save_error}")

            # Se não for continuous mode, para após primeira execução
            if not request.continuous_mode:
                evolution_tasks[task_id].update({
                    "status": "completed",
                    "progress": 1.0,
                    "message": "Evolução concluída!",
                    "result": {
                        "best_train_fitness": result.best_train_fitness,
                        "best_test_fitness": result.best_test_fitness,
                        "generation": result.generation,
                        "passed_filters": passed_filters,
                        "validation_passed": validation_passed,
                        "approved": strategy_approved,
                    },
                })
                break

            # Verifica se atingiu target de estratégias aprovadas
            if approved_count >= request.target_strategies:
                logging.info(f"[Evolution {task_id}] Target reached: {approved_count} strategies approved")
                approval_rate = (approved_count / total_runs * 100) if total_runs > 0 else 0
                evolution_tasks[task_id].update({
                    "status": "completed",
                    "progress": 1.0,
                    "message": f"Mining concluído! {approved_count} estratégias aprovadas em {total_runs} runs (taxa: {approval_rate:.1f}%)",
                    "result": {
                        "total_runs": total_runs,
                        "approved_count": approved_count,
                        "approval_rate": approval_rate,
                        "best_fitness_overall": best_fitness_overall,
                        "saved_strategy_ids": saved_strategy_ids,
                    },
                })
                break

        loop.close()
        logging.info(f"[Evolution {task_id}] Task completed successfully")

    except Exception as e:
        logging.error(f"[Evolution {task_id}] Error: {str(e)}", exc_info=True)
        evolution_tasks[task_id].update({
            "status": "failed",
            "message": f"Erro: {str(e)}",
        })


@router.get("/status/{task_id}", response_model=EvolutionStatus)
async def get_evolution_status(task_id: str):
    """
    Consulta status de evolução.
    Alternativa ao WebSocket (polling).
    """
    if task_id not in evolution_tasks:
        raise HTTPException(status_code=404, detail="Task not found")

    task = evolution_tasks[task_id]
    celery_id = task.get("celery_id")

    # Se estiver ligado ao Celery, sincroniza estado com o backend do Celery
    if celery_id:
        async_result = celery_app.AsyncResult(celery_id)
        state = async_result.state  # PENDING, STARTED, PROGRESS, SUCCESS, FAILURE, RETRY
        info = async_result.info or {}

        status_map = {
            "PENDING": "pending",
            "STARTED": "running",
            "PROGRESS": "running",
            "SUCCESS": "completed",
            "FAILURE": "failed",
            "RETRY": "running",
        }
        mapped_status = status_map.get(state, "unknown")

        # Atualiza cache local
        task["status"] = mapped_status
        if "progress" in info:
            task["progress"] = float(info.get("progress", 0.0))
        if "best_fitness" in info:
            task["best_fitness"] = float(info.get("best_fitness"))
        if "status" in info:
            task["message"] = str(info.get("status"))

        # Resultado final (quando SUCCESS)
        if state == "SUCCESS":
            result = async_result.result or {}
            task["result"] = result.get("result")
            task["message"] = result.get("status", "completed")
            task["progress"] = 1.0

        # Também empurra update via WebSocket (para dashboards em tempo real)
        await ws_manager.send_to_topic(
            f"evolution:{task_id}",
            dict(task),
        )

    return EvolutionStatus(
        task_id=task_id,
        status=task.get("status", "unknown"),
        progress=task.get("progress", 0.0),
        current_generation=task.get("current_generation"),
        best_fitness=task.get("best_fitness"),
        message=task.get("message"),
        result=task.get("result"),
    )


@router.delete("/cancel/{task_id}")
async def cancel_evolution(task_id: str):
    """Cancela evolução em andamento (marca como cancelled; execução pode continuar até parar)."""
    if task_id not in evolution_tasks:
        raise HTTPException(status_code=404, detail="Task not found")

    evolution_tasks[task_id]["status"] = "cancelled"
    return {"message": "Evolution cancelled", "task_id": task_id}


@router.get("/jobs")
async def list_evolution_jobs():
    """Lista jobs de evolução (últimos 20)."""
    items = [
        {"task_id": k, "status": v.get("status", "unknown")}
        for k, v in list(evolution_tasks.items())[-20:]
    ]
    return {"jobs": items}
