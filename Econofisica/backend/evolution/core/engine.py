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
import heapq
import logging
import os
import threading
import uuid
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Optional, Callable, Dict

import numpy as np

from backend.evolution.core.genome import StrategyGenome, GENOME_BOUNDS, GENOME_KEYS
from backend.evolution.fitness import (
    evaluate_genome, evaluate_genome_walk_forward, evaluate_genome_cpcv, FitnessResult,
)
from backend.evolution.validation.walk_forward import (
    WalkForwardConfig, generate_walk_forward_windows, generate_cpcv_paths,
)

logger = logging.getLogger(__name__)

# Estado global de evolucoes (em memoria)
_active_evolutions: dict = {}  # task_id -> {status, best_genomes, cancelled}
_MAX_COMPLETED_EVOLUTIONS = 20  # Limite de evoluções concluídas mantidas em memória

# Contexto para DE (preenchido antes de cada run; funcoes em modulo usam isso)
# Usa threading.local() para isolar contexto por thread (portfolio roda 4+ moedas concorrentes)
_de_context = threading.local()
_best_per_gen_lock = threading.Lock()  # V1 fix: thread-safe best_per_gen access

# Cache de resultados: evita re-avaliar o mesmo vetor no callback
# Chave: bytes do vetor numpy (tobytes()); Valor: FitnessResult
_result_cache: dict = {}
_CACHE_MAX = 2000  # Limita consumo de memoria
_cache_lock = threading.Lock()  # Thread safety para workers > 1

# Physics cache agora é per-task (passado via ctx["_physics_cache"]).
# Pre-computado antes do DE em _run_de() para eliminar lazy overhead.
# Removido: _global_physics_cache (causava contaminação cross-symbol em evolução paralela)

# --- Fitness Sharing & Behavioral Diversity ---
#
# Diversidade reescrita em 2026-05-08:
#  - antes: archive guardava (fitness, vec_norm). penalty so via distancia parametrica.
#    Resultado pratico: para 41-dim, radius 0.20 deixava o DE convergir e top-K
#    saia 100% duplicado (mesmo vetor salvo 1x por geracao em best_per_gen).
#  - agora: archive guarda (fitness, counter, vec_norm, equity_fingerprint).
#    Penalty combina distancia parametrica + similaridade comportamental
#    (equity-curve fingerprint via 32-bin sign pattern). Top-K e selecionado
#    por dedup vetorial + hamming-distancia de fingerprint.
#
# Tunings (foram aumentados apos diagnostico do colapso):
#   _SHARING_RADIUS:      0.20 -> 0.30  (mais penalizacao em 41-dim)
#   _SHARING_PENALTY:     0.08 -> 0.12  (forca maior contra colapso)
#   _BEHAVIOR_THRESHOLD:  novo, 0.15  (hamming-dist minimo p/ admitir no top-K)
_population_archive: list = []  # heap de (fitness, counter, vec_norm, fingerprint)
_archive_counter: int = 0       # tiebreaker para heapq (evita comparar np.arrays)
_ARCHIVE_MAX = 50               # Tamanho maximo do arquivo
_SHARING_RADIUS = 0.30           # Distancia normalizada abaixo da qual penaliza
_SHARING_PENALTY = 0.12          # Penalidade maxima por proximidade
_SHARING_FITNESS_THRESHOLD = 0.0 # So arquiva genomas com fitness acima disto
_BEHAVIOR_FINGERPRINT_BINS = 32  # Numero de bins de equity-curve para fingerprint
_BEHAVIOR_THRESHOLD = 0.15       # Hamming-dist minimo p/ admitir no top-K diverso

# Bounds ranges para normalizacao (precomputado), indexado por n_dims.
# Fase 0: o DE do genoma v3 normaliza vetores de 8; os caminhos de
# diversidade/top-K normalizam vetores de 44 montados do dict do genoma.
_bounds_by_len: dict = {}
_bounds_ranges: Optional[np.ndarray] = None


def _init_bounds_ranges(keys: Optional[list] = None):
    """
    Pre-computa (mins, ranges) para normalizacao, indexado por DIMENSAO.

    Fase 0 2026-09-29: antes era um unico global montado sobre GENOME_KEYS (44).
    O genoma v3 busca 8 dimensoes, e `_normalize_vec` estourava com
    `operands could not be broadcast together with shapes (8,) (44,)`. A
    excecao acontecia DENTRO de um worker do ThreadPoolExecutor e o scipy a
    reembalava como "The map-like callable must be of the form f(func,
    iterable)..." — mensagem que esconde por completo a causa real.

    Indexar por dimensao resolve o conflito de forma estavel: o DE normaliza
    vetores de 8, enquanto os caminhos de diversidade/top-K normalizam vetores
    de 44 montados do dict do genoma. Ambos coexistem.
    """
    global _bounds_ranges
    ks = list(keys) if keys else list(GENOME_KEYS)
    for key_set in ({len(ks): ks}, {len(GENOME_KEYS): list(GENOME_KEYS)}):
        for n, kl in key_set.items():
            mins = np.array([GENOME_BOUNDS[k][0] for k in kl], dtype=float)
            maxs = np.array([GENOME_BOUNDS[k][1] for k in kl], dtype=float)
            _bounds_by_len[n] = np.stack([mins, maxs - mins])
    # Compat: _bounds_ranges continua apontando para o conjunto em busca.
    _bounds_ranges = _bounds_by_len[len(ks)]


def _normalize_vec(vec: np.ndarray) -> np.ndarray:
    """Normaliza vetor para [0, 1] usando os bounds da dimensao correspondente."""
    vec = np.asarray(vec, dtype=float)
    br = _bounds_by_len.get(len(vec))
    if br is None:
        if len(vec) == len(GENOME_KEYS):
            _init_bounds_ranges(GENOME_KEYS)
            br = _bounds_by_len.get(len(vec))
        if br is None:
            # Dimensao desconhecida: devolve como esta em vez de estourar dentro
            # de um worker (onde a excecao vira uma mensagem ilegivel do scipy).
            return vec
    mins, ranges = br[0], br[1]
    ranges = np.where(ranges < 1e-10, 1.0, ranges)
    return (vec - mins) / ranges


def _equity_fingerprint(equity_curve: Optional[list], n_bins: int = _BEHAVIOR_FINGERPRINT_BINS) -> bytes:
    """Comprime equity curve para sign-pattern de N bins.

    Dois genomas com fingerprints identicos tiveram a mesma sequencia de
    movimentos macro (subiu/caiu por bin). Hamming distance entre fingerprints
    aproxima similaridade comportamental sem armazenar a curva inteira.
    """
    if not equity_curve or len(equity_curve) < 2:
        return b""
    eq = np.asarray(equity_curve, dtype=np.float64)
    returns = np.diff(eq) / np.maximum(np.abs(eq[:-1]), 1e-10)
    if len(returns) < n_bins:
        # series curta: usa sinais individuais (padded com 0)
        signs = (returns > 0).astype(np.uint8)
        out = np.zeros(n_bins, dtype=np.uint8)
        out[: len(signs)] = signs
        return bytes(out)
    chunks = np.array_split(returns, n_bins)
    signs = np.array([1 if c.mean() > 0 else 0 for c in chunks], dtype=np.uint8)
    return bytes(signs)


def _behavioral_distance(fp1: bytes, fp2: bytes) -> float:
    """Hamming distance normalizada [0, 1]. 0 = identico, 1 = oposto."""
    if not fp1 or not fp2 or len(fp1) != len(fp2):
        return 1.0
    diff = sum(1 for a, b in zip(fp1, fp2) if a != b)
    return diff / len(fp1)


def _sharing_penalty(vec_norm: np.ndarray, archive: list = None,
                     fingerprint: Optional[bytes] = None) -> float:
    """
    Calcula penalidade de fitness sharing combinando proximidade parametrica
    e similaridade comportamental.

    Penalidade dispara quando:
      (a) vetor parametrico esta dentro do radius normalizado, OU
      (b) fingerprint comportamental e quase identico (>0.85 similar).

    Reescrita 2026-05-08: antes so olhava distancia parametrica, agora
    tambem combate colapso comportamental (mesmo trade pattern com vetores
    levemente diferentes).
    """
    if archive is None:
        archive = _population_archive
    with _cache_lock:
        archive_snapshot = list(archive)

    if not archive_snapshot:
        return 0.0

    max_penalty = 0.0
    for entry in archive_snapshot:
        # back-compat: archive entries old format era (fit, cnt, vec). Nova: +fp
        if len(entry) >= 4:
            arch_fitness, _cnt, arch_vec, arch_fp = entry[0], entry[1], entry[2], entry[3]
        else:
            arch_fitness, _cnt, arch_vec = entry[0], entry[1], entry[2]
            arch_fp = b""

        # Distancia parametrica
        dist = float(np.linalg.norm(vec_norm - arch_vec))
        n = len(vec_norm)
        dist_norm = dist / np.sqrt(n)

        param_penalty = 0.0
        if dist_norm < _SHARING_RADIUS:
            proximity = 1.0 - (dist_norm / _SHARING_RADIUS)
            param_penalty = _SHARING_PENALTY * proximity * max(0.0, arch_fitness + 1.0)

        # Similaridade comportamental (apenas se ambos tem fingerprint)
        behavior_penalty = 0.0
        if fingerprint and arch_fp:
            beh_dist = _behavioral_distance(fingerprint, arch_fp)
            if beh_dist < _BEHAVIOR_THRESHOLD:
                proximity_b = 1.0 - (beh_dist / _BEHAVIOR_THRESHOLD)
                behavior_penalty = _SHARING_PENALTY * proximity_b * max(0.0, arch_fitness + 1.0)

        max_penalty = max(max_penalty, param_penalty, behavior_penalty)

    return max_penalty


def _update_archive(vec_norm: np.ndarray, fitness: float, archive: list = None,
                    fingerprint: Optional[bytes] = None):
    """Adiciona ao arquivo de populacao usando min-heap (O(log N)).

    Cada entry agora carrega `fingerprint` (equity curve digest) para que
    `_sharing_penalty` possa detectar colapso comportamental.
    """
    global _archive_counter
    if fitness < _SHARING_FITNESS_THRESHOLD:
        return
    if archive is None:
        archive = _population_archive

    with _cache_lock:
        _archive_counter += 1
        entry = (fitness, _archive_counter, vec_norm.copy(), fingerprint or b"")
        if len(archive) < _ARCHIVE_MAX:
            heapq.heappush(archive, entry)
        elif fitness > archive[0][0]:
            heapq.heapreplace(archive, entry)


# ── Top-K diverse selection helpers ───────────────────────────────────────
def _vectors_close(v1: np.ndarray, v2: np.ndarray, rtol: float = 1e-6) -> bool:
    """True if two genome vectors are essentially identical (post-DE convergence)."""
    return bool(np.allclose(v1, v2, rtol=rtol, atol=1e-9))


def _select_diverse_top_k(candidates: list, k: int = 10,
                          beh_threshold: float = _BEHAVIOR_THRESHOLD) -> list:
    """Seleciona K genomas diversos da lista de candidatos.

    Estrategia:
      1. Sempre admite o melhor (rank 0)
      2. Para cada proximo candidato, admite SE:
         (a) vetor parametrico difere (np.allclose check), E
         (b) fingerprint comportamental e suficientemente distinto
             (hamming distance > beh_threshold), OU
         (c) o pool de aceitos ainda nao tem fingerprint para comparar.
      3. Se nao consegue preencher K com diversidade, completa por fitness.

    `candidates` e lista de dicts contendo `genome` (dict) e
    optional `equity_fingerprint` (bytes). Retorna ate K dicts.
    """
    if not candidates:
        return []
    sorted_pool = sorted(candidates, key=lambda x: x.get("fitness", -999), reverse=True)
    accepted: list = [sorted_pool[0]]
    accepted_vecs: list = []
    accepted_fps: list = []

    # extrai vetor e fingerprint do melhor
    try:
        v0 = np.array(
            [sorted_pool[0]["genome"][key] for key in GENOME_KEYS],
            dtype=np.float64,
        )
        accepted_vecs.append(v0)
    except (KeyError, TypeError):
        accepted_vecs.append(None)
    accepted_fps.append(sorted_pool[0].get("equity_fingerprint", b""))

    for cand in sorted_pool[1:]:
        if len(accepted) >= k:
            break
        try:
            cv = np.array(
                [cand["genome"][key] for key in GENOME_KEYS],
                dtype=np.float64,
            )
        except (KeyError, TypeError):
            cv = None
        cfp = cand.get("equity_fingerprint", b"")

        # Skip se vetor identico a algum aceito
        is_dup_vec = False
        if cv is not None:
            for av in accepted_vecs:
                if av is not None and _vectors_close(cv, av):
                    is_dup_vec = True
                    break
        if is_dup_vec:
            continue

        # Skip se comportamento quase identico (e ambos tem fp)
        if cfp:
            too_similar = any(
                afp and _behavioral_distance(cfp, afp) < beh_threshold
                for afp in accepted_fps
            )
            if too_similar:
                continue

        accepted.append(cand)
        accepted_vecs.append(cv)
        accepted_fps.append(cfp)

    # Se nao chegou a K com filtros, completa por fitness (relaxando filtros)
    if len(accepted) < k:
        already_ids = {id(c) for c in accepted}
        for cand in sorted_pool:
            if len(accepted) >= k:
                break
            if id(cand) in already_ids:
                continue
            # Aceita mesmo similar — apenas dedup VECTOR estrito
            try:
                cv = np.array(
                    [cand["genome"][key] for key in GENOME_KEYS],
                    dtype=np.float64,
                )
            except (KeyError, TypeError):
                cv = None
            if cv is not None and any(
                av is not None and _vectors_close(cv, av) for av in accepted_vecs
            ):
                continue
            accepted.append(cand)
            accepted_vecs.append(cv)
            accepted_fps.append(cand.get("equity_fingerprint", b""))

    return accepted[:k]


def _de_objective(vec: np.ndarray, df, macro_df, capital, position_size, wf_windows, wf_aggregation, ctx=None) -> float:
    """Funcao objetivo. Recebe contexto via args (compativel com threads paralelas)."""
    # Per-task caches (via ctx direto ou fallback thread-local para compatibilidade)
    if ctx is None:
        ctx = getattr(_de_context, "current", None) or {}
    result_cache = ctx.get("_result_cache", _result_cache)
    pop_archive = ctx.get("_archive", _population_archive)

    # Verifica cache antes de re-avaliar
    cache_key = vec.tobytes()
    with _cache_lock:
        cached = result_cache.get(cache_key)
    if cached is not None:
        return -cached.fitness

    genome = StrategyGenome.from_vector(
        vec, keys=ctx.get("evolvable_keys"), frozen=ctx.get("frozen_params")
    )

    # Simplification mode: override locked params after construction.
    # Scipy DE still explores all dimensions, but the trades/scorer use fixed values.
    lock_params = ctx.get("lock_params")
    if lock_params:
        for k, v in lock_params.items():
            if hasattr(genome, k):
                setattr(genome, k, float(v))

    # LPPLS bubble context (from pre-flight analysis) + OI aligned
    bubble_ctx = ctx.get("bubble_context")
    oi_data = ctx.get("oi_aligned")
    physics_cache = ctx.get("_physics_cache")
    tf = ctx.get("timeframe", "15m")  # MED-09: propaga TF para Yang-Zhang

    # CPCV paths (se disponível, usa CPCV em vez de walk-forward)
    cpcv_paths = ctx.get("cpcv_paths")

    # 2-Phase fitness: Phase 1 (explore) usa split simples 70/30 (~3-5x mais rapido)
    # Phase 2 (refine) usa walk-forward completo (mais preciso, evita overfitting)
    gen = ctx.get("gen_counter", [0])[0] if ctx else 0
    gen_switch = ctx.get("gen_switch", 0) if ctx else 0
    in_explore_phase = (gen < gen_switch) and (wf_windows is not None or cpcv_paths is not None)

    if in_explore_phase:
        # Phase 1: split simples 70/30 (rapido, boa exploracao)
        result = evaluate_genome(
            genome, df, capital, position_size,
            macro_df=macro_df, bubble_context=bubble_ctx,
            oi_aligned=oi_data, global_physics_cache=physics_cache,
            timeframe=tf,
            train_split=ctx.get("train_split", 0.70) if ctx else 0.70,
            # n_trials via ctx (arg explicito): o thread-local _de_context nao
            # existe nos workers do ThreadPoolExecutor, e por isso a correcao de
            # multiple testing do DSR nunca se aplicava.
            n_trials_explicit=max(1, int(ctx.get("_n_evals", 1))) if ctx else 1,
        )
    elif cpcv_paths:
        result = evaluate_genome_cpcv(
            genome, df,
            cpcv_paths=cpcv_paths,
            capital=capital,
            position_size=position_size,
            macro_df=macro_df,
            bubble_context=bubble_ctx,
            oi_aligned=oi_data,
            global_physics_cache=physics_cache,
            timeframe=tf,
            dfs_by_tf=ctx.get("dfs_by_tf"),
            native_tf=ctx.get("native_tf", "15"),
        )
    elif wf_windows:
        result = evaluate_genome_walk_forward(
            genome,
            df,
            windows=wf_windows,
            capital=capital,
            position_size=position_size,
            aggregation=wf_aggregation,
            macro_df=macro_df,
            bubble_context=bubble_ctx,
            oi_aligned=oi_data,
            global_physics_cache=physics_cache,
            timeframe=tf,
            dfs_by_tf=ctx.get("dfs_by_tf"),
            native_tf=ctx.get("native_tf", "15"),
        )
    else:
        result = evaluate_genome(
            genome,
            df,
            capital,
            position_size,
            macro_df=macro_df,
            bubble_context=bubble_ctx,
            oi_aligned=oi_data,
            global_physics_cache=physics_cache,
            timeframe=tf,
            dfs_by_tf=ctx.get("dfs_by_tf"),
            native_tf=ctx.get("native_tf", "15"),
            train_split=ctx.get("train_split", 0.70) if ctx else 0.70,
            # n_trials via ctx (arg explicito): o thread-local _de_context nao
            # existe nos workers do ThreadPoolExecutor, e por isso a correcao de
            # multiple testing do DSR nunca se aplicava.
            n_trials_explicit=max(1, int(ctx.get("_n_evals", 1))) if ctx else 1,
        )

    # --- Fitness Sharing + Behavioral Diversity (2026-05-08 rewrite) ---
    vec_norm = _normalize_vec(vec)
    # Fingerprint sempre populado em FitnessResult.equity_fingerprint (32 bytes).
    # Fallback para `_equity_fingerprint(equity_curve)` quando rodando com
    # versoes antigas da fitness que ainda nao populam o campo.
    fingerprint = getattr(result, "equity_fingerprint", b"") or _equity_fingerprint(
        getattr(result, "equity_curve", None)
    )
    penalty = _sharing_penalty(vec_norm, pop_archive, fingerprint=fingerprint)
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

    # Atualiza arquivo local com fingerprint comportamental
    _update_archive(vec_norm, result.fitness, pop_archive, fingerprint=fingerprint)

    # Incrementa contador de avaliações para DSR
    if ctx:
        ctx["_n_evals"] = ctx.get("_n_evals", 0) + 1

    # Armazena no cache com lock para thread safety
    with _cache_lock:
        result_cache[cache_key] = result
        if len(result_cache) > _CACHE_MAX:
            keys = list(result_cache.keys())
            for k in keys[:_CACHE_MAX // 2]:
                result_cache.pop(k, None)

    return -shared_result.fitness


def _de_callback(xk: np.ndarray, convergence: float = None) -> bool:
    """Callback em nivel de modulo (picklable). Usa _de_context (thread-local)."""
    ctx = getattr(_de_context, "current", None) or {}
    status = ctx.get("status")
    generations = ctx.get("generations", 30)
    task_id = ctx.get("task_id", "")
    best_per_gen = ctx.get("best_per_gen")
    gen_counter = ctx.get("gen_counter", [0])

    gen = gen_counter[0]
    gen_counter[0] += 1

    # Phase switch now handled by two separate DE runs in _run_de()
    # (no need to clear cache here — each DE starts fresh)

    # ── Stagnation detection: archive trim quando fitness para de melhorar ──
    _STAGNATION_GENS = 8
    if best_per_gen and len(best_per_gen) >= 1:
        current_best = best_per_gen[0]["fitness"]
        stagnation_state = ctx.get("_stagnation_counter")
        if stagnation_state is None:
            stagnation_state = [0, -999.0]
            ctx["_stagnation_counter"] = stagnation_state
        if abs(current_best - stagnation_state[1]) < 1e-4:
            stagnation_state[0] += 1
        else:
            stagnation_state[0] = 0
            stagnation_state[1] = current_best
        if stagnation_state[0] >= _STAGNATION_GENS:
            pop_archive = ctx.get("_archive", [])
            old_size = len(pop_archive)
            with _cache_lock:
                pop_archive.sort(reverse=True)
                del pop_archive[10:]
                heapq.heapify(pop_archive)
            stagnation_state[0] = 0
            logger.info(
                f"[{task_id[:8]}] Stagnation restart at gen {gen+1}: "
                f"archive trimmed {old_size}->{len(pop_archive)}, "
                f"best={current_best:.4f} unchanged for {_STAGNATION_GENS} gens"
            )

    # Busca resultado do cache per-task (xk eh o melhor vetor da geracao, ja avaliado)
    cache_key = xk.tobytes()
    task_cache = ctx.get("_result_cache", _result_cache)
    result = task_cache.get(cache_key)

    if result is None:
        # Fallback: re-avalia se nao estiver no cache (raro, mas seguro)
        genome_fb = StrategyGenome.from_vector(
            xk, generation=gen,
            keys=ctx.get("evolvable_keys"), frozen=ctx.get("frozen_params"),
        )
        wf_windows = ctx.get("wf_windows")
        df_operacional = ctx.get("df")
        df_macro = ctx.get("macro_df") # Recupera do contexto MTF
        oi_data_fb = ctx.get("oi_aligned")
        physics_cache_fb = ctx.get("_physics_cache")

        if wf_windows:
            result = evaluate_genome_walk_forward(
                genome_fb, df_operacional, windows=wf_windows,
                capital=ctx.get("capital", 1000.0),
                position_size=ctx.get("position_size", 100.0),
                aggregation=ctx.get("wf_aggregation", "mean"),
                macro_df=df_macro,
                oi_aligned=oi_data_fb,
                global_physics_cache=physics_cache_fb,
            )
        else:
            result = evaluate_genome(
                genome_fb, df_operacional,
                ctx.get("capital", 1000.0),
                ctx.get("position_size", 100.0),
                macro_df=df_macro,
                oi_aligned=oi_data_fb,
                global_physics_cache=physics_cache_fb,
            )

    genome = StrategyGenome.from_vector(
        xk, generation=gen,
        keys=ctx.get("evolvable_keys"), frozen=ctx.get("frozen_params"),
    )

    if status:
        status.generation = gen + 1
        # best_fitness pode estar None na primeira avaliação — ver EvoStatus docstring (Bug B2)
        if status.best_fitness is None or result.fitness > status.best_fitness:
            status.best_fitness = result.fitness

    _fp = getattr(result, "equity_fingerprint", b"") or _equity_fingerprint(
        getattr(result, "equity_curve", None)
    )
    gen_dict = {
        "genome_id": genome.genome_id,
        "generation": gen,
        "fitness": result.fitness,
        "sharpe": result.sharpe,
        "sortino": result.sortino,
        "dsr": result.dsr,
        "brier_score": result.brier_score,
        "max_drawdown": result.max_drawdown,
        "n_trades": result.n_trades,
        "n_longs": result.n_longs,
        "n_shorts": result.n_shorts,
        "profit_factor": result.profit_factor,
        "win_rate": result.win_rate,
        "total_pnl_pct": result.total_return_pct,
        "genome": genome.to_dict(),
        # Behavioral fingerprint para top-K diverso (2026-05-08).
        # Sempre populado em FitnessResult; fallback para equity_curve compat.
        "equity_fingerprint": _fp,
        # Fase 0 item 10b: hex serializavel. Antes o JSON gravava str(bytes),
        # que virava a string literal "b''" — inutil e indistinguivel de vazio.
        "equity_fingerprint_hex": _fp.hex() if _fp else "",
    }
    if best_per_gen is not None:
            # V1 fix: thread-safe access to best_per_gen
            # 2026-05-08: dedup vetorial — sem isso, pop convergida adicionava
            # o mesmo genoma a cada gen, fazendo top-K=100% duplicatas.
            with _best_per_gen_lock:
                new_vec = np.array(
                    [genome.to_dict().get(k, 0.0) for k in GENOME_KEYS],
                    dtype=np.float64,
                )
                # Procura entry com vetor identico
                replaced = False
                for idx, existing in enumerate(best_per_gen):
                    try:
                        ex_vec = np.array(
                            [existing["genome"].get(k, 0.0) for k in GENOME_KEYS],
                            dtype=np.float64,
                        )
                    except (KeyError, TypeError):
                        continue
                    if _vectors_close(new_vec, ex_vec):
                        # Mesmo vetor: mantém o de maior fitness
                        if gen_dict["fitness"] > existing["fitness"]:
                            best_per_gen[idx] = gen_dict
                        replaced = True
                        break
                if not replaced:
                    best_per_gen.append(gen_dict)
                best_per_gen.sort(key=lambda x: x["fitness"], reverse=True)
                del best_per_gen[20:]

                if status and best_per_gen:
                    status.population = best_per_gen[:10]
                    status.avg_fitness = float(np.mean([g["fitness"] for g in status.population]))

                # --- Checkpoint Progressivo ---
                db_fn = ctx.get("db_save_fn")
                if db_fn:
                    # V2 fix: use run_coroutine_threadsafe instead of call_soon_threadsafe+create_task
                    try:
                        loop = ctx.get("loop")
                        if loop:
                            best = best_per_gen[0]
                            gd = dict(best["genome"])
                            gd["_evolved_symbol"] = ctx.get("symbol", "")
                            future = asyncio.run_coroutine_threadsafe(
                                db_fn(task_id, gd, best), loop
                            )
                            try:
                                future.result(timeout=5.0)
                            except Exception as e:
                                logger.warning(f"[Checkpoint] Save failed: {e}")
                    except Exception as e:
                        logger.error(f"[Checkpoint] Falha ao salvar: {e}")
        
            # Cache stats (2026-05-14): visibility into the shared feature cache.
            # Breakdown by key type so we can verify the new Lyapunov/Ising/Hurst
            # caches are actually populating across generations.
            _pcache = ctx.get("_physics_cache") or {}
            _n_base = sum(1 for k in _pcache.keys() if isinstance(k, int))
            _n_ly = sum(1 for k in _pcache.keys() if isinstance(k, tuple) and k[0] == "ly")
            _n_is = sum(1 for k in _pcache.keys() if isinstance(k, tuple) and k[0] == "is")
            _n_ms = sum(1 for k in _pcache.keys() if isinstance(k, tuple) and k[0] == "ms")
            _n_hurst = sum(1 for k in _pcache.keys() if isinstance(k, tuple) and k[0] == "hurst")
            _n_mc = sum(1 for k in _pcache.keys() if isinstance(k, tuple) and k[0] == "mc")

            logger.info(

        f"[Evo {task_id[:8]}] Gen {gen+1}/{generations} "
        f"fitness={result.fitness:.4f} sharpe={result.sharpe:.3f} "
        f"trades={result.n_trades} (L:{result.n_longs}/S:{result.n_shorts}) "
        f"archive={len(ctx.get('_archive', _population_archive))} "
        f"cache(base={_n_base} ly={_n_ly} is={_n_is} ms={_n_ms} hurst={_n_hurst} mc={_n_mc})"
    )

    # ── P7: Early stopping por DSR (Ernie Chan: anti-snooping) ────────────
    # Se após 20 gerações nenhum genoma no top-10 tem DSR >= 0.5,
    # a evolução provavelmente não tem edge real. Cancelar cedo economiza ~80% do tempo.
    _EARLY_STOP_GEN = 20
    _EARLY_STOP_DSR_MIN = 0.5
    if gen >= _EARLY_STOP_GEN and best_per_gen:
        any_good_dsr = any(
            g.get("dsr", 0.0) >= _EARLY_STOP_DSR_MIN
            for g in best_per_gen[:10]
        )
        if not any_good_dsr:
            best_dsr = max(g.get("dsr", 0.0) for g in best_per_gen[:10])
            logger.warning(
                f"[{task_id[:8]}] Early stop: gen={gen+1}, "
                f"melhor DSR={best_dsr:.3f} < {_EARLY_STOP_DSR_MIN}. "
                f"Evolucao provavelmente nao tem edge real."
            )
            if status:
                status.error = f"Early stop: DSR < {_EARLY_STOP_DSR_MIN} apos {gen+1} geracoes"
                status.early_stopped = True
            return True

    entry = _active_evolutions.get(task_id, {})
    if entry.get("cancelled"):
        return True
    return False


class EvoStatus:
    """Status em tempo real de uma evolucao.

    best_fitness inicia como None — significa "Gen 0 ainda avaliando a pop inicial".
    Muda para float assim que o primeiro genoma é avaliado. Consumidores devem
    tratar None como "ainda não avaliado" (não como falha). Antes deste fix
    (2026-05-20) usávamos -999.0, que era mal interpretado por monitores humanos
    como falha — humano matava o processo achando que travou. Ver Bug B2 em
    docs/RELATORIO_NOITE_20260520.md.
    """

    def __init__(self):
        self.task_id: str = ""
        self.status: str = "pending"    # pending | running | done | error
        self.generation: int = 0
        self.total_generations: int = 0
        self.best_fitness: Optional[float] = None
        self.avg_fitness: float = 0.0
        self.population: list = []      # Top genomas (dicts)
        self.error: Optional[str] = None
        self.early_stopped: bool = False  # True se parado por DSR baixo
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
    lock_params: Optional[Dict[str, float]] = None,
    evolvable_keys: Optional[list] = None,
    frozen_params: Optional[Dict[str, float]] = None,
    train_split: float = 0.70,
) -> None:
    """
    Roda evolucao Multi-Timeframe (MTF) em background.
    """
    # --- Limpeza de evoluções antigas para evitar memory leak ---
    _cleanup_completed_evolutions()

    # --- Trava de Segurança: Mata evoluções anteriores para o MESMO símbolo ---
    for tid, entry in list(_active_evolutions.items()):
        status_obj = entry.get("status")
        if status_obj and status_obj.status == "running" and getattr(status_obj, "symbol", None) == symbol:
            logger.warning(f"[Evo] Cancelando tarefa anterior {tid} ({symbol}) para iniciar {task_id}")
            cancel_evolution(tid)
            await asyncio.sleep(0.5)

    from backend.core.data.central import TIMEFRAME_MINUTES
    
    status = EvoStatus()
    status.task_id = task_id
    status.symbol = symbol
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
        df_15m_raw = df_base_5m.resample("15min").agg({
            "timestamp": "first", "open": "first", "high": "max",
            "low": "min", "close": "last", "volume": "sum"
        })
        n_nan_15m = int(df_15m_raw.isna().any(axis=1).sum())
        df_15m = df_15m_raw.dropna()
        if n_nan_15m > 0:
            logger.warning(
                f"[Evo {task_id[:8]}] Resample 15m: {n_nan_15m} candles removidos "
                f"por NaN (gaps na base 5m). {len(df_15m)} candles restantes."
            )

        # 2. Macro (4h)
        df_4h_raw = df_base_5m.resample("240min").agg({
            "timestamp": "first", "open": "first", "high": "max",
            "low": "min", "close": "last", "volume": "sum"
        })
        n_nan_4h = int(df_4h_raw.isna().any(axis=1).sum())
        df_4h = df_4h_raw.dropna()

        # 3. Pré-resample para 1h (genome timeframe_idx=2 → "60") — 2026-05-15
        df_1h_raw = df_base_5m.resample("60min").agg({
            "timestamp": "first", "open": "first", "high": "max",
            "low": "min", "close": "last", "volume": "sum"
        })
        df_1h = df_1h_raw.dropna()
        # Dict de dfs por TF para o gene timeframe_idx escolher na fitness.
        dfs_by_tf = {
            "5": df_base_5m.dropna(),
            "15": df_15m,
            "60": df_1h,
            "240": df_4h,
        }
        logger.info(
            f"[Evo {task_id[:8]}] dfs_by_tf prepared: "
            f"5m={len(dfs_by_tf['5'])} 15m={len(dfs_by_tf['15'])} "
            f"60m={len(dfs_by_tf['60'])} 240m={len(dfs_by_tf['240'])}"
        )
        if n_nan_4h > 0:
            logger.warning(
                f"[Evo {task_id[:8]}] Resample 4h: {n_nan_4h} candles removidos por NaN."
            )

        # --- LPPLS Pre-Filter: detecta regime de bolha antes da evolução ---
        bubble_context = {"active": False, "confidence": 0.0, "regime": "normal"}
        try:
            from backend.core.physics.crash_detector import run_lppls_analysis
            prices_4h = df_4h["close"].values.astype(float)
            ts_4h = df_4h["timestamp"].values if "timestamp" in df_4h.columns else \
                (df_4h.index.astype("int64") // 10**6).values
            if len(prices_4h) >= 60:
                lppls_result = run_lppls_analysis(
                    symbol=symbol, prices=prices_4h, timestamps=ts_4h,
                    task_id=f"pre-evo-{task_id[:8]}", window_size=80,
                    smallest_window=15,
                )
                if lppls_result and not lppls_result.error:
                    bubble_context = {
                        "active": lppls_result.max_confidence > 0.5,
                        "confidence": lppls_result.max_confidence,
                        "regime": lppls_result.current_regime,
                    }
                    logger.info(
                        f"[Evo {task_id[:8]}] LPPLS pre-filter: "
                        f"regime={lppls_result.current_regime} "
                        f"conf={lppls_result.max_confidence:.2f}"
                    )
        except Exception as e:
            logger.warning(f"[Evo {task_id[:8]}] LPPLS pre-filter falhou (nao-critico): {e}")

        # --- OI: carrega Open Interest alinhado com df_15m (se disponível) ---
        oi_aligned = None
        try:
            from backend.core.data.central import get_oi_aligned
            oi_aligned = await get_oi_aligned(symbol, df_15m)
            if oi_aligned is not None:
                logger.info(f"[Evo {task_id[:8]}] OI loaded: {len(oi_aligned)} values aligned with 15m data")
            else:
                logger.info(f"[Evo {task_id[:8]}] No OI data available — micro OI will be 0.0")
        except Exception as e:
            logger.warning(f"[Evo {task_id[:8]}] OI load falhou (nao-critico): {e}")

        loop = asyncio.get_event_loop()
        best_per_gen: list = []
        gen_counter = [0]

        def _run_de():
            """Roda o Differential Evolution em thread separada."""
            from scipy.optimize import differential_evolution

            bounds = StrategyGenome.bounds(evolvable_keys)
            n_params = len(bounds)
            # scipy DE cria `popsize * n_params` individuos por geracao.
            #
            # Fase 0 (2026-09-28): o piso de 100 individuos escondia o orcamento
            # real. Na leva v2, population_size=40 com 44 genes dava
            # popsize=max(5, round(40/44))=5 -> 5*44 = 220 individuos por
            # geracao -> ~3520 avaliacoes em 15 geracoes, 5,9x o que se
            # acreditava serem 600. Com 3520 trials em 44 dims,
            # E[max Sharpe | sem edge] ~ 4,04 sigma — acima de qualquer Sharpe
            # in-sample que a v2 produziu depois de corrigir a anualizacao.
            #
            # Agora `population_size` significa o numero de INDIVIDUOS, e o piso
            # escala com o tamanho do genoma em vez de ser 100 fixo.
            import math
            min_pop_absolute = max(12, 2 * n_params)
            popsize = max(1, round(population_size / n_params))
            actual_pop = popsize * n_params
            if actual_pop < min_pop_absolute:
                popsize = max(popsize, math.ceil(min_pop_absolute / n_params))
                actual_pop = popsize * n_params
            logger.info(
                f"[Evo] DE budget: {n_params} genes x popsize={popsize} = "
                f"{actual_pop} individuos/geracao x {generations} geracoes "
                f"= ~{actual_pop * (1 + generations)} avaliacoes"
            )

            # Per-task caches (isolados para permitir evolucoes concorrentes)
            global _bounds_ranges, _archive_counter
            task_result_cache = {}
            task_archive = []
            task_physics_cache = {}
            _archive_counter = 0
            _init_bounds_ranges(evolvable_keys)

            # Pre-compute ALL physics base blocks (genome-independent)
            # Elimina lazy computation overhead — nenhum genoma paga custo de primeiro acesso
            #
            # IMPORTANTE sobre o feature `vr` (4º elemento do tuple):
            #   O scorer trata `vol_ratio` como RATIO dimensionless (linha 102 scorer.py:
            #   `f_vol = clip(-(vol_ratio - 1.0), -1.0, 1.0)`). O robot_runner passa
            #   `vol_ratio = volatility_regime.vol_ratio` (ratio) ao scorer. Para manter
            #   CONSISTÊNCIA SEMÂNTICA entre evolução e live, pre-compute NÃO passa
            #   OHLC — assim _compute_physics_base cai no fallback volatility_regime,
            #   produzindo o mesmo ratio que o robot usa. Yang-Zhang é exposto como
            #   feature SEPARADA (`yz_vol`) apenas no robot_runner, mas o scorer ainda
            #   não tem weight pra ele (ver BUGFIX_PLAN: w_yz_vol como enhancement futuro).
            # v2 2026-05-25 (fix #2): physics em 1h (settings.physics_timeframe). Reduz n_bars
            # dramaticamente (730d × 1h = 17521 bars vs 70081 em 15m → ~4x speedup no pre-compute).
            from backend.evolution.fitness import _compute_physics_base, _PHYSICS_INTERVAL
            from backend.config.settings import settings as _v2_stngs
            _phys_tf = _v2_stngs.physics_timeframe
            _phys_df_map = {"15m": df_15m, "1h": df_1h, "4h": df_4h}
            df_phys = _phys_df_map.get(_phys_tf, df_15m)
            prices_pre = df_phys["close"].values.astype(np.float64)
            returns_pre = np.diff(np.log(prices_pre + 1e-10))
            volumes_pre = df_phys["volume"].values.astype(np.float64) if "volume" in df_phys.columns else None
            n_bars_pre = len(prices_pre)
            for i_pre in range(_PHYSICS_INTERVAL, n_bars_pre, _PHYSICS_INTERVAL):
                block_pre = i_pre // _PHYSICS_INTERVAL
                actual_i = min(i_pre + _PHYSICS_INTERVAL - 1, n_bars_pre - 1)
                task_physics_cache[block_pre] = _compute_physics_base(
                    prices_pre, returns_pre, actual_i, volumes_pre,
                    timeframe=_phys_tf,  # MED-09: annualização correta por TF
                )
            n_blocks = len(task_physics_cache)
            logger.info(f"[{task_id[:8]}] Pre-computed {n_blocks} physics blocks ({n_bars_pre} bars @ {_phys_tf})")

            seed = int(time.time() * 1000) % (2**31)

            # Walk-forward ou CPCV: gera janelas baseadas no DF operacional (15m)
            wf_windows = None
            wf_aggregation = "mean"
            cpcv_paths = None
            if wf_config:
                if wf_config.use_cpcv:
                    cpcv_paths = generate_cpcv_paths(len(df_15m), wf_config)
                    logger.info(f"[{task_id[:8]}] CPCV: {len(cpcv_paths)} paths gerados")
                elif wf_config.n_windows > 1:
                    # Pass close prices so WF can report Hurst-per-window (Fix 4e, 2026-05-14)
                    wf_windows = generate_walk_forward_windows(
                        len(df_15m), wf_config, prices=df_15m["close"].values
                    )
                    wf_aggregation = wf_config.aggregation

            # 2-Phase fitness: explore (simple split) → refine (walk-forward)
            # Anti-overfitting: 15% explore → 85% refine (era 25/75)
            # Menos tempo no 70/30 = menos shaping da população antes do WF
            gen_switch = 0
            if wf_config and (wf_config.n_windows > 1 or wf_config.use_cpcv):
                gen_switch = max(2, generations // 7)
                logger.info(
                    f"[{task_id[:8]}] 2-Phase ratio 15/85: explore gens 0-{gen_switch-1}, "
                    f"refine gens {gen_switch}-{generations-1} ({generations - gen_switch} gens WF)"
                )

            # Contexto para _de_objective (via args) e _de_callback (via thread-local)
            ctx = {
                "df": df_15m,
                "macro_df": df_4h,
                "capital": capital,
                "position_size": position_size,
                "status": status,
                "task_id": task_id,
                "symbol": symbol,
                # MED-09: MTF operacional é 15m (resample interno do 5m base).
                # Yang-Zhang annualiza com esse TF.
                "timeframe": "15m",
                # Simplification mode: force specific genome params to fixed values.
                # Ex.: {"use_lyapunov": 0.0, "use_psd": 0.0} desliga features para
                # caber graus-de-liberdade no dataset (combate overfitting direto).
                "lock_params": lock_params,
                "generations": generations,
                "best_per_gen": best_per_gen,
                "gen_counter": gen_counter,
                "gen_switch": gen_switch,
                "wf_windows": wf_windows,
                "wf_aggregation": wf_aggregation,
                "cpcv_paths": cpcv_paths,
                "evolvable_keys": evolvable_keys,
                "frozen_params": frozen_params,
                "train_split": train_split,
                "db_save_fn": db_save_fn,
                "loop": loop,
                "bubble_context": bubble_context,
                "oi_aligned": oi_aligned,
                # TF-aware (2026-05-15): genome timeframe_idx selects which df.
                # Native engine TF stays "15"; other TFs get their own (smaller)
                # df + WF indices recomputed proportionally inside fitness.
                "dfs_by_tf": dfs_by_tf,
                "native_tf": "15",
                # Per-task caches (isolados para concorrencia)
                "_result_cache": task_result_cache,
                "_archive": task_archive,
                "_physics_cache": task_physics_cache,
            }
            _de_context.current = ctx  # Thread-local para _de_callback (roda na thread principal)
            # Pool de threads para avaliacao paralela de genomas.
            # Numba @njit libera o GIL → threads dao paralelismo real.
            n_de_workers = max(2, os.cpu_count() or 4)
            eval_pool = ThreadPoolExecutor(
                max_workers=n_de_workers,
                thread_name_prefix="evo-eval",
            )
            logger.info(
                f"[{task_id[:8]}] DE parallel: workers={n_de_workers} "
                f"(updating=deferred, cpu_count={os.cpu_count()})"
            )
            de_common = dict(
                func=_de_objective,
                bounds=bounds,
                args=(df_15m, df_4h, capital, position_size, wf_windows, wf_aggregation, ctx),
                popsize=popsize,
                callback=_de_callback,
                workers=eval_pool.map,
                polish=False,
                tol=1e-15,
                mutation=(0.7, 1.5),
                recombination=0.9,
                strategy="randtobest1bin",
                updating="deferred",
            )

            try:
                if gen_switch > 0:
                    # ── Phase 1: EXPLORE (simple 70/30 split) ──
                    logger.info(f"[{task_id[:8]}] Phase 1 (explore): {gen_switch} gens, 70/30 split")
                    result_explore = differential_evolution(
                        **de_common,
                        maxiter=gen_switch,
                        seed=seed,
                    )

                    # Extract population from explore result for seeding refine phase
                    # scipy stores result.x as best vector; we build init from top unique genomes
                    explore_pop = []
                    # Collect unique genomes from result cache (sorted by fitness)
                    cached_results = sorted(
                        task_result_cache.items(),
                        key=lambda kv: kv[1].fitness,
                        reverse=True,
                    )
                    seen_ids = set()
                    for cache_key, fr in cached_results:
                        vec = np.frombuffer(cache_key, dtype=np.float64).copy()
                        vec_id = tuple(np.round(vec, 6))
                        if vec_id not in seen_ids:
                            explore_pop.append(vec)
                            seen_ids.add(vec_id)
                        if len(explore_pop) >= popsize * len(bounds):
                            break

                    # If we don't have enough, pad with random vectors
                    n_pop = popsize * len(bounds)
                    rng = np.random.RandomState(seed + 1)
                    while len(explore_pop) < n_pop:
                        random_vec = np.array([
                            rng.uniform(lo, hi) for lo, hi in bounds
                        ])
                        explore_pop.append(random_vec)

                    init_pop = np.array(explore_pop[:n_pop])
                    logger.info(
                        f"[{task_id[:8]}] Phase 1 done: best={result_explore.fun:.4f}, "
                        f"seeding Phase 2 with {len(init_pop)} vectors "
                        f"({len(seen_ids)} unique from explore)"
                    )

                    # ── Clear ALL state for clean Phase 2 ──
                    with _cache_lock:
                        task_result_cache.clear()
                    task_archive.clear()
                    _archive_counter = 0

                    # Clear best_per_gen — explore genomes have inflated fitness
                    # that would permanently dominate refine genomes
                    best_per_gen.clear()

                    # Reset status for Phase 2 — None = "Phase 2 ainda avaliando pop" (ver Bug B2)
                    if status:
                        status.best_fitness = None
                        status.avg_fitness = 0.0
                        status.population = []

                    # Reset stagnation counter for Phase 2
                    ctx["_stagnation_counter"] = None

                    # Force gen_counter past gen_switch so objective uses WF
                    gen_counter[0] = gen_switch

                    # ── Phase 2: REFINE (walk-forward) ──
                    refine_gens = generations - gen_switch
                    logger.info(
                        f"[{task_id[:8]}] Phase 2 (refine): {refine_gens} gens, "
                        f"WF {len(wf_windows or [])} windows. "
                        f"Population re-evaluated with WF fitness."
                    )
                    result_de = differential_evolution(
                        **de_common,
                        maxiter=refine_gens,
                        seed=seed + 2,
                        init=init_pop,
                    )
                else:
                    # No 2-phase: single DE run
                    result_de = differential_evolution(
                        **de_common,
                        maxiter=generations,
                        seed=seed,
                    )
            finally:
                eval_pool.shutdown(wait=False)
                if hasattr(_de_context, "current"):
                    del _de_context.current
                task_result_cache.clear()
                task_archive.clear()
                task_physics_cache.clear()
                _archive_counter = 0

            return best_per_gen, result_de

        best_per_gen, result_de = await loop.run_in_executor(
            ThreadPoolExecutor(max_workers=1, thread_name_prefix="evo"), _run_de
        )

        entry = _active_evolutions.get(task_id, {})
        entry["best_genomes"] = best_per_gen

        # 2026-05-08: Top-10 final usa selecao DIVERSA (vetor + comportamento).
        # Antes salvava best_per_gen[:10] cru, que com pop convergida virava
        # 10 copias do mesmo vetor (apos tambem o dedup vetorial no append,
        # ainda pode haver vetores levemente distintos com mesmo equity-pattern).
        diverse_top = _select_diverse_top_k(best_per_gen, k=10)
        n_unique = len(diverse_top)
        if n_unique < min(10, len(best_per_gen)):
            logger.info(
                f"[Evo {task_id[:8]}] Top-K diverso: {n_unique} aceitos de "
                f"{len(best_per_gen)} candidatos (filtro vetor+comportamento)."
            )

        # Atualiza status final
        status.status = "done"
        status.population = diverse_top
        if status.population:
            status.best_fitness = status.population[0]["fitness"]
            status.avg_fitness = float(
                np.mean([g["fitness"] for g in status.population])
            )
        status.finished_at = datetime.now(timezone.utc)

        # Persistencia via callback (apenas genomas diversos)
        if db_save_fn:
            for item in diverse_top:
                try:
                    gd = dict(item["genome"])
                    gd["_evolved_symbol"] = symbol
                    await db_save_fn(task_id, gd, item)
                except Exception as e:
                    logger.error(f"[Evo {task_id[:8]}] Erro ao salvar genoma: {e}")

        bf_str = (
            f"{status.best_fitness:.4f}"
            if status.best_fitness is not None
            else "N/A (sem população válida)"
        )
        logger.info(
            f"[Evo {task_id[:8]}] Concluido! Melhor fitness={bf_str}"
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


def _cleanup_completed_evolutions():
    """Remove evoluções concluídas mais antigas, mantendo no máximo _MAX_COMPLETED_EVOLUTIONS."""
    completed = [
        (tid, entry) for tid, entry in _active_evolutions.items()
        if entry.get("status") and entry["status"].status in ("done", "error")
    ]
    if len(completed) > _MAX_COMPLETED_EVOLUTIONS:
        completed.sort(
            key=lambda x: x[1]["status"].finished_at or datetime(2000, 1, 1, tzinfo=timezone.utc)
        )
        for tid, _ in completed[:-_MAX_COMPLETED_EVOLUTIONS]:
            _active_evolutions.pop(tid, None)
            logger.debug(f"[Evo] Limpeza: removida evolução antiga {tid[:8]}")


def list_active_evolutions() -> list:
    """Lista IDs de evolucoes com status 'running'."""
    return [
        tid for tid, entry in _active_evolutions.items()
        if entry.get("status") and entry["status"].status == "running"
    ]
