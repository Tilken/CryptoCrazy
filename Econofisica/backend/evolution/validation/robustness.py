"""
Post-Evolution Validation Pipeline (SQX-Style Robustness Tests).

Tres testes de robustez inspirados no StrategyQuant X, executados APOS a evolucao
apenas nos melhores genomas. Filtragem progressiva: WFM -> MC -> SPP.

1. Walk-Forward Matrix (WFM): grade 3x3 de n_windows x train_ratio
2. Monte Carlo Execution (MC): 30 sims com fee jitter + slippage + trade skipping
3. System Parameter Permutation (SPP): perturba cada param ±10% (skip binary flags)

Otimizacoes v2 (2026-03-14):
- WFM 5x5→3x3: 25→9 configs (reduz ~75% avaliacoes WFM)
- MC 100→30 sims: estatisticamente suficiente para p5 com 30 amostras
- MC: pre-aloca arrays numpy em vez de df.copy() por sim
- SPP: pula flags binarias (use_dfa, use_hull, etc.) — perturbacao ±10% nao muda threshold 0.5
- SPP: avalia ambas direcoes em batch (1 genome.to_dict() por param, nao 2)
- Pipeline: genomas paralelos dentro de cada fase (ThreadPoolExecutor via asyncio.to_thread)

Referencia: StrategyQuant X documentation (robustness tests).
"""
import asyncio
import functools
import logging
import os
import time
import numpy as np
import pandas as pd
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, asdict
from typing import Optional, List, Dict


# Timeout por fase para evitar travamento silencioso. Diagnosticado no
# run e071c1aa (2026-05-12): MC ficou em "Remaining: 3" por 4h sem logs.
#
# Valores revisados em 2026-05-20 a partir de tempos observados em logs reais
# de runs 365d × 3 genomas × 30 sims (BTC 5bf70824, ETH 3cf51dbd, XRP 3f13eb50):
#   - WFM observado: ~11 min (9 configs × 3 genomas). Anterior=1800s. Novo=3600s (5x margem).
#   - MC observado:  ~32 min (>1800s → timeout no logs! resultados continuavam
#                              em background mas wrapper marcava DONE prematuro).
#                    Anterior=1800s era INSUFICIENTE. Novo=5400s (~90min, 3x margem).
#   - SPP observado 2026-05-21 03:46 (BTC a0eb350f): 1 genoma terminou em 57min;
#                    timeout antigo de 3600s era apertado e bateu aos 60min com
#                    1/3 genomas completos. Bump para 7200s (2h, ~1.3x do observado
#                    para 3 paralelos no pior caso).
#
# Override via env: ECONO_TIMEOUT_WFM, ECONO_TIMEOUT_MC, ECONO_TIMEOUT_SPP (em segundos).
_PHASE_TIMEOUT_SECONDS = {
    "wfm": int(os.environ.get("ECONO_TIMEOUT_WFM", "3600")),
    "mc":  int(os.environ.get("ECONO_TIMEOUT_MC",  "5400")),
    "spp": int(os.environ.get("ECONO_TIMEOUT_SPP", "7200")),
    "cpcv": int(os.environ.get("ECONO_TIMEOUT_CPCV", "7200")),
    "pbo": int(os.environ.get("ECONO_TIMEOUT_PBO", "3600")),
}

from backend.evolution.core.genome import StrategyGenome, GENOME_KEYS, GENOME_BOUNDS
from backend.evolution.fitness import (
    _evaluate_single_window_fast,
    _evaluate_single_window,
    evaluate_genome_walk_forward,
    FitnessResult,
    _DEFAULT_FEE_RATE,
)
from backend.evolution.validation.walk_forward import WalkForwardConfig, generate_walk_forward_windows

logger = logging.getLogger(__name__)


# ── Dataclasses de Resultado ──────────────────────────────────────────────────

@dataclass
class WFMatrixResult:
    """Resultado do Walk-Forward Matrix."""
    grid: Dict[str, float] = field(default_factory=dict)
    best_config: str = ""
    worst_config: str = ""
    mean_sortino: float = 0.0
    std_sortino: float = 0.0
    stability_ratio: float = 0.0
    passes: bool = False


@dataclass
class MCExecutionResult:
    """Resultado do Monte Carlo Execution."""
    original_sortino: float = 0.0
    simulations: List[float] = field(default_factory=list)
    mean_sortino: float = 0.0
    p5_sortino: float = 0.0
    p95_sortino: float = 0.0
    degradation_pct: float = 0.0
    passes: bool = False


@dataclass
class SPPResult:
    """Resultado do System Parameter Permutation."""
    original_sortino: float = 0.0
    perturbations: Dict[str, float] = field(default_factory=dict)
    sensitive_params: List[str] = field(default_factory=list)
    robustness_score: float = 0.0
    passes: bool = False


@dataclass
class ValidationResult:
    """Resultado consolidado de validacao para um genoma."""
    genome_id: str = ""
    genome_dict: dict = field(default_factory=dict)
    wf_matrix: Optional[WFMatrixResult] = None
    mc_execution: Optional[MCExecutionResult] = None
    spp: Optional[SPPResult] = None
    # Fase 0 (2026-09-28): CPCV-alt finalmente ligado ao pipeline (estava
    # implementado e testado desde 2026-05-25 e nunca era chamado) + PBO.
    cpcv: Optional[dict] = None
    equity_curve: Optional[List[float]] = None   # item 10b: base da correlacao real
    overall_passes: bool = False
    stages_passed: int = 0


@dataclass
class PipelineResult:
    """Estado do pipeline de validacao."""
    task_id: str = ""
    status: str = "pending"       # pending | running | done | error
    phase: str = ""               # wf_matrix | mc_execution | spp | cpcv | done
    pbo: Optional[dict] = None    # PBO e do CONJUNTO de candidatos, nao de um genoma
    candidates_initial: int = 0
    candidates_remaining: int = 0
    results: List[dict] = field(default_factory=list)
    error: Optional[str] = None


# ── Estado global ─────────────────────────────────────────────────────────────

_active_validations: Dict[str, PipelineResult] = {}


# ── Walk-Forward Matrix ──────────────────────────────────────────────────────

# Grade 3x3: cobre range suficiente para detectar overfitting
# (antes era 5x5=25 configs com 100 avaliacoes totais; agora 3x3=9 com ~27)
_WFM_N_WINDOWS = [3, 4, 5]
_WFM_TRAIN_RATIOS = [0.60, 0.65, 0.70]
_WFM_STABILITY_THRESHOLD = 1.5


def walk_forward_matrix(
    genome: StrategyGenome,
    df: pd.DataFrame,
    capital: float = 1000.0,
    position_size: float = 100.0,
    macro_df: Optional[pd.DataFrame] = None,
) -> WFMatrixResult:
    """
    Walk-Forward Matrix: avalia genoma em grade 3x3 de configs WF.

    Testa se o genoma e robusto a diferentes splits train/test, ou se o
    resultado depende de uma config especifica (sinal de overfitting).
    """
    n_total = len(df)
    grid = {}
    sortinos = []

    for n_win in _WFM_N_WINDOWS:
        for tr in _WFM_TRAIN_RATIOS:
            config = WalkForwardConfig(n_windows=n_win, train_ratio=tr, aggregation="mean")
            windows = generate_walk_forward_windows(n_total, config, prices=df["close"].values)

            try:
                result = evaluate_genome_walk_forward(
                    genome, df, windows,
                    capital=capital,
                    position_size=position_size,
                    macro_df=macro_df,
                )
                sortino = result.sortino
            except Exception as e:
                logger.warning(f"[WFM] Erro em config {n_win}_{tr:.2f}: {e}")
                sortino = -999.0

            key = f"{n_win}_{tr:.2f}"
            grid[key] = round(sortino, 4)
            if sortino > -999.0:
                sortinos.append(sortino)

    if not sortinos:
        return WFMatrixResult(grid=grid, passes=False)

    arr = np.array(sortinos)
    mean_s = float(arr.mean())
    std_s = float(arr.std()) if len(arr) > 1 else 1.0
    stability = mean_s / max(std_s, 0.01)

    best_key = max(grid, key=grid.get)
    worst_key = min(grid, key=grid.get)

    passes = stability > _WFM_STABILITY_THRESHOLD and mean_s > 0

    logger.info(
        f"[WFM] {genome.genome_id[:8]}: stability={stability:.2f} "
        f"(mean={mean_s:.3f}, std={std_s:.3f}), passes={passes}"
    )

    return WFMatrixResult(
        grid=grid,
        best_config=best_key,
        worst_config=worst_key,
        mean_sortino=round(mean_s, 4),
        std_sortino=round(std_s, 4),
        stability_ratio=round(stability, 4),
        passes=passes,
    )


# ── Monte Carlo Execution ────────────────────────────────────────────────────

_MC_N_SIMULATIONS = 30               # 30 sims: suficiente para p5 confiavel
_MC_FEE_JITTER_RANGE = (0.8, 1.5)   # 80% a 150% da fee normal
_MC_SLIPPAGE_JITTER = 0.001          # ±0.1% slippage extra
_MC_SKIP_RANGE = (0.05, 0.15)        # 5-15% dos candles zerados


def _eval_single(genome, df, start_idx, end_idx, capital, position_size, macro_df, fee_rate=None):
    """Helper: tenta fast, fallback para slow."""
    try:
        return _evaluate_single_window_fast(
            genome, df, start_idx=start_idx, end_idx=end_idx,
            capital=capital, position_size=position_size,
            macro_df=macro_df, fee_rate=fee_rate,
        )
    except Exception:
        return _evaluate_single_window(
            genome, df, start_idx=start_idx, end_idx=end_idx,
            capital=capital, position_size=position_size,
            macro_df=macro_df, fee_rate=fee_rate,
        )


def monte_carlo_execution(
    genome: StrategyGenome,
    df: pd.DataFrame,
    n_simulations: int = _MC_N_SIMULATIONS,
    capital: float = 1000.0,
    position_size: float = 100.0,
    macro_df: Optional[pd.DataFrame] = None,
) -> MCExecutionResult:
    """
    Monte Carlo Execution: simula variabilidade de execucao real.

    Randomiza 3 dimensoes por simulacao:
    1. Fee jitter: fee_rate * uniform(0.8, 1.5)
    2. Slippage jitter: high/low ± 0.1%
    3. Trade skipping: zera 5-15% dos candles (simula fills parciais)

    Otimizado: pre-aloca arrays numpy e modifica in-place em vez de df.copy().
    """
    n = len(df)
    split_idx = int(n * 0.70)

    # Baseline: avaliacao sem ruido
    baseline = _eval_single(genome, df, split_idx, n, capital, position_size, macro_df)
    original_sortino = baseline.sortino

    # Pre-extrair arrays para evitar df.copy() repetido
    high_base = df["high"].values.copy()
    low_base = df["low"].values.copy()
    volume_base = df["volume"].values.copy()

    # Simulacoes MC
    mc_sortinos = []
    rng = np.random.RandomState(42)

    for i in range(n_simulations):
        # 1. Fee jitter
        fee_mult = rng.uniform(*_MC_FEE_JITTER_RANGE)
        mc_fee = _DEFAULT_FEE_RATE * fee_mult

        # 2. Slippage jitter: perturba high/low via arrays
        slippage_noise = rng.uniform(
            1.0 - _MC_SLIPPAGE_JITTER,
            1.0 + _MC_SLIPPAGE_JITTER,
            size=n,
        )
        df_mc = df.copy()
        df_mc["high"] = high_base * slippage_noise
        df_mc["low"] = low_base * (2.0 - slippage_noise)

        # 3. Trade skipping: zera volume numa % aleatoria de candles no OOS
        skip_pct = rng.uniform(*_MC_SKIP_RANGE)
        n_oos = n - split_idx
        n_skip = int(n_oos * skip_pct)
        if n_skip > 0:
            # Restaurar volume base primeiro
            df_mc["volume"] = volume_base.copy()
            skip_indices = rng.choice(
                range(split_idx, n), size=n_skip, replace=False,
            )
            df_mc.iloc[skip_indices, df_mc.columns.get_loc("volume")] = 0.0
        else:
            df_mc["volume"] = volume_base

        sim_t0 = time.time()
        result = _eval_single(genome, df_mc, split_idx, n, capital, position_size, macro_df, mc_fee)
        sim_dt = time.time() - sim_t0
        mc_sortinos.append(result.sortino)

        # Log a CADA sim (não a cada 10) — descobrimos no run 2026-05-12 que o MC
        # pode parecer travado sem logs intermediários. 30 sims * ~5s = 150s ok.
        if (i + 1) % 5 == 0 or sim_dt > 30.0:
            logger.info(
                f"[MC] {genome.genome_id[:8]}: {i+1}/{n_simulations} sims | "
                f"last sortino={result.sortino:.2f} | last sim={sim_dt:.1f}s"
            )

    arr = np.array(mc_sortinos)
    mean_s = float(arr.mean())
    p5 = float(np.percentile(arr, 5))
    p95 = float(np.percentile(arr, 95))
    degradation = ((original_sortino - mean_s) / max(abs(original_sortino), 0.01)) * 100
    passes = p5 > 0

    logger.info(
        f"[MC] {genome.genome_id[:8]}: original={original_sortino:.3f}, "
        f"mean={mean_s:.3f}, p5={p5:.3f}, passes={passes}"
    )

    return MCExecutionResult(
        original_sortino=round(original_sortino, 4),
        simulations=[round(s, 4) for s in mc_sortinos],
        mean_sortino=round(mean_s, 4),
        p5_sortino=round(p5, 4),
        p95_sortino=round(p95, 4),
        degradation_pct=round(degradation, 2),
        passes=passes,
    )


# ── System Parameter Permutation ─────────────────────────────────────────────

_SPP_PERTURBATION = 0.10           # ±10%
_SPP_SENSITIVE_THRESHOLD = 0.30    # delta > 30% = sensivel
_SPP_STABLE_THRESHOLD = 0.20      # delta < 20% = estavel
_SPP_ROBUSTNESS_MIN = 0.60        # 60% dos params estaveis para passar

# Flags binarias: perturbacao ±10% nao cruza threshold 0.5, entao nao muda nada.
# Pular estas poupa ~12 avaliacoes por genoma (6 flags × 2 direcoes).
_BINARY_FLAG_KEYS = {"use_dfa", "multi_scale", "use_lyapunov", "use_psd", "use_hull", "use_mtf", "use_ising"}


def system_parameter_permutation(
    genome: StrategyGenome,
    df: pd.DataFrame,
    perturbation: float = _SPP_PERTURBATION,
    capital: float = 1000.0,
    position_size: float = 100.0,
    macro_df: Optional[pd.DataFrame] = None,
) -> SPPResult:
    """
    System Parameter Permutation: testa sensibilidade a cada parametro.

    Para cada parametro continuo do genoma, perturba ±10% e mede a variacao
    no Sortino. Flags binarias sao puladas (±10% nao cruza threshold 0.5).
    """
    n = len(df)
    split_idx = int(n * 0.70)

    # Baseline
    baseline = _eval_single(genome, df, split_idx, n, capital, position_size, macro_df)
    base_sortino = baseline.sortino

    perturbations = {}
    sensitive_params = []
    n_stable = 0
    n_tested = 0

    base_dict = genome.to_dict()

    for key in GENOME_KEYS:
        # Pular flags binarias — perturbacao ±10% nao muda comportamento
        if key in _BINARY_FLAG_KEYS:
            perturbations[key] = 0.0  # Assumir estavel
            n_stable += 1
            continue

        n_tested += 1
        original_val = base_dict[key]
        lo, hi = GENOME_BOUNDS[key]

        # Perturbacao +
        val_plus = original_val * (1.0 + perturbation)
        val_plus = max(lo, min(hi, val_plus))

        # Perturbacao -
        val_minus = original_val * (1.0 - perturbation)
        val_minus = max(lo, min(hi, val_minus))

        # Avaliar + (reutiliza base_dict para evitar recriacao)
        g_dict = base_dict.copy()
        g_dict[key] = val_plus
        g_plus = StrategyGenome.from_dict(g_dict)
        r_plus = _eval_single(g_plus, df, split_idx, n, capital, position_size, macro_df)

        # Avaliar -
        g_dict[key] = val_minus
        g_minus = StrategyGenome.from_dict(g_dict)
        r_minus = _eval_single(g_minus, df, split_idx, n, capital, position_size, macro_df)

        # Calcular delta maximo
        delta_plus = abs(r_plus.sortino - base_sortino) / max(abs(base_sortino), 0.01)
        delta_minus = abs(r_minus.sortino - base_sortino) / max(abs(base_sortino), 0.01)
        max_delta = max(delta_plus, delta_minus)

        perturbations[key] = round(max_delta, 4)

        if max_delta > _SPP_SENSITIVE_THRESHOLD:
            sensitive_params.append(key)
        if max_delta < _SPP_STABLE_THRESHOLD:
            n_stable += 1

    robustness_score = n_stable / max(len(GENOME_KEYS), 1)
    passes = robustness_score >= _SPP_ROBUSTNESS_MIN

    logger.info(
        f"[SPP] {genome.genome_id[:8]}: robustness={robustness_score:.2f}, "
        f"sensitive={len(sensitive_params)}/{n_tested} tested "
        f"({len(_BINARY_FLAG_KEYS)} flags skipped), passes={passes}"
    )

    return SPPResult(
        original_sortino=round(base_sortino, 4),
        perturbations=perturbations,
        sensitive_params=sensitive_params,
        robustness_score=round(robustness_score, 4),
        passes=passes,
    )


# ── Validation Pipeline ──────────────────────────────────────────────────────

async def run_validation_pipeline(
    task_id: str,
    genomes: List[dict],
    symbol: str,
    days: int = 90,
    capital: float = 1000.0,
    position_size: float = 100.0,
) -> None:
    """
    Pipeline progressivo de validacao.

    Executa WFM -> MC -> SPP com eliminacao entre fases.
    Apenas genomas que passam cada fase avancam para a proxima.

    Genomas dentro de cada fase rodam em paralelo via asyncio.to_thread.
    """
    status = PipelineResult(
        task_id=task_id,
        status="running",
        phase="downloading",
        candidates_initial=len(genomes),
        candidates_remaining=len(genomes),
    )
    _active_validations[task_id] = status

    try:
        # Download dados
        from backend.core.data.central import get_klines_central, TIMEFRAME_MINUTES
        df_5m = await get_klines_central(symbol, "5m", days, ensure_download=True)
        if df_5m is None or len(df_5m) < 1000:
            status.status = "error"
            status.error = f"Dados insuficientes: {len(df_5m) if df_5m is not None else 0} bars"
            return

        # Resample para 15m (operacional)
        df_15m = df_5m.resample(f"{TIMEFRAME_MINUTES.get('15m', 15)}min").agg({
            "open": "first", "high": "max", "low": "min",
            "close": "last", "volume": "sum",
        }).dropna()

        # Resample para 4h (macro)
        df_4h = df_5m.resample(f"{TIMEFRAME_MINUTES.get('4h', 240)}min").agg({
            "open": "first", "high": "max", "low": "min",
            "close": "last", "volume": "sum",
        }).dropna()

        logger.info(
            f"[Validate {task_id[:8]}] {symbol}: {len(df_15m)} bars 15m, "
            f"{len(df_4h)} bars 4h, {len(genomes)} genomas"
        )

        # Preparar genomas
        candidates = []
        for g_dict in genomes:
            genome_data = g_dict.get("genome", g_dict)
            genome = StrategyGenome.from_dict(genome_data)
            candidates.append({
                "genome": genome,
                "genome_dict": genome_data,
                "result": ValidationResult(
                    genome_id=genome.genome_id,
                    genome_dict=genome_data,
                ),
            })

        # ── Fase 1: Walk-Forward Matrix (paralelo entre genomas) ──
        status.phase = "wf_matrix"
        logger.info(f"[Validate {task_id[:8]}] Fase WFM: {len(candidates)} candidatos")

        async def _run_wfm(c):
            wfm = await asyncio.to_thread(
                walk_forward_matrix,
                c["genome"], df_15m,
                capital=capital, position_size=position_size,
                macro_df=df_4h,
            )
            c["result"].wf_matrix = wfm
            return c, wfm.passes

        wfm_tasks = [_run_wfm(c) for c in candidates]
        try:
            wfm_results = await asyncio.wait_for(
                asyncio.gather(*wfm_tasks),
                timeout=_PHASE_TIMEOUT_SECONDS["wfm"],
            )
        except asyncio.TimeoutError:
            status.status = "error"
            status.error = f"WFM timeout após {_PHASE_TIMEOUT_SECONDS['wfm']}s"
            logger.error(f"[Validate {task_id[:8]}] {status.error}")
            return

        survivors = []
        for c, passed in wfm_results:
            if passed:
                survivors.append(c)
                c["result"].stages_passed = 1

        n_passed_wfm = len(survivors)
        status.candidates_remaining = n_passed_wfm
        logger.info(
            f"[Validate {task_id[:8]}] WFM: {n_passed_wfm}/{len(candidates)} passaram"
        )

        # ── Fase 2: Monte Carlo Execution (paralelo entre genomas) ──
        status.phase = "mc_execution"

        async def _run_mc(c):
            mc = await asyncio.to_thread(
                monte_carlo_execution,
                c["genome"], df_15m,
                capital=capital, position_size=position_size,
                macro_df=df_4h,
            )
            c["result"].mc_execution = mc
            return c, mc.passes

        mc_tasks = [_run_mc(c) for c in survivors]
        try:
            mc_results = await asyncio.wait_for(
                asyncio.gather(*mc_tasks),
                timeout=_PHASE_TIMEOUT_SECONDS["mc"],
            )
        except asyncio.TimeoutError:
            status.status = "error"
            status.error = (
                f"MC timeout após {_PHASE_TIMEOUT_SECONDS['mc']}s "
                f"(n_genomas={len(survivors)})"
            )
            logger.error(f"[Validate {task_id[:8]}] {status.error}")
            # Salva resultados parciais (WFM já completo)
            status.results = [_serialize_validation(c["result"]) for c in candidates]
            return

        mc_survivors = []
        for c, passed in mc_results:
            if passed:
                mc_survivors.append(c)
                c["result"].stages_passed = 2

        n_passed_mc = len(mc_survivors)
        status.candidates_remaining = n_passed_mc
        logger.info(
            f"[Validate {task_id[:8]}] MC: {n_passed_mc}/{n_passed_wfm} passaram"
        )

        # ── Fase 3: System Parameter Permutation (paralelo entre genomas) ──
        status.phase = "spp"

        async def _run_spp(c):
            spp = await asyncio.to_thread(
                system_parameter_permutation,
                c["genome"], df_15m,
                capital=capital, position_size=position_size,
                macro_df=df_4h,
            )
            c["result"].spp = spp
            return c, spp.passes

        spp_tasks = [_run_spp(c) for c in mc_survivors]
        try:
            spp_results = await asyncio.wait_for(
                asyncio.gather(*spp_tasks),
                timeout=_PHASE_TIMEOUT_SECONDS["spp"],
            )
        except asyncio.TimeoutError:
            status.status = "error"
            status.error = (
                f"SPP timeout após {_PHASE_TIMEOUT_SECONDS['spp']}s "
                f"(n_genomas={len(mc_survivors)})"
            )
            logger.error(f"[Validate {task_id[:8]}] {status.error}")
            status.results = [_serialize_validation(c["result"]) for c in candidates]
            return

        spp_survivors = []
        for c, passed in spp_results:
            if passed:
                spp_survivors.append(c)
                c["result"].stages_passed = 3

        n_passed_spp = len(spp_survivors)
        status.candidates_remaining = n_passed_spp
        logger.info(
            f"[Validate {task_id[:8]}] SPP: {n_passed_spp}/{n_passed_mc} passaram"
        )

        # ── Fase 4: CPCV-alt (Fase 0, 2026-09-28) ──
        # Implementado em 2026-05-25 como "a contribuicao central da v2" e
        # NUNCA chamado por pipeline nenhum. Agora e gate de verdade.
        status.phase = "cpcv"
        from backend.evolution.validation.cpcv_alt import (
            cfg_from_settings as _cpcv_cfg,
            evaluate_genome_cpcv as _cpcv_eval,
        )

        _total_days = float(days)
        _cpcv_conf = _cpcv_cfg(total_days=_total_days)

        def _cpcv_fitness_fn(df_subset, genome_dict):
            """Adapta a fitness ao contrato do CPCV (dict por bloco OOS)."""
            g = StrategyGenome.from_dict(genome_dict)
            r = _evaluate_single_window_fast(
                g, df_subset, start_idx=0, end_idx=len(df_subset),
                capital=capital, position_size=position_size,
            )
            return {
                "pnl_pct": float(r.total_return_pct),
                "sharpe": float(r.sharpe),
                "sortino": float(r.sortino),
                "max_dd_pct": float(r.max_drawdown),
                "n_trades": int(r.n_trades),
            }

        async def _run_cpcv(c):
            res = await asyncio.to_thread(
                _cpcv_eval, c["genome_dict"], df_15m, _cpcv_fitness_fn, _cpcv_conf
            )
            c["result"].cpcv = res
            return c, bool(res.get("pass_gate"))

        # Semana 1 2026-09-29: o CPCV roda nos FINALISTAS, nao apenas em quem
        # passou o SPP.
        #
        # Com a eliminacao estritamente progressiva o CPCV-alt nunca era
        # exercitado: em todos os runs desta sessao o log fechava
        # "WFM: 0/2 -> MC: 0/0 -> SPP: 0/0 -> CPCV: 0/0". Um gate que nunca
        # executa nao e um gate — e foi exatamente assim que o CPCV ficou
        # implementado e nao-chamado desde 2026-05-25.
        #
        # Agora: se ninguem sobreviveu ao SPP, o CPCV roda nos top-K por
        # mean_sortino do WFM. `overall_passes` continua exigindo o gate, entao
        # isso NAO afrouxa a promocao — so garante que a metrica seja medida e
        # registrada em todo run.
        _CPCV_MIN_FINALISTS = 3
        cpcv_candidates = list(spp_survivors)
        if not cpcv_candidates:
            ranked = sorted(
                candidates,
                key=lambda c: (
                    (c["result"].wf_matrix.mean_sortino
                     if c["result"].wf_matrix is not None else float("-inf"))
                ),
                reverse=True,
            )
            cpcv_candidates = ranked[:_CPCV_MIN_FINALISTS]
            if cpcv_candidates:
                logger.info(
                    f"[Validate {task_id[:8]}] Ninguem passou o SPP; CPCV roda nos "
                    f"{len(cpcv_candidates)} finalistas por mean_sortino do WFM "
                    f"(diagnostico — nao promove)"
                )

        cpcv_survivors = []
        if cpcv_candidates:
            try:
                cpcv_results = await asyncio.wait_for(
                    asyncio.gather(*[_run_cpcv(c) for c in cpcv_candidates]),
                    timeout=_PHASE_TIMEOUT_SECONDS["cpcv"],
                )
                _spp_ids = {id(c) for c in spp_survivors}
                for c, passed in cpcv_results:
                    if passed and id(c) in _spp_ids:
                        # Promocao real exige a cadeia completa WFM->MC->SPP->CPCV.
                        cpcv_survivors.append(c)
                        c["result"].stages_passed = 4
            except asyncio.TimeoutError:
                status.error = (
                    f"CPCV timeout apos {_PHASE_TIMEOUT_SECONDS['cpcv']}s "
                    f"(n_genomas={len(cpcv_candidates)}) — genomas NAO promovidos"
                )
                logger.error(f"[Validate {task_id[:8]}] {status.error}")

        n_passed_cpcv = len(cpcv_survivors)
        status.candidates_remaining = n_passed_cpcv
        logger.info(
            f"[Validate {task_id[:8]}] CPCV-alt: {n_passed_cpcv}/{len(cpcv_candidates)} avaliados passaram "
            f"(gate survival_rate>=0.70, criterio oos_pnl_mean>0)"
        )

        # ── Equity curves (item 10b) ──
        # Sem elas a correlacao entre robos e inobservavel — foi por isso que o
        # portfolio_optimizer_v2 teve que INVENTAR correlacoes por par de simbolo.
        for c in candidates:
            try:
                r_full = await asyncio.to_thread(
                    functools.partial(
                        _evaluate_single_window_fast,
                        c["genome"], df_15m, 0, len(df_15m),
                        capital=capital, position_size=position_size,
                        macro_df=df_4h, return_equity=True,
                    )
                )
                if getattr(r_full, "equity_curve", None):
                    c["result"].equity_curve = list(r_full.equity_curve)
            except Exception as e:
                logger.warning(
                    f"[Validate {task_id[:8]}] equity curve falhou para "
                    f"{c['result'].genome_id[:8]}: {type(e).__name__}: {e}"
                )

        # ── PBO sobre o CONJUNTO de candidatos ──
        # O PBO nao e uma propriedade de um genoma; mede se a SELECAO entre
        # alternativas generaliza. Precisa de >=2 candidatos com equity curve.
        try:
            from backend.evolution.validation.pbo import align_equity_returns, compute_pbo

            curves = [c["result"].equity_curve for c in candidates if c["result"].equity_curve]
            mat = align_equity_returns(curves) if len(curves) >= 2 else None
            if mat is not None:
                pbo_res = await asyncio.to_thread(compute_pbo, mat)
                status.pbo = pbo_res.to_dict()
                logger.info(
                    f"[Validate {task_id[:8]}] PBO={pbo_res.pbo:.4f} "
                    f"passa={pbo_res.passes} (N={pbo_res.n_configs}, T={pbo_res.n_observations})"
                )
            else:
                status.pbo = {
                    "pbo": None,
                    "error": f"equity curves insuficientes para PBO (n={len(curves)}, precisa >=2)",
                }
                logger.warning(f"[Validate {task_id[:8]}] {status.pbo['error']}")
        except Exception as e:
            status.pbo = {"pbo": None, "error": f"{type(e).__name__}: {e}"}
            logger.warning(f"[Validate {task_id[:8]}] PBO falhou: {e}")

        # Marcar overall_passes nos sobreviventes finais (agora exige CPCV tambem)
        _pbo_ok = True
        if status.pbo and status.pbo.get("pbo") is not None:
            _pbo_ok = bool(status.pbo.get("passes"))
        for c in cpcv_survivors:
            c["result"].overall_passes = bool(_pbo_ok)

        # Serializar todos os resultados (incluindo eliminados)
        status.results = [_serialize_validation(c["result"]) for c in candidates]
        status.phase = "done"
        status.status = "done"

        n_final = sum(1 for c in candidates if c["result"].overall_passes)
        logger.info(
            f"[Validate {task_id[:8]}] Pipeline completo: "
            f"{n_final}/{len(genomes)} sobreviveram "
            f"(WFM={n_passed_wfm}, MC={n_passed_mc}, SPP={n_passed_spp}, "
            f"CPCV={n_passed_cpcv}, PBO_ok={_pbo_ok})"
        )

    except Exception as e:
        logger.error(f"[Validate {task_id[:8]}] Erro fatal: {e}", exc_info=True)
        status.status = "error"
        status.error = str(e)


# ── Helpers ───────────────────────────────────────────────────────────────────

def get_validation_status(task_id: str) -> Optional[PipelineResult]:
    """Retorna status do pipeline de validacao."""
    return _active_validations.get(task_id)


def _serialize_validation(result: ValidationResult) -> dict:
    """Serializa ValidationResult para JSON, tratando numpy/dataclass."""
    d = {
        "genome_id": result.genome_id,
        "genome_dict": result.genome_dict,
        "overall_passes": result.overall_passes,
        "stages_passed": result.stages_passed,
    }
    if result.wf_matrix:
        d["wf_matrix"] = asdict(result.wf_matrix)
    if result.mc_execution:
        d["mc_execution"] = asdict(result.mc_execution)
    if result.spp:
        d["spp"] = asdict(result.spp)
    if result.cpcv:
        d["cpcv"] = result.cpcv
    if result.equity_curve:
        d["equity_curve"] = [round(float(x), 6) for x in result.equity_curve]
    return d


def _serialize_pipeline(pipeline: PipelineResult) -> dict:
    """Serializa PipelineResult para JSON."""
    return {
        "task_id": pipeline.task_id,
        "status": pipeline.status,
        "phase": pipeline.phase,
        "candidates_initial": pipeline.candidates_initial,
        "candidates_remaining": pipeline.candidates_remaining,
        "results": pipeline.results,
        "pbo": pipeline.pbo,
        "error": pipeline.error,
    }
