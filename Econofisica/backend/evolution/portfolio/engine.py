"""
Portfolio Evolution Engine (Multi-Method Optimization).

Evolui estratégias para múltiplas moedas e calcula todos os métodos de portfólio.
"""
import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Optional, Callable, List, Dict
from dataclasses import dataclass, field, asdict

import numpy as np

from backend.evolution.core.engine import run_evolution, get_evolution_status, get_best_genomes, EvoStatus
from backend.evolution.core.genome import StrategyGenome
from backend.evolution.fitness import _evaluate_single_window, _evaluate_single_window_fast, FitnessResult
from backend.evolution.validation.walk_forward import WalkForwardConfig
from backend.evolution.portfolio.optimizer import build_portfolio, PortfolioResult
from backend.core.data.central import TIMEFRAME_MINUTES

logger = logging.getLogger(__name__)

# Estado global
_active_portfolio_evolutions: dict = {}

@dataclass
class PortfolioEvoStatus:
    task_id: str = ""
    status: str = "pending"
    symbols: List[str] = field(default_factory=list)
    symbol_status: Dict[str, str] = field(default_factory=dict)
    symbol_task_ids: Dict[str, str] = field(default_factory=dict)
    symbol_best_fitness: Dict[str, float] = field(default_factory=dict)
    symbol_generation: Dict[str, int] = field(default_factory=dict)
    total_generations: int = 0
    portfolio_result: Optional[dict] = None # Melhor resultado
    comparison: Dict[str, dict] = field(default_factory=dict) # Comparativo de métodos
    best_genomes_per_symbol: Dict[str, list] = field(default_factory=dict)
    symbol_validation: Dict[str, dict] = field(default_factory=dict)  # Sprint 10: auto-validation results
    error: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None

    def to_dict(self) -> dict:
        return asdict(self)

async def _validate_evolved_genomes(
    status: PortfolioEvoStatus,
    symbols_results: Dict[str, list],
    capital: float,
    position_size: float,
    days: int = 180,
) -> Dict[str, dict]:
    """
    Validate top genomes for each symbol using WFM + MC + SPP + Reality Check.

    Sprint 10: Automatic post-evolution validation. Runs after all per-coin
    evolutions complete and before portfolio optimization.

    Returns dict of {symbol: {initial, passed, genomes, error?}}.
    Wrapped in try/except per symbol so one failure doesn't block others.
    """
    from backend.evolution.validation.robustness import run_validation_pipeline, get_validation_status, _active_validations

    status.status = "validating"
    validation_results: Dict[str, dict] = {}

    for symbol, top_genomes in symbols_results.items():
        if not top_genomes:
            continue

        candidates = top_genomes[:3]
        val_task_id = f"val_{symbol}_{status.task_id[:8]}"

        try:
            # Format genomes for validation pipeline (expects list of dicts)
            genome_dicts = []
            for g in candidates:
                gd = g.get("genome", g)
                if "genome_id" not in gd and "genome_id" in g:
                    gd["genome_id"] = g["genome_id"]
                genome_dicts.append(gd)

            logger.info(
                f"[Portfolio {status.task_id[:8]}] Validating {len(genome_dicts)} genomes for {symbol}..."
            )

            await run_validation_pipeline(
                task_id=val_task_id,
                genomes=genome_dicts,
                symbol=symbol,
                days=days,
                capital=capital,
                position_size=position_size,
            )

            # Get results from the validation pipeline
            val_status = get_validation_status(val_task_id)
            if val_status and val_status.status == "done":
                passed = [
                    g for g in (val_status.results or [])
                    if g.get("overall_passes", False)
                ]
                validation_results[symbol] = {
                    "initial": len(candidates),
                    "passed": len(passed),
                    "genomes": passed,
                    "phase": val_status.phase,
                }
                logger.info(
                    f"[Portfolio {status.task_id[:8]}] {symbol}: "
                    f"{len(passed)}/{len(candidates)} genomes passed validation"
                )
            else:
                err = val_status.error if val_status else "Unknown error"
                logger.warning(f"[Portfolio {status.task_id[:8]}] Validation error for {symbol}: {err}")
                validation_results[symbol] = {
                    "initial": len(candidates),
                    "passed": 0,
                    "genomes": [],
                    "error": err,
                }

        except Exception as e:
            logger.warning(f"[Portfolio {status.task_id[:8]}] Validation failed for {symbol}: {e}")
            validation_results[symbol] = {
                "initial": len(candidates),
                "passed": 0,
                "genomes": [],
                "error": str(e),
            }

    status.symbol_validation = validation_results
    return validation_results


def _extract_equity_returns(
    genome,
    df,
    start_idx,
    end_idx,
    capital,
    position_size,
    symbol: str = "",
    fee_rate: Optional[float] = None,
    global_physics_cache: Optional[dict] = None,
):
    """Extract per-bar log-returns from actual equity curve (mark-to-market).

    HIGH-03 fix (2026-04-16):
      Was calling the slow Python path `_evaluate_single_window` without
      `fee_rate` or `global_physics_cache`, so the equity curve fed into the
      portfolio optimizer didn't match what the evolution DE used to score
      genomes. Result: portfolio weights were chosen against fee-free returns,
      systematically over-weighting high-frequency strategies whose live P&L
      would be worse.

      Now uses the SAME fast Numba path as evolution, with the same fee_rate
      (defaults to the evolution default if None) and optional physics cache.
    """
    result = _evaluate_single_window_fast(
        genome, df, start_idx, end_idx, capital, position_size,
        return_equity=True,
        fee_rate=fee_rate,
        global_physics_cache=global_physics_cache,
    )
    n_bars = max(end_idx - start_idx, 1)
    if result.n_trades == 0 or not result.equity_curve or len(result.equity_curve) < 2:
        return np.zeros(n_bars)
    eq = np.array(result.equity_curve, dtype=float)
    eq = np.maximum(eq, 1e-10)  # Guard against zero/negative
    return np.diff(np.log(eq))  # Log-returns from real equity curve

async def run_portfolio_evolution(
    task_id: str,
    symbols: List[str],
    timeframe: str,
    days: int = 30,
    population_size: int = 20,
    generations: int = 30,
    capital: float = 1000.0,
    position_size: float = 100.0,
    portfolio_method: str = "risk_parity", # Ignorado em favor do comparativo global
    wf_config: Optional[WalkForwardConfig] = None,
    db_save_fn: Optional[Callable] = None,
    db_save_portfolio_fn: Optional[Callable] = None,
) -> None:
    status = PortfolioEvoStatus(task_id=task_id, status="downloading", symbols=symbols, total_generations=generations, started_at=datetime.now(timezone.utc))
    for s in symbols:
        status.symbol_status[s] = "pending"
        status.symbol_best_fitness[s] = -999.0
    _active_portfolio_evolutions[task_id] = status

    try:
        logger.info(f"[Portfolio {task_id[:8]}] Iniciando download de {len(symbols)} moedas: {symbols}")
        from backend.core.data.central import get_klines_central
        symbols_data_5m = {}
        for symbol in symbols:
            status.symbol_status[symbol] = "downloading"
            logger.info(f"[Portfolio {task_id[:8]}] Baixando {symbol} ({days}d, 5m)...")
            # Carrega base 5m para possibilitar MTF interno (15m + 4h)
            df = await get_klines_central(symbol, "5m", days, ensure_download=True)
            if df is not None and len(df) >= 1000:
                symbols_data_5m[symbol] = df
                status.symbol_status[symbol] = "pending"
                logger.info(f"[Portfolio {task_id[:8]}] {symbol}: {len(df)} candles carregados")
            else:
                status.symbol_status[symbol] = "error"
                logger.warning(f"[Portfolio {task_id[:8]}] {symbol}: dados insuficientes (df={'None' if df is None else len(df)})")

        # Evolução (paralela: até 4 moedas simultâneas via asyncio.gather)
        status.status = "evolving"
        valid_symbols = [s for s in symbols if status.symbol_status[s] != "error"]
        logger.info(f"[Portfolio {task_id[:8]}] Download completo. Válidas: {valid_symbols} ({len(valid_symbols)}/{len(symbols)})")

        async def _evolve_one(symbol: str):
            """Evolui uma moeda e atualiza status."""
            status.symbol_status[symbol] = "running"
            evo_id = str(uuid.uuid4())
            status.symbol_task_ids[symbol] = evo_id
            try:
                await run_evolution(
                    evo_id, symbols_data_5m[symbol], symbol, timeframe,
                    population_size, generations, capital, position_size,
                    db_save_fn=db_save_fn, wf_config=wf_config
                )
                evo_st = get_evolution_status(evo_id)
                if evo_st and evo_st.status == "done":
                    status.symbol_status[symbol] = "done"
                    status.symbol_best_fitness[symbol] = evo_st.best_fitness
                    status.best_genomes_per_symbol[symbol] = get_best_genomes(evo_id, top_n=5)
                else:
                    status.symbol_status[symbol] = "error"
            except Exception as e:
                logger.error(f"[Portfolio] Erro evoluindo {symbol}: {e}")
                status.symbol_status[symbol] = "error"

        # Executa em batches de até 4 moedas concorrentes
        # (limita uso de memória; cada evo consome ~500MB+ com datasets grandes)
        import os
        # 2 coins concorrentes: cada usa ThreadPoolExecutor com N cores
        # Total threads ≈ 2 × cpu_count → todos os cores ocupados
        max_concurrent = min(2, max(1, os.cpu_count() or 2))
        for batch_start in range(0, len(valid_symbols), max_concurrent):
            batch = valid_symbols[batch_start:batch_start + max_concurrent]
            await asyncio.gather(*[_evolve_one(s) for s in batch])

        # Sprint 10: Automatic post-evolution validation (WFM + MC + SPP)
        successful = [s for s in symbols if status.symbol_status[s] == "done"]
        if len(successful) < 2:
            status.status = "error"; status.error = "Moedas insuficientes"; return

        # Build symbols_results for validation
        symbols_results_for_val = {
            s: status.best_genomes_per_symbol.get(s, [])
            for s in successful
        }

        try:
            validation_results = await _validate_evolved_genomes(
                status=status,
                symbols_results=symbols_results_for_val,
                capital=capital,
                position_size=position_size,
                days=days,
            )

            # Task 2: Filter to only include symbols with at least 1 validated genome
            valid_symbols_set = {
                s for s, v in validation_results.items() if v.get("passed", 0) > 0
            }

            if len(valid_symbols_set) < 2:
                # Graceful degradation: warn but proceed with all successful symbols
                logger.warning(
                    f"[Portfolio {task_id[:8]}] Only {len(valid_symbols_set)} symbols passed validation "
                    f"(minimum 2). Proceeding with all {len(successful)} evolved symbols for portfolio "
                    f"construction (validation results stored for reference)."
                )
                # Do NOT filter — use all successful symbols so pipeline doesn't break
            else:
                # Only use validated symbols for portfolio
                pre_count = len(successful)
                successful = [s for s in successful if s in valid_symbols_set]
                logger.info(
                    f"[Portfolio {task_id[:8]}] Filtered to {len(successful)}/{pre_count} "
                    f"validated symbols: {successful}"
                )

        except Exception as e:
            logger.warning(
                f"[Portfolio {task_id[:8]}] Validation step failed ({e}). "
                f"Proceeding with unvalidated genomes (graceful degradation)."
            )
            status.symbol_validation = {"_error": str(e)}

        # Comparativo de Métodos
        status.status = "optimizing"

        # P5: Multi-genoma por coin (Top-K ensemble, Ernie Chan: neutralização de riscos)
        # Em vez de 1 genoma/coin, usa top-K genomas diversificados (correlação < 0.95)
        _TOP_K = 3
        _CORR_THRESHOLD = 0.95
        rets_dict = {}
        for s in successful:
            df_base = symbols_data_5m[s]
            df_test = df_base.resample(f"{TIMEFRAME_MINUTES.get(timeframe, 60)}min").agg({
                "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
            }).dropna()
            test_start = int(len(df_test) * 0.7)
            test_end = len(df_test)

            # Extrai retornos dos top-K genomas
            candidate_returns = []
            for gi, gdict in enumerate(status.best_genomes_per_symbol[s][:_TOP_K * 2]):
                g = StrategyGenome.from_dict(gdict["genome"])
                rets = _extract_equity_returns(g, df_test, test_start, test_end, capital, position_size, symbol=s)
                candidate_returns.append((gi, rets))

            # Filtro de correlação: só adiciona genomas diversificados
            # MED-18 fix: NaN em corrcoef (retornos constantes/degenerados) costumava
            # passar como "não correlacionado" (abs(NaN)>0.95 == False), permitindo
            # genomas duplicados no ensemble. Tratamos NaN como máxima correlação.
            selected = []
            for gi, rets in candidate_returns:
                if not selected:
                    selected.append((gi, rets))
                    continue
                too_correlated = False
                for _, prev_rets in selected:
                    min_len = min(len(rets), len(prev_rets))
                    if min_len <= 10:
                        too_correlated = True  # sample muito curto — conservador
                        break
                    corr = float(np.corrcoef(rets[:min_len], prev_rets[:min_len])[0, 1])
                    if not np.isfinite(corr) or abs(corr) > _CORR_THRESHOLD:
                        too_correlated = True
                        break
                if not too_correlated:
                    selected.append((gi, rets))
                if len(selected) >= _TOP_K:
                    break

            # Adiciona ao returns_dict com sufixo _v0, _v1, etc.
            for vi, (gi, rets) in enumerate(selected):
                key = f"{s}_v{vi}" if len(selected) > 1 else s
                rets_dict[key] = rets

            logger.info(
                f"[Portfolio {task_id[:8]}] {s}: {len(selected)} genomas "
                f"(de {len(candidate_returns)} candidatos, corr_threshold={_CORR_THRESHOLD})"
            )

        methods = ["equal", "inverse_variance", "risk_parity", "min_variance"]
        best_sharpe = -999
        for m in methods:
            p = build_portfolio(rets_dict, method=m, capital=capital)
            res = {
                "weights": p.weights, "portfolio_sharpe": p.portfolio_sharpe,
                "portfolio_return": p.portfolio_return, "portfolio_volatility": p.portfolio_volatility,
                "max_drawdown": p.max_drawdown, "diversification": p.diversification_ratio,
                "correlation_matrix": p.correlation_matrix, "method_label": m.replace("_", " ").title(),
                "method": m
            }
            status.comparison[m] = res
            if p.portfolio_sharpe > best_sharpe:
                best_sharpe = p.portfolio_sharpe
                status.portfolio_result = res

        status.status = "done"
        status.finished_at = datetime.now(timezone.utc)
        if db_save_portfolio_fn: await db_save_portfolio_fn(task_id, status.portfolio_result, successful)

    except Exception as e:
        logger.error(f"[Portfolio {task_id[:8]}] Erro fatal: {e}", exc_info=True)
        status.status = "error"; status.error = str(e)

def get_portfolio_status(task_id: str) -> Optional[PortfolioEvoStatus]:
    return _active_portfolio_evolutions.get(task_id)

def cancel_portfolio_evolution(task_id: str) -> bool:
    st = _active_portfolio_evolutions.get(task_id)
    if not st: return False
    from backend.evolution.core.engine import cancel_evolution
    for sid, tid in st.symbol_task_ids.items():
        if st.symbol_status.get(sid) == "running": cancel_evolution(tid)
    st.status = "error"; st.error = "Cancelado"
    return True
