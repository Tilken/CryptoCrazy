"""
Endpoints de evolução genética (tarefas longas).
"""

from paths import setup_paths
setup_paths()

from fastapi import APIRouter, HTTPException, BackgroundTasks
from pydantic import BaseModel
from typing import Optional, Dict, Any, List
from uuid import uuid4
from datetime import datetime
import asyncio
import threading
import logging
import numpy as np
import hashlib
import json

from websocket.events import ws_manager

# DESABILITADO: Não usar Celery por enquanto (requer Redis)
USE_CELERY = False

router = APIRouter()

# In-memory task store (use Redis em produção)
evolution_tasks: Dict[str, Dict[str, Any]] = {}


def generate_strategy_hash(genome) -> str:
    """
    Gera um hash SHA256 único para uma estratégia (genoma).
    Isso permite identificar estratégias duplicadas.

    Args:
        genome: O genoma da estratégia (lista/array de valores)

    Returns:
        Hash SHA256 hexadecimal da estratégia
    """
    try:
        # Convert genome to a consistent string representation
        if hasattr(genome, 'tolist'):
            genome_list = genome.tolist()
        else:
            genome_list = list(genome)

        # Extract actual values from DEAP Primitives (handles DEAP genomes)
        # DEAP stores values as Primitive objects that can't be JSON serialized
        extracted_values = []
        for x in genome_list:
            # If it's a DEAP Primitive, extract the actual value
            if hasattr(x, 'value'):
                extracted_values.append(x.value)
            # If it's a number, use it directly
            elif isinstance(x, (int, float, np.integer, np.floating)):
                extracted_values.append(float(x))
            # Otherwise convert to string
            else:
                extracted_values.append(str(x))

        # Round floats to avoid floating point precision issues
        genome_rounded = [round(float(x), 6) if isinstance(x, (int, float)) else x for x in extracted_values]

        # Create deterministic JSON string
        genome_str = json.dumps(genome_rounded, sort_keys=True)

        # Generate SHA256 hash
        return hashlib.sha256(genome_str.encode()).hexdigest()
    except Exception as e:
        logging.warning(f"Error generating strategy hash: {e}")
        # Fallback: return hash of string representation
        return hashlib.sha256(str(genome).encode()).hexdigest()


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

    # Data quality (máximo gap de dados aceitável em horas)
    max_allowed_data_gap_hours: float = 96.0

    # Multi-Timeframe
    use_multi_timeframe: bool = False
    test_timeframes: List[str] = ["1h"]  # Timeframes para testar (ex: ["1h", "4h", "1d"])

    # Continuous Mining
    continuous_mode: bool = False
    target_strategies: int = 10  # Quantas estratégias aprovadas queremos
    auto_save: bool = True  # Salvar automaticamente estratégias aprovadas

    # Indicators
    indicators: List[Dict[str, Any]] = []  # Lista de indicadores selecionados
    max_indicators_per_strategy: int = 6  # Máximo de indicadores que cada estratégia pode usar

    # Fitness formula: "sharpe_simple" ou "sharpe_with_dd" (0.7*Sharpe + 0.3*(1-|DD|))
    fitness_formula: str = "sharpe_simple"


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
    avg_fitness: Optional[float] = None
    fitness_history: Optional[List[Dict[str, Any]]] = None
    message: Optional[str] = None
    result: Optional[Dict[str, Any]] = None
    # Rejection stats
    total_tested: Optional[int] = None
    total_duplicates: Optional[int] = None
    rejection_stats: Optional[Dict[str, int]] = None
    approved_count: Optional[int] = None
    total_runs: Optional[int] = None


# Endpoints
@router.post("/start", response_model=EvolutionResponse)
async def start_evolution(request: EvolutionRequest, background_tasks: BackgroundTasks):
    """
    Inicia evolução genética em background.

    Returns:
        task_id para acompanhar progresso via WebSocket ou polling
    """
    task_id = str(uuid4())
    logger = logging.getLogger(__name__)
    logger.info(f"[Evolution {task_id}] Start request: symbol={request.symbol} interval={request.interval} "
                f"pop={request.population_size} gens={request.n_generations} "
                f"filters={request.use_filters} continuous={request.continuous_mode}")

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
                "max_allowed_data_gap_hours": request.max_allowed_data_gap_hours,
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
        "avg_fitness": None,
        "fitness_history": [],  # List of {generation, best_fitness, avg_fitness, min_fitness}
        "message": "Inicializando...",
        "result": None,
        "tested_strategy_hashes": set(),  # Track unique strategies to avoid duplicates
        "duplicate_count": 0,  # Count of duplicate strategies found
        "rejection_stats": {},  # Track rejection reasons: {reason: count}
        "approved_count": 0,  # Count of approved strategies
        "total_runs": 0,  # Total evolution runs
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
        # Signature matches evolver: (gen, avg_fitness, max_fitness, test_fitness)
        def progress_callback(gen: int, avg_fitness: float, max_fitness: float, test_fitness: Optional[float]):
            evolution_tasks[task_id]["current_generation"] = gen
            # Update best fitness ONLY if better than previous best (global best)
            current_best = evolution_tasks[task_id].get("best_fitness")
            if current_best is None or max_fitness > current_best:
                evolution_tasks[task_id]["best_fitness"] = max_fitness
            evolution_tasks[task_id]["avg_fitness"] = avg_fitness
            evolution_tasks[task_id]["progress"] = gen / request.n_generations

            # Store fitness history for chart
            # We don't have min_fitness directly, estimate it as avg - (max - avg)
            min_fitness_est = avg_fitness - (max_fitness - avg_fitness)

            evolution_tasks[task_id]["fitness_history"].append({
                "generation": gen - 1,  # Zero-based for frontend
                "best_fitness": max_fitness,
                "avg_fitness": avg_fitness,
                "min_fitness": min_fitness_est,
                "test_fitness": test_fitness,
            })
            # Cap history to avoid huge payloads and localStorage quota (continuous mining)
            _max_fitness_history = 150
            if len(evolution_tasks[task_id]["fitness_history"]) > _max_fitness_history:
                evolution_tasks[task_id]["fitness_history"] = evolution_tasks[task_id]["fitness_history"][-_max_fitness_history:]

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


async def test_strategy_on_timeframe(
    genome,
    symbol: str,
    interval: str,
    days: int,
    indicators: List[Dict[str, Any]],
    train_split: float = 0.7
):
    """
    Testa uma estratégia (genome) em um timeframe específico

    Returns:
        Dict com métricas: sharpe_train, sharpe_test, num_trades, etc.
    """
    from database.market_data_cache import download_and_cache_historical_data
    from CryptoQuant.indicators import create_features_from_indicators
    from CryptoQuant.evolution.evolver import compile_to_numba
    from CryptoQuant.evolution import GeneticEvolver, EvolutionConfig
    from CryptoQuant.simulation.backtester import VectorBTBacktester

    try:
        # Baixa dados do timeframe
        data, prices, timestamps, issues = await download_and_cache_historical_data(
            symbol=symbol,
            interval=interval,
            days=days
        )

        if data is None or len(prices) < 100:
            return {"error": "Insufficient data", "timeframe": interval}

        # Cria features com indicadores (se houver)
        if indicators and len(indicators) > 0:
            if isinstance(data, np.ndarray):
                data_dict = {
                    "open": data[:, 0],
                    "high": data[:, 1],
                    "low": data[:, 2],
                    "close": data[:, 3],
                    "volume": data[:, 4],
                }
            else:
                data_dict = data
            data = create_features_from_indicators(data_dict, indicators)

        # Split train/test
        split_idx = int(len(prices) * train_split)

        if isinstance(data, dict):
            train_data = {k: v[:split_idx] for k, v in data.items()}
            test_data = {k: v[split_idx:] for k, v in data.items()}
        else:
            train_data = data[:split_idx]
            test_data = data[split_idx:]

        train_prices = prices[:split_idx]
        test_prices = prices[split_idx:]
        train_timestamps = timestamps[:split_idx] if timestamps is not None else None
        test_timestamps = timestamps[split_idx:] if timestamps is not None else None

        # Compile strategy to numba
        temp_config = EvolutionConfig()
        temp_evolver = GeneticEvolver(temp_config)
        strategy_func = compile_to_numba(genome, temp_evolver.pset)

        # Evaluate on train/test (freq deve refletir o timeframe dos dados)
        freq_map = {"1m": "1min", "5m": "5min", "15m": "15min", "1h": "1h", "4h": "4h", "1d": "1D"}
        freq = freq_map.get(interval, "1h")

        train_signals = strategy_func(train_data)
        train_backtester = VectorBTBacktester(train_prices, freq=freq, fees=0.0005)
        train_backtester.run_backtest(train_signals)
        train_metrics = train_backtester.get_metrics()

        test_signals = strategy_func(test_data)
        test_backtester = VectorBTBacktester(test_prices, freq=freq, fees=0.0005)
        test_backtester.run_backtest(test_signals)
        test_metrics = test_backtester.get_metrics()

        return {
            "timeframe": interval,
            "train_fitness": float(train_metrics.get("sharpe_ratio", 0)),
            "test_fitness": float(test_metrics.get("sharpe_ratio", 0)),
            "train_sharpe": float(train_metrics.get("sharpe_ratio", 0)),
            "test_sharpe": float(test_metrics.get("sharpe_ratio", 0)),
            "train_trades": int(train_metrics.get("num_trades", 0)),
            "test_trades": int(test_metrics.get("num_trades", 0)),
            "train_win_rate": float(train_metrics.get("win_rate", 0)),
            "test_win_rate": float(test_metrics.get("win_rate", 0)),
            "candles": len(prices),
        }
    except Exception as e:
        logging.error(f"Error testing strategy on {interval}: {e}", exc_info=True)
        return {"error": str(e), "timeframe": interval}


async def save_strategy_to_db(genome, result, symbol: str, interval: str, multi_tf_results=None, indicators_config=None):
    """Salva estratégia aprovada no banco de dados. indicators_config = lista de indicadores usados na evolução (para backtest consistente)."""
    from database.models import Strategy
    from database.database import SessionLocal
    import pickle
    import json

    async with SessionLocal() as db:
        # Cria nome único baseado em timestamp
        name = f"strategy_{symbol}_{interval}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        # Serializa o genome
        expression = pickle.dumps(genome).hex()

        # Metadados: multi-timeframe e indicadores usados (para backtest com mesmas features)
        metadata = {}
        if multi_tf_results:
            metadata["multi_timeframe_results"] = multi_tf_results
        if indicators_config is not None and len(indicators_config) > 0:
            metadata["indicators_config"] = indicators_config

        # Cria Strategy object
        # Proxy total_return for portfolio: evolution gives Sharpe, use as return proxy
        total_return_proxy = (result.best_train_fitness or 0) * 0.1

        strategy = Strategy(
            name=name,
            description=f"Auto-evolved strategy for {symbol} {interval}",
            expression=expression,
            generation=result.generation,
            fitness=result.best_train_fitness,
            population_id=result.population_id if hasattr(result, 'population_id') else None,
            sharpe_ratio=result.best_train_fitness,  # Train fitness
            oos_sharpe=result.best_test_fitness,  # Test fitness
            total_return=total_return_proxy,  # For portfolio optimization
            symbol=symbol,
            timeframe=interval,
            is_validated=True,  # Passou pelos filtros
            metadata=json.dumps(metadata) if metadata else None,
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

        # Handle both dict and array formats
        candle_count = len(timestamps) if timestamps is not None else 0
        logging.info(f"[Evolution {task_id}] Data fetched: {candle_count} candles")

        # Select indicators to use (random subset if max_indicators_per_strategy is set)
        import random
        indicators_to_use = request.indicators

        if request.indicators and len(request.indicators) > 0:
            if request.max_indicators_per_strategy and request.max_indicators_per_strategy < len(request.indicators):
                # Randomly select N indicators from the pool
                indicators_to_use = random.sample(request.indicators, request.max_indicators_per_strategy)
                logging.info(f"[Evolution {task_id}] Selected {len(indicators_to_use)} random indicators from pool of {len(request.indicators)}")
                evolution_tasks[task_id]["message"] = f"Usando {len(indicators_to_use)}/{len(request.indicators)} indicadores (seleção aleatória)..."
            else:
                logging.info(f"[Evolution {task_id}] Using all {len(request.indicators)} selected indicators")

        # Create features from indicators (if any)
        if indicators_to_use and len(indicators_to_use) > 0:
            logging.info(f"[Evolution {task_id}] Creating features from {len(indicators_to_use)} indicators...")
            evolution_tasks[task_id]["message"] = f"Criando features de {len(indicators_to_use)} indicadores..."

            from CryptoQuant.indicators import create_features_from_indicators

            # Convert data to dict format if needed
            if isinstance(data, np.ndarray):
                data_dict = {
                    "open": data[:, 0],
                    "high": data[:, 1],
                    "low": data[:, 2],
                    "close": data[:, 3],
                    "volume": data[:, 4],
                }
            else:
                data_dict = data

            # Create enhanced features
            data = create_features_from_indicators(data_dict, indicators_to_use)
            logging.info(f"[Evolution {task_id}] Features created: {len(data)} total features (from {len(data_dict)} original)")
        else:
            logging.info(f"[Evolution {task_id}] No indicators selected, using raw OHLCV data")

        config = EvolutionConfig(
            population_size=request.population_size,
            n_generations=request.n_generations,
            train_split=request.train_split,
            use_filters=request.use_filters,
            filter_config={
                "min_sharpe": request.min_sharpe,
                "min_trades_per_week": request.min_trades_per_week,
                "max_allowed_data_gap_hours": getattr(request, "max_allowed_data_gap_hours", 96.0),
            },
            validate_best=request.validate_best,
            use_monte_carlo=request.use_monte_carlo,
            monte_carlo_simulations=request.monte_carlo_simulations,
            fitness_formula=getattr(request, "fitness_formula", "sharpe_simple"),
        )

        logging.info(f"[Evolution {task_id}] Config: filters={config.use_filters} validate={config.validate_best} mc={config.use_monte_carlo} fitness={config.fitness_formula}")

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
            evolution_tasks[task_id]["total_runs"] = total_runs
            run_label = f"Run {total_runs}" if request.continuous_mode else "Evolution"

            evolution_tasks[task_id]["message"] = f"{run_label}: Executando evolução..."
            logging.info(f"[Evolution {task_id}] {run_label} starting (approved: {approved_count}/{request.target_strategies})")

            def callback_wrapper(gen: int, avg_f: float, max_f: float, test_f: Optional[float]):
                progress_callback(gen, avg_f, max_f, test_f)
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

            # Multi-Timeframe Testing
            multi_tf_results = None
            if request.use_multi_timeframe and len(request.test_timeframes) > 1:
                logging.info(f"[Evolution {task_id}] Testing on {len(request.test_timeframes)} timeframes...")
                evolution_tasks[task_id]["message"] = f"Testando em {len(request.test_timeframes)} timeframes..."

                multi_tf_results = []
                for tf in request.test_timeframes:
                    if tf == request.interval:
                        # Skip primary timeframe (already tested)
                        multi_tf_results.append({
                            "timeframe": tf,
                            "train_fitness": result.best_train_fitness,
                            "test_fitness": result.best_test_fitness if result.best_test_fitness else 0,
                            "note": "Primary timeframe"
                        })
                        continue

                    try:
                        tf_result = loop.run_until_complete(
                            test_strategy_on_timeframe(
                                result.best_individual,  # Corrected: was best_genome
                                request.symbol,
                                tf,
                                request.days,
                                indicators_to_use,  # Use same subset of indicators
                                request.train_split
                            )
                        )
                        multi_tf_results.append(tf_result)
                        logging.info(f"[Evolution {task_id}] {tf}: Sharpe={tf_result.get('test_sharpe', 0):.2f}")
                    except Exception as e:
                        logging.error(f"[Evolution {task_id}] Error testing {tf}: {e}")
                        multi_tf_results.append({"timeframe": tf, "error": str(e)})

                # Calculate average performance across timeframes
                valid_results = [r for r in multi_tf_results if "error" not in r and "test_sharpe" in r]
                if valid_results:
                    avg_test_sharpe = sum(r["test_sharpe"] for r in valid_results) / len(valid_results)
                    logging.info(f"[Evolution {task_id}] Avg Sharpe across {len(valid_results)} timeframes: {avg_test_sharpe:.2f}")

            # Multi-timeframe: reject if any timeframe failed
            multi_tf_ok = True
            if request.use_multi_timeframe and multi_tf_results is not None:
                failed_tfs = [r for r in multi_tf_results if r.get("error")]
                if failed_tfs:
                    multi_tf_ok = False
                    logging.info(
                        f"[Evolution {task_id}] Multi-timeframe validation failed: "
                        f"{len(failed_tfs)} timeframe(s) with errors"
                    )

            # Verifica se passou nos filtros e validação
            # Se não há validação configurada, passa por padrão
            validation_passed = True  # Default: passa se não há validação
            if result.validation_results:
                validation_passed = result.validation_results.get("passed", False)

            # Se não há filtros configurados, passa por padrão
            passed_filters = True  # Default: passa se não há filtros
            if result.filter_results:
                passed_filters = all(getattr(f, "passed", False) for f in result.filter_results)

            # Atualiza melhor fitness geral
            if best_fitness_overall is None or result.best_train_fitness > best_fitness_overall:
                best_fitness_overall = result.best_train_fitness

            # Generate strategy hash to check for duplicates
            strategy_hash = generate_strategy_hash(result.best_individual)

            # Check if this exact strategy was already tested
            is_duplicate = strategy_hash in evolution_tasks[task_id]["tested_strategy_hashes"]
            if is_duplicate:
                evolution_tasks[task_id]["duplicate_count"] += 1
                logging.info(f"[Evolution {task_id}] Duplicate strategy detected (hash: {strategy_hash[:16]}...)")

            # Salva estratégia se passou nos filtros, validação e multi-timeframe
            strategy_approved = (
                passed_filters
                and (validation_passed if request.validate_best else True)
                and multi_tf_ok
            )

            logging.info(f"[Evolution {task_id}] Approval: filters={passed_filters} validation={validation_passed} multi_tf={multi_tf_ok} approved={strategy_approved}")

            if strategy_approved and request.auto_save:
                # Add hash to tested set
                evolution_tasks[task_id]["tested_strategy_hashes"].add(strategy_hash)

                try:
                    strategy_id = loop.run_until_complete(
                        save_strategy_to_db(
                            result.best_individual,
                            result,
                            request.symbol,
                            request.interval,
                            multi_tf_results=multi_tf_results,
                            indicators_config=indicators_to_use if indicators_to_use else None,
                        )
                    )
                    saved_strategy_ids.append(strategy_id)
                    approved_count += 1
                    evolution_tasks[task_id]["approved_count"] = approved_count
                    dup_msg = " (DUPLICATE)" if is_duplicate else ""
                    logging.info(f"[Evolution {task_id}] Strategy approved and saved (ID: {strategy_id}){dup_msg}")
                except Exception as save_error:
                    logging.error(f"[Evolution {task_id}] Failed to save strategy: {save_error}")
            else:
                # Track rejection in stats and log exact reason (filter_type + message)
                rejection_reason = "unknown"
                filter_name_str = "unknown_filter"
                reason_detail = "No reason provided"

                if not multi_tf_ok:
                    rejection_reason = "multi_timeframe_error"
                    reason_detail = "One or more timeframes failed backtest"
                    logging.info(f"Rejection logged: multi_timeframe_error - {reason_detail}")
                elif not passed_filters and result.filter_results:
                    for filter_result in result.filter_results:
                        if not getattr(filter_result, "passed", False):
                            ft = getattr(filter_result, "filter_type", None)
                            filter_name_str = ft.name if (ft and hasattr(ft, "name")) else (getattr(filter_result, "name", None) or getattr(filter_result, "filter_name") or "unknown_filter")
                            if not isinstance(filter_name_str, str):
                                filter_name_str = "unknown_filter"
                            reason_detail = getattr(filter_result, "message", None) or getattr(filter_result, "reason", "No reason provided")
                            rejection_reason = filter_name_str.lower().replace(" ", "_")
                            # Distinguir falha por exceção do filtro (ex.: min_sharpe_filter_error)
                            if reason_detail and "exception during filter execution" in str(reason_detail).lower():
                                rejection_reason = rejection_reason + "_filter_error"
                            logging.info(
                                f"Rejection logged: {filter_name_str} - Failed {filter_name_str}: {reason_detail}"
                            )
                            break
                elif request.validate_best and not validation_passed:
                    rejection_reason = "validation_failed"
                    reason_detail = "Failed out-of-sample validation"
                    logging.info(f"Rejection logged: validation_failed - {reason_detail}")

                # Update rejection stats
                if rejection_reason not in evolution_tasks[task_id]["rejection_stats"]:
                    evolution_tasks[task_id]["rejection_stats"][rejection_reason] = 0
                evolution_tasks[task_id]["rejection_stats"][rejection_reason] += 1

                # Log rejection for ML analysis
                try:
                    from CryptoQuant.analysis import get_analyzer
                    analyzer = get_analyzer()

                    if not passed_filters and result.filter_results:
                        for filter_result in result.filter_results:
                            if not getattr(filter_result, "passed", False):
                                ft = getattr(filter_result, "filter_type", None)
                                filter_name_str = ft.name if (ft and hasattr(ft, "name")) else (getattr(filter_result, "name", None) or getattr(filter_result, "filter_name") or "unknown_filter")
                                if not isinstance(filter_name_str, str):
                                    filter_name_str = "unknown_filter"
                                reason_detail = getattr(filter_result, "message", None) or getattr(filter_result, "reason", "No reason provided")
                                reason_type = filter_name_str.lower().replace(" ", "_")
                                reason_detail_full = f"Failed {filter_name_str}: {reason_detail}"

                                metrics = {
                                    "train_fitness": result.best_train_fitness,
                                    "test_fitness": result.best_test_fitness if result.best_test_fitness else 0,
                                    "generation": result.generation,
                                }
                                if getattr(filter_result, "details", None):
                                    metrics.update(filter_result.details)

                                analyzer.log_rejection(
                                    strategy_id=f"{task_id}_{total_runs}",
                                    reason_type=reason_type,
                                    reason_detail=reason_detail_full,
                                    metrics=metrics
                                )
                                break
                    elif request.validate_best and not validation_passed:
                        # Validation failed
                        reason_type = "validation"
                        reason_detail = "Failed out-of-sample validation"

                        metrics = {
                            "train_fitness": result.best_train_fitness,
                            "test_fitness": result.best_test_fitness if result.best_test_fitness else 0,
                            "generation": result.generation,
                        }

                        if result.validation_results:
                            for key, value in result.validation_results.items():
                                if isinstance(value, (int, float)):
                                    metrics[f"validation_{key}"] = value

                        analyzer.log_rejection(
                            strategy_id=f"{task_id}_{total_runs}",
                            reason_type=reason_type,
                            reason_detail=reason_detail,
                            metrics=metrics
                        )

                    logging.info(f"[Evolution {task_id}] Rejection logged for analysis")
                except Exception as log_error:
                    logging.warning(f"[Evolution {task_id}] Failed to log rejection: {log_error}")

            # Se não for continuous mode, para após primeira execução
            if not request.continuous_mode:
                result_data = {
                    "best_train_fitness": result.best_train_fitness,
                    "best_test_fitness": result.best_test_fitness,
                    "generation": result.generation,
                    "passed_filters": passed_filters,
                    "validation_passed": validation_passed,
                    "approved": strategy_approved,
                }

                # Add multi-timeframe results if available
                if multi_tf_results:
                    result_data["multi_timeframe_results"] = multi_tf_results

                evolution_tasks[task_id].update({
                    "status": "completed",
                    "progress": 1.0,
                    "message": "Evolução concluída!",
                    "result": result_data,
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

    # Celery integration (only when USE_CELERY=True and celery_app is available)
    celery_id = task.get("celery_id")
    if USE_CELERY and celery_id:
        try:
            from backend.celery_app import celery_app
            async_result = celery_app.AsyncResult(celery_id)
            state = async_result.state
            info = async_result.info or {}

            status_map = {
                "PENDING": "pending",
                "STARTED": "running",
                "PROGRESS": "running",
                "SUCCESS": "completed",
                "FAILURE": "failed",
                "RETRY": "running",
            }
            task["status"] = status_map.get(state, "unknown")
            if "progress" in info:
                task["progress"] = float(info.get("progress", 0.0))
            if "best_fitness" in info:
                task["best_fitness"] = float(info.get("best_fitness"))
            if "status" in info:
                task["message"] = str(info.get("status"))

            if state == "SUCCESS":
                result = async_result.result or {}
                task["result"] = result.get("result")
                task["message"] = result.get("status", "completed")
                task["progress"] = 1.0

            await ws_manager.send_to_topic(f"evolution:{task_id}", dict(task))
        except ImportError:
            logging.warning("Celery configured but celery_app not importable")

    # Return only last N fitness_history entries to keep response size bounded
    _max_history_return = 150
    fitness_history_raw = task.get("fitness_history", [])
    fitness_history = (
        fitness_history_raw[-_max_history_return:]
        if len(fitness_history_raw) > _max_history_return
        else fitness_history_raw
    )

    return EvolutionStatus(
        task_id=task_id,
        status=task.get("status", "unknown"),
        progress=task.get("progress", 0.0),
        current_generation=task.get("current_generation"),
        best_fitness=task.get("best_fitness"),
        avg_fitness=task.get("avg_fitness"),
        fitness_history=fitness_history,
        message=task.get("message"),
        result=task.get("result"),
        total_tested=len(task.get("tested_strategy_hashes", set())),
        total_duplicates=task.get("duplicate_count", 0),
        rejection_stats=task.get("rejection_stats", {}),
        approved_count=task.get("approved_count", 0),
        total_runs=task.get("total_runs", 0),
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
