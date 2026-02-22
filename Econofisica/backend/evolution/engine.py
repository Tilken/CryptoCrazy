"""
Motor de evolução de estratégias usando Differential Evolution.

scipy.optimize.differential_evolution é usado para otimização contínua.
Parâmetros discretos são codificados como floats e convertidos na decodificação.

Objetivo e callback estão em nível de módulo para evitar erro de pickle
quando o scipy usa multiprocessing (workers > 1) ou em algumas versões.
O contexto (df, capital, etc.) é passado via _de_context.
O DE roda em ThreadPoolExecutor para não bloquear o event loop do FastAPI.

--- Otimizacoes ---
1. popsize corrigido: scipy DE usa `popsize * n_params` individuos.
   Fix: `popsize = max(1, round(population_size / n_params))`.

2. Cache de resultados: _de_objective armazena FitnessResult no _result_cache.
   _de_callback busca do cache em vez de re-avaliar o melhor genoma.

3. Fitness sharing: penaliza genomas muito proximos de membros do arquivo
   de alta fitness, forcando diversidade na populacao.

4. DE params agressivos: mutation=(0.7, 1.5), recombination=0.9,
   strategy='randtobest1bin', tol=0.0, seed aleatorio.
"""
import asyncio
import logging
import uuid
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Optional, Callable

import numpy as np

from backend.evolution.genome import StrategyGenome, GENOME_BOUNDS, GENOME_KEYS
from backend.evolution.fitness import evaluate_genome, evaluate_genome_walk_forward, FitnessResult
from backend.evolution.walk_forward import WalkForwardConfig, generate_walk_forward_windows

logger = logging.getLogger(__name__)

# Estado global de evolucoes (em memoria)
_active_evolutions: dict = {}  # task_id -> {status, best_genomes, cancelled}

# Contexto para DE (preenchido antes de cada run; funcoes em modulo usam isso)
_de_context: dict = {}

# Cache de resultados: evita re-avaliar o mesmo vetor no callback
# Chave: bytes do vetor numpy (tobytes()); Valor: FitnessResult
_result_cache: dict = {}
_CACHE_MAX = 2000  # Limita consumo de memoria

# --- Fitness Sharing ---
# Arquivo de populacao: ultimos N vetores avaliados com fitness > threshold
# Usado para penalizar genomas muito proximos e forcar diversidade
_population_archive: list = []  # [(vec_normalizado, fitness)]
_ARCHIVE_MAX = 50               # Tamanho maximo do arquivo
_SHARING_RADIUS = 0.15           # Distancia normalizada abaixo da qual penaliza
_SHARING_PENALTY = 0.10          # Penalidade maxima por proximidade
_SHARING_FITNESS_THRESHOLD = 0.0 # So arquiva genomas com fitness acima disto

# Bounds ranges para normalizacao (precomputado)
_bounds_ranges: Optional[np.ndarray] = None


def _normalize_vec(vec: np.ndarray) -> np.ndarray:
    """Normaliza vetor para [0, 1] usando bounds do genoma."""
    global _bounds_ranges
    if _bounds_ranges is None:
        bounds = [(GENOME_BOUNDS[k][0], GENOME_BOUNDS[k][1]) for k in GENOME_KEYS]
        mins = np.array([b[0] for b in bounds])
        maxs = np.array([b[1] for b in bounds])
        _bounds_ranges = np.stack([mins, maxs - mins])  # [mins, ranges]
    mins, ranges = _bounds_ranges[0], _bounds_ranges[1]
    ranges = np.where(ranges < 1e-10, 1.0, ranges)
    return (vec - mins) / ranges


def _sharing_penalty(vec_norm: np.ndarray) -> float:
    """
    Calcula penalidade de fitness sharing.

    Genomas muito proximos de membros de alta fitness no arquivo
    recebem penalidade proporcional a proximidade.
    """
    if not _population_archive:
        return 0.0

    max_penalty = 0.0
    for arch_vec, arch_fitness in _population_archive:
        # Distancia euclidiana normalizada [0, sqrt(n_params)]
        dist = float(np.linalg.norm(vec_norm - arch_vec))
        # Normaliza pela dimensionalidade
        n = len(vec_norm)
        dist_norm = dist / np.sqrt(n)

        if dist_norm < _SHARING_RADIUS:
            # Penalidade proporcional: mais perto = mais penalidade
            # Escala pela fitness do membro do arquivo (protege nichos de alta fitness)
            proximity = 1.0 - (dist_norm / _SHARING_RADIUS)
            penalty = _SHARING_PENALTY * proximity * max(0.0, arch_fitness + 1.0)
            max_penalty = max(max_penalty, penalty)

    return max_penalty


def _update_archive(vec_norm: np.ndarray, fitness: float):
    """Adiciona ao arquivo de populacao se fitness for alta o suficiente."""
    if fitness < _SHARING_FITNESS_THRESHOLD:
        return

    _population_archive.append((vec_norm.copy(), fitness))

    # Remove duplicatas muito proximas (manter diversidade no proprio arquivo)
    if len(_population_archive) > _ARCHIVE_MAX:
        # Remove os de menor fitness
        _population_archive.sort(key=lambda x: x[1], reverse=True)
        del _population_archive[_ARCHIVE_MAX:]


def _de_objective(vec: np.ndarray, df, macro_df, capital, position_size, wf_windows, wf_aggregation) -> float:
    """Funcao objetivo em nivel de modulo (picklable). Recebe dados via args."""
    # Verifica cache antes de re-avaliar (local ao worker se workers > 1)
    cache_key = vec.tobytes()
    cached = _result_cache.get(cache_key)
    if cached is not None:
        return -cached.fitness

    genome = StrategyGenome.from_vector(vec)

    if wf_windows:
        result = evaluate_genome_walk_forward(
            genome,
            df,
            windows=wf_windows,
            capital=capital,
            position_size=position_size,
            aggregation=wf_aggregation,
            macro_df=macro_df, # Passa DataFrame de tendência macro
        )
    else:
        result = evaluate_genome(
            genome,
            df,
            capital,
            position_size,
            macro_df=macro_df, # Passa DataFrame de tendência macro
        )

    # --- Fitness Sharing (Local ao worker se workers > 1) ---
    vec_norm = _normalize_vec(vec)
    penalty = _sharing_penalty(vec_norm)
    if penalty > 0:
        shared_result = FitnessResult(
            genome_id=result.genome_id,
            fitness=round(result.fitness - penalty, 4),
            sharpe=result.sharpe,
            brier_score=result.brier_score,
            max_drawdown=result.max_drawdown,
            n_trades=result.n_trades,
            profit_factor=result.profit_factor,
            win_rate=result.win_rate,
            total_return_pct=result.total_return_pct,
            n_longs=result.n_longs,
            n_shorts=result.n_shorts,
        )
    else:
        shared_result = result

    # Atualiza arquivo local
    _update_archive(vec_norm, result.fitness)

    # Armazena no cache local
    _result_cache[cache_key] = result
    if len(_result_cache) > _CACHE_MAX:
        keys = list(_result_cache.keys())
        for k in keys[:_CACHE_MAX // 2]:
            _result_cache.pop(k, None)

    return -shared_result.fitness


def _de_callback(xk: np.ndarray, convergence: float = None) -> bool:
    """Callback em nivel de modulo (picklable). Usa _de_context."""
    ctx = _de_context.get("current") or {}
    status = ctx.get("status")
    generations = ctx.get("generations", 30)
    task_id = ctx.get("task_id", "")
    best_per_gen = ctx.get("best_per_gen")
    gen_counter = ctx.get("gen_counter", [0])

    gen = gen_counter[0]
    gen_counter[0] += 1

    # Busca resultado do cache (xk eh o melhor vetor da geracao, ja avaliado)
    cache_key = xk.tobytes()
    result = _result_cache.get(cache_key)

    if result is None:
        # Fallback: re-avalia se nao estiver no cache (raro, mas seguro)
        genome_fb = StrategyGenome.from_vector(xk, generation=gen)
        wf_windows = ctx.get("wf_windows")
        df_operacional = ctx.get("df")
        df_macro = ctx.get("macro_df") # Recupera do contexto MTF
        
        if wf_windows:
            result = evaluate_genome_walk_forward(
                genome_fb, df_operacional, windows=wf_windows,
                capital=ctx.get("capital", 1000.0),
                position_size=ctx.get("position_size", 100.0),
                aggregation=ctx.get("wf_aggregation", "mean"),
                macro_df=df_macro
            )
        else:
            result = evaluate_genome(
                genome_fb, df_operacional,
                ctx.get("capital", 1000.0),
                ctx.get("position_size", 100.0),
                macro_df=df_macro
            )

    genome = StrategyGenome.from_vector(xk, generation=gen)

    if status:
        status.generation = gen + 1
        status.best_fitness = max(status.best_fitness, result.fitness)

    gen_dict = {
        "genome_id": genome.genome_id,
        "generation": gen,
        "fitness": result.fitness,
        "sharpe": result.sharpe,
        "brier_score": result.brier_score,
        "max_drawdown": result.max_drawdown,
        "n_trades": result.n_trades,
        "n_longs": result.n_longs,
        "n_shorts": result.n_shorts,
        "profit_factor": result.profit_factor,
        "win_rate": result.win_rate,
        "genome": genome.to_dict(),
    }
    if best_per_gen is not None:
            best_per_gen.append(gen_dict)
            best_per_gen.sort(key=lambda x: x["fitness"], reverse=True)
            del best_per_gen[20:]
            
            if status and best_per_gen:
                status.population = best_per_gen[:10]
                status.avg_fitness = float(np.mean([g["fitness"] for g in status.population]))
        
            # --- NOVO: Checkpoint Progressivo ---
            # Salva o melhor desta geração no banco imediatamente
            db_fn = ctx.get("db_save_fn")
            if db_fn:
                # Usamos asyncio.run_coroutine_threadsafe se necessário, 
                # mas como db_fn costuma ser async, rodamos via loop.
                try:
                    loop = ctx.get("loop")
                    if loop:
                        best = best_per_gen[0]
                        loop.call_soon_threadsafe(
                            lambda: asyncio.create_task(db_fn(task_id, best["genome"], best))
                        )
                except Exception as e:
                    logger.error(f"[Checkpoint] Falha ao salvar: {e}")
        
            logger.info(
        
        f"[Evo {task_id[:8]}] Gen {gen+1}/{generations} "
        f"fitness={result.fitness:.4f} sharpe={result.sharpe:.3f} "
        f"trades={result.n_trades} (L:{result.n_longs}/S:{result.n_shorts}) "
        f"archive={len(_population_archive)}"
    )

    entry = _active_evolutions.get(task_id, {})
    if entry.get("cancelled"):
        return True
    return False


class EvoStatus:
    """Status em tempo real de uma evolucao."""

    def __init__(self):
        self.task_id: str = ""
        self.status: str = "pending"    # pending | running | done | error
        self.generation: int = 0
        self.total_generations: int = 0
        self.best_fitness: float = -999.0
        self.avg_fitness: float = 0.0
        self.population: list = []      # Top genomas (dicts)
        self.error: Optional[str] = None
        self.started_at: Optional[datetime] = None
        self.finished_at: Optional[datetime] = None


async def run_evolution(
    task_id: str,
    df_base_5m,                      # Agora esperamos a base 5m pura para fazer resample MTF
    symbol: str,
    timeframe: str = "15m",          # Ignorado no MTF real (usaremos 15m operacional)
    population_size: int = 20,
    generations: int = 30,
    capital: float = 1000.0,
    position_size: float = 100.0,
    max_workers: int = 2,
    db_save_fn: Optional[Callable] = None,
    wf_config: Optional[WalkForwardConfig] = None,
) -> None:
    """
    Roda evolucao Multi-Timeframe (MTF) em background.
    """
    # --- Trava de Segurança: Mata evoluções anteriores para o mesmo símbolo ---
    for tid, entry in list(_active_evolutions.items()):
        status_obj = entry.get("status")
        if status_obj and status_obj.status == "running":
            # Se for o mesmo símbolo ou se quisermos apenas uma evolução global por vez
            logger.warning(f"[Evo] Cancelando tarefa anterior {tid} para iniciar {task_id}")
            cancel_evolution(tid)
            await asyncio.sleep(1) # Tempo para limpeza de memória

    from backend.core.data.central import TIMEFRAME_MINUTES
    
    status = EvoStatus()
    status.task_id = task_id
    status.status = "running"
    status.total_generations = generations
    status.started_at = datetime.now(timezone.utc)
    _active_evolutions[task_id] = {
        "status": status,
        "best_genomes": [],
        "cancelled": False,
    }

    if df_base_5m is None or df_base_5m.empty:
        status.status = "error"
        status.error = "DataFrame de base 5m vazio. Sincronize o ativo primeiro."
        status.finished_at = datetime.now(timezone.utc)
        return

    logger.info(
        f"[Evo {task_id[:8]}] Iniciando MTF (15m+4h): {symbol} "
        f"pop={population_size} gen={generations} candles_base={len(df_base_5m)}"
    )

    try:
        # --- Geração de DataFrames MTF ---
        # 1. Operacional (15m)
        df_15m = df_base_5m.resample("15min").agg({
            "timestamp": "first", "open": "first", "high": "max",
            "low": "min", "close": "last", "volume": "sum"
        }).dropna()
        
        # 2. Macro (4h)
        df_4h = df_base_5m.resample("240min").agg({
            "timestamp": "first", "open": "first", "high": "max",
            "low": "min", "close": "last", "volume": "sum"
        }).dropna()

        loop = asyncio.get_event_loop()
        best_per_gen: list = []
        gen_counter = [0]

        def _run_de():
            """Roda o Differential Evolution em thread separada."""
            from scipy.optimize import differential_evolution

            bounds = StrategyGenome.bounds()
            n_params = len(bounds)
            popsize = max(1, round(population_size / n_params))

            # Limpa cache e arquivo de populacao para este run
            global _bounds_ranges
            _result_cache.clear()
            _population_archive.clear()
            _bounds_ranges = None 

            seed = int(time.time() * 1000) % (2**31)

            # Walk-forward: gera janelas baseadas no DF operacional (15m)
            wf_windows = None
            wf_aggregation = "mean"
            if wf_config and wf_config.n_windows > 1:
                wf_windows = generate_walk_forward_windows(len(df_15m), wf_config)
                wf_aggregation = wf_config.aggregation

            # Contexto para _de_objective e _de_callback
            _de_context["current"] = {
                "df": df_15m,
                "macro_df": df_4h,
                "capital": capital,
                "position_size": position_size,
                "status": status,
                "task_id": task_id,
                "generations": generations,
                "best_per_gen": best_per_gen,
                "gen_counter": gen_counter,
                "wf_windows": wf_windows,
                "wf_aggregation": wf_aggregation,
                "db_save_fn": db_save_fn,
                "loop": loop,
            }
            try:
                result_de = differential_evolution(
                    _de_objective,
                    bounds,
                    args=(df_15m, df_4h, capital, position_size, wf_windows, wf_aggregation),
                    maxiter=generations,
                    popsize=popsize,
                    seed=seed,
                    callback=_de_callback,
                    workers=-1,
                    polish=False,
                    tol=0.0,
                    mutation=(0.7, 1.5),
                    recombination=0.9,
                    strategy="randtobest1bin",
                    updating="deferred",
                )
            finally:
                _de_context.pop("current", None)
                _result_cache.clear()
                _population_archive.clear()

            return best_per_gen, result_de

        best_per_gen, result_de = await loop.run_in_executor(
            ThreadPoolExecutor(max_workers=1, thread_name_prefix="evo"), _run_de
        )

        entry = _active_evolutions.get(task_id, {})
        entry["best_genomes"] = best_per_gen

        # Atualiza status final
        status.status = "done"
        status.population = best_per_gen[:10]
        if status.population:
            status.best_fitness = status.population[0]["fitness"]
            status.avg_fitness = float(
                np.mean([g["fitness"] for g in status.population])
            )
        status.finished_at = datetime.now(timezone.utc)

        # Persistencia via callback
        if db_save_fn:
            for item in best_per_gen[:10]:
                try:
                    await db_save_fn(task_id, item["genome"], item)
                except Exception as e:
                    logger.error(f"[Evo {task_id[:8]}] Erro ao salvar genoma: {e}")

        logger.info(
            f"[Evo {task_id[:8]}] Concluido! "
            f"Melhor fitness={status.best_fitness:.4f}"
        )

    except Exception as e:
        logger.error(f"[Evo {task_id[:8]}] Erro fatal: {e}", exc_info=True)
        status.status = "error"
        status.error = str(e)
        status.finished_at = datetime.now(timezone.utc)


def get_evolution_status(task_id: str) -> Optional[EvoStatus]:
    """Retorna status em tempo real de uma evolucao."""
    entry = _active_evolutions.get(task_id)
    if not entry:
        return None
    return entry["status"]


def get_best_genomes(task_id: str, top_n: int = 10) -> list:
    """Retorna os melhores genomas de uma evolucao (top N por fitness)."""
    entry = _active_evolutions.get(task_id, {})
    status = entry.get("status")
    if not status:
        return []
    return (status.population or [])[:top_n]


def cancel_evolution(task_id: str) -> bool:
    """Cancela uma evolucao em andamento (flag para o callback do DE)."""
    entry = _active_evolutions.get(task_id)
    if not entry:
        return False
    entry["cancelled"] = True
    return True


def list_active_evolutions() -> list:
    """Lista IDs de evolucoes com status 'running'."""
    return [
        tid for tid, entry in _active_evolutions.items()
        if entry.get("status") and entry["status"].status == "running"
    ]
