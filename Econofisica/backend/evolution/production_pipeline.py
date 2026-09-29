"""
Alpha Factory — Production Pipeline.

Pipeline automatizado de 5 estagios que transforma genomas brutos do banco
em um portfolio validado, decorrelacionado e pronto para deploy:

  A. Smart Discovery     — busca top-N genomas por simbolo no DB
  B. Twin Removal        — remove duplicatas via correlacao de equity curves
  C. Stress Validation   — WFM + Monte Carlo + SPP (meat grinder)
  D. Portfolio Optimization — Risk Parity ou Min Variance
  E. Safety Check        — correlacao final, Sharpe esperado, Max DD projetado

Referencia: pipeline inspirado em StrategyQuant X + Marcos Lopez de Prado.
"""
import asyncio
import logging
import uuid
import numpy as np
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Dict, List, Optional

from sqlalchemy import select, and_

from backend.database.db import AsyncSessionLocal
from backend.database.models import (
    StrategyGenomeModel,
    EvolutionRun,
    SavedPortfolioModel,
)
from backend.evolution.core.genome import StrategyGenome
from backend.evolution.fitness import _evaluate_single_window
from backend.evolution.validation.robustness import (
    run_validation_pipeline,
    get_validation_status,
)
from backend.evolution.portfolio.optimizer import build_portfolio

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------

@dataclass
class GenomeCandidate:
    genome_id: str
    symbol: str
    fitness: float
    sharpe: float
    n_trades: int
    genome_dict: dict
    equity_curve: Optional[list] = None
    eliminated: bool = False
    eliminated_stage: Optional[str] = None
    eliminated_reason: Optional[str] = None
    validation_passed: Optional[bool] = None


@dataclass
class FactoryStatus:
    task_id: str
    status: str  # pending, running, done, error
    current_stage: str  # discovery, twin_removal, validation, optimization, safety_check, done
    progress_pct: float
    candidates: List[GenomeCandidate]
    survivors: List[GenomeCandidate]
    portfolio_result: Optional[dict] = None
    error: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    stage_log: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Module-level state
# ---------------------------------------------------------------------------

_factory_tasks: Dict[str, FactoryStatus] = {}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def get_factory_status(task_id: str) -> Optional[FactoryStatus]:
    """Retorna status do pipeline Alpha Factory."""
    return _factory_tasks.get(task_id)


def _log(status: FactoryStatus, msg: str) -> None:
    """Append to stage_log and emit to logger."""
    ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
    entry = f"[{ts}] {msg}"
    status.stage_log.append(entry)
    logger.info(f"[Factory {status.task_id[:8]}] {msg}")


def _serialize_candidate(c: GenomeCandidate) -> dict:
    """Serializa GenomeCandidate para JSON (converte numpy types)."""
    return {
        "genome_id": c.genome_id,
        "symbol": c.symbol,
        "fitness": float(c.fitness),
        "sharpe": float(c.sharpe),
        "n_trades": int(c.n_trades),
        "eliminated": c.eliminated,
        "eliminated_stage": c.eliminated_stage,
        "eliminated_reason": c.eliminated_reason,
        "validation_passed": c.validation_passed,
    }


def _serialize_factory_status(status: FactoryStatus) -> dict:
    """Serializa FactoryStatus inteiro para JSON."""
    return {
        "task_id": status.task_id,
        "status": status.status,
        "current_stage": status.current_stage,
        "progress_pct": round(status.progress_pct, 1),
        "candidates": [_serialize_candidate(c) for c in status.candidates],
        "survivors": [_serialize_candidate(c) for c in status.survivors],
        "portfolio_result": status.portfolio_result,
        "error": status.error,
        "started_at": status.started_at.isoformat() if status.started_at else None,
        "finished_at": status.finished_at.isoformat() if status.finished_at else None,
        "stage_log": status.stage_log,
    }


# ---------------------------------------------------------------------------
# Stage A: Smart Discovery
# ---------------------------------------------------------------------------

async def _stage_discovery(
    status: FactoryStatus,
    symbols: List[str],
    top_n: int,
    min_sharpe: float,
    min_trades: int,
) -> List[GenomeCandidate]:
    """Query DB for top-N genomes per symbol, filtered by quality."""
    status.current_stage = "discovery"
    status.progress_pct = 5.0
    _log(status, f"Stage A: buscando top-{top_n} genomas para {symbols}")

    candidates: List[GenomeCandidate] = []

    async with AsyncSessionLocal() as session:
        # Fetch ALL qualifying genomes once (much more efficient)
        stmt = (
            select(StrategyGenomeModel, EvolutionRun.symbol.label("run_symbol"))
            .join(EvolutionRun, StrategyGenomeModel.evolution_run_id == EvolutionRun.id)
            .where(
                and_(
                    EvolutionRun.status.in_(["done", "running"]),
                    StrategyGenomeModel.n_trades > min_trades,
                    StrategyGenomeModel.sharpe > min_sharpe,
                )
            )
            .order_by(StrategyGenomeModel.fitness.desc())
        )
        result = await session.execute(stmt)
        all_rows = result.all()

        _log(status, f"  DB: {len(all_rows)} genomas qualificados (sharpe>{min_sharpe}, trades>{min_trades})")

        # For each target symbol, find genomes that belong to it
        for symbol in symbols:
            symbol_candidates = []
            seen_gids = set()

            for row in all_rows:
                genome_model = row.StrategyGenomeModel
                run_symbol = row.run_symbol or ""
                genome_dict = genome_model.genome_json if isinstance(genome_model.genome_json, dict) else {}

                # Check if this genome belongs to the target symbol
                evolved_sym = genome_dict.get("_evolved_symbol", "")

                if evolved_sym:
                    # New format: _evolved_symbol is set
                    if evolved_sym != symbol:
                        continue
                else:
                    # Legacy format: check if target symbol is in the comma-separated run_symbol
                    run_symbols = [s.strip() for s in run_symbol.split(",")]
                    if symbol not in run_symbols:
                        continue

                # Dedup within this symbol (same genome_id can appear multiple times)
                if genome_model.genome_id in seen_gids:
                    continue
                seen_gids.add(genome_model.genome_id)

                symbol_candidates.append(GenomeCandidate(
                    genome_id=genome_model.genome_id,
                    symbol=symbol,
                    fitness=float(genome_model.fitness or 0.0),
                    sharpe=float(genome_model.sharpe or 0.0),
                    n_trades=int(genome_model.n_trades or 0),
                    genome_dict=genome_dict,
                ))

                if len(symbol_candidates) >= top_n:
                    break

            candidates.extend(symbol_candidates)
            _log(status, f"  {symbol}: {len(symbol_candidates)} genomas encontrados")

    if not candidates:
        raise ValueError(
            f"Nenhum genoma encontrado com sharpe>{min_sharpe} e n_trades>{min_trades} "
            f"para {symbols}"
        )

    status.progress_pct = 15.0
    _log(status, f"Stage A completo: {len(candidates)} candidatos total")
    return candidates


# ---------------------------------------------------------------------------
# Stage B: Twin Removal (Pre-Correlation Filter)
# ---------------------------------------------------------------------------

async def _stage_twin_removal(
    status: FactoryStatus,
    candidates: List[GenomeCandidate],
    days: int,
    capital: float,
    corr_threshold: float,
) -> List[GenomeCandidate]:
    """Remove genomes of same symbol with correlated equity curves."""
    status.current_stage = "twin_removal"
    status.progress_pct = 20.0
    _log(status, f"Stage B: twin removal (corr>{corr_threshold})")

    from backend.core.data.central import get_klines_central

    # Group candidates by symbol
    by_symbol: Dict[str, List[GenomeCandidate]] = {}
    for c in candidates:
        by_symbol.setdefault(c.symbol, []).append(c)

    survivors: List[GenomeCandidate] = []

    for symbol, group in by_symbol.items():
        if len(group) <= 1:
            survivors.extend(group)
            continue

        # Download data for this symbol
        df = await get_klines_central(symbol, "1h", days, ensure_download=True)
        if df is None or len(df) < 200:
            _log(status, f"  {symbol}: dados insuficientes, mantendo todos")
            survivors.extend(group)
            continue

        n = len(df)

        # Compute equity curves via _evaluate_single_window with return_equity=True
        for c in group:
            try:
                genome = StrategyGenome.from_dict(c.genome_dict)
                result = await asyncio.to_thread(
                    _evaluate_single_window,
                    genome, df, 0, n,
                    capital=capital,
                    position_size=100.0,
                    return_equity=True,
                )
                c.equity_curve = result.equity_curve
            except Exception as e:
                logger.warning(f"Equity curve failed for {c.genome_id[:8]}: {e}")
                c.equity_curve = None

        # Filter: for each pair with corr > threshold, eliminate the weaker one
        eliminated_ids = set()
        for i in range(len(group)):
            if group[i].genome_id in eliminated_ids:
                continue
            if group[i].equity_curve is None:
                continue

            for j in range(i + 1, len(group)):
                if group[j].genome_id in eliminated_ids:
                    continue
                if group[j].equity_curve is None:
                    continue

                # Compute Pearson correlation
                eq_i = np.array(group[i].equity_curve, dtype=np.float64)
                eq_j = np.array(group[j].equity_curve, dtype=np.float64)
                min_len = min(len(eq_i), len(eq_j))
                if min_len < 10:
                    continue

                corr = np.corrcoef(eq_i[-min_len:], eq_j[-min_len:])[0, 1]

                # MED-18 fix: NaN em corrcoef (equity constante/degenerada) era
                # tratado como "não twin" via continue, deixando passar duplicatas.
                # Agora tratamos NaN como |corr|=1.0 (eliminate o mais fraco).
                if not np.isfinite(corr) or abs(corr) > corr_threshold:
                    # Eliminate the one with lower fitness
                    loser = group[j] if group[i].fitness >= group[j].fitness else group[i]
                    loser.eliminated = True
                    loser.eliminated_stage = "twin_removal"
                    loser.eliminated_reason = (
                        f"corr={corr:.3f} com {group[i].genome_id[:8] if loser is group[j] else group[j].genome_id[:8]}"
                    )
                    eliminated_ids.add(loser.genome_id)

        n_eliminated = len(eliminated_ids)
        symbol_survivors = [c for c in group if c.genome_id not in eliminated_ids]
        survivors.extend(symbol_survivors)
        _log(status, f"  {symbol}: {n_eliminated} twins eliminados, {len(symbol_survivors)} sobrevivem")

    status.progress_pct = 30.0
    _log(status, f"Stage B completo: {len(survivors)} sobreviventes de {len(candidates)}")
    return survivors


# ---------------------------------------------------------------------------
# Stage C: Stress Validation (Meat Grinder)
# ---------------------------------------------------------------------------

async def _stage_validation(
    status: FactoryStatus,
    candidates: List[GenomeCandidate],
    days: int,
    capital: float,
) -> List[GenomeCandidate]:
    """Run full WFM + MC + SPP robustness pipeline on each symbol group."""
    status.current_stage = "validation"
    status.progress_pct = 35.0
    _log(status, f"Stage C: stress validation ({len(candidates)} candidatos)")

    # Group by symbol for validation
    by_symbol: Dict[str, List[GenomeCandidate]] = {}
    for c in candidates:
        by_symbol.setdefault(c.symbol, []).append(c)

    survivors: List[GenomeCandidate] = []
    total_symbols = len(by_symbol)
    symbols_done = 0

    for symbol, group in by_symbol.items():
        sub_task_id = f"factory_val_{status.task_id[:8]}_{symbol}"
        genome_dicts = [c.genome_dict for c in group]

        _log(status, f"  {symbol}: lancando validacao de {len(group)} genomas")

        # Launch validation pipeline
        await run_validation_pipeline(
            task_id=sub_task_id,
            genomes=genome_dicts,
            symbol=symbol,
            days=days,
            capital=capital,
        )

        # Poll for completion (timeout: 30 minutes)
        poll_count = 0
        max_polls = 360
        while True:
            val_status = get_validation_status(sub_task_id)
            if val_status is None:
                _log(status, f"  {symbol}: validation status not found, skipping")
                break
            if val_status.status in ("done", "error"):
                break
            poll_count += 1
            if poll_count >= max_polls:
                _log(status, f"  {symbol}: validation timeout after {max_polls * 5}s")
                val_status.status = "error"
                val_status.error = "timeout after 30 minutes"
                break
            await asyncio.sleep(5)

        if val_status is None or val_status.status == "error":
            error_msg = val_status.error if val_status else "unknown"
            _log(status, f"  {symbol}: validacao falhou: {error_msg}")
            for c in group:
                c.eliminated = True
                c.eliminated_stage = "validation"
                c.eliminated_reason = f"pipeline error: {error_msg}"
            continue

        # Match results back to candidates
        passing_genome_ids = set()
        for r in val_status.results:
            if r.get("overall_passes", False):
                passing_genome_ids.add(r.get("genome_id", ""))

        for c in group:
            # Match by genome_id prefix (validation may use StrategyGenome.from_dict which generates new IDs)
            genome = StrategyGenome.from_dict(c.genome_dict)
            if genome.genome_id in passing_genome_ids or c.genome_id in passing_genome_ids:
                c.validation_passed = True
                survivors.append(c)
            else:
                c.eliminated = True
                c.eliminated_stage = "validation"
                c.eliminated_reason = "falhou WFM/MC/SPP"
                c.validation_passed = False

        symbols_done += 1
        pct = 35.0 + (30.0 * symbols_done / max(total_symbols, 1))
        status.progress_pct = pct
        _log(status, f"  {symbol}: {len([c for c in group if c.validation_passed])} passaram validacao")

    status.progress_pct = 65.0
    _log(status, f"Stage C completo: {len(survivors)} sobreviventes")
    return survivors


# ---------------------------------------------------------------------------
# Stage D: Portfolio Optimization
# ---------------------------------------------------------------------------

async def _stage_optimization(
    status: FactoryStatus,
    candidates: List[GenomeCandidate],
    days: int,
    capital: float,
    method: str,
) -> dict:
    """Compute optimal weights using portfolio optimization."""
    status.current_stage = "optimization"
    status.progress_pct = 70.0

    # Check diversification: need at least 2 symbols
    symbols_present = set(c.symbol for c in candidates)
    if len(symbols_present) < 2:
        raise ValueError(
            f"Diversidade Insuficiente: apenas {len(symbols_present)} simbolo(s) "
            f"sobreviveram ({symbols_present}). Necessario >= 2."
        )

    _log(status, f"Stage D: otimizacao {method} com {len(candidates)} genomas de {len(symbols_present)} simbolos")

    from backend.core.data.central import get_klines_central

    # Build returns_dict: best genome per symbol -> equity curve -> returns
    # Pick best candidate per symbol (highest fitness)
    best_per_symbol: Dict[str, GenomeCandidate] = {}
    for c in candidates:
        if c.symbol not in best_per_symbol or c.fitness > best_per_symbol[c.symbol].fitness:
            best_per_symbol[c.symbol] = c

    returns_dict: Dict[str, np.ndarray] = {}

    for symbol, c in best_per_symbol.items():
        # Use equity curve if already computed, otherwise recompute
        if c.equity_curve and len(c.equity_curve) > 10:
            eq = np.array(c.equity_curve, dtype=np.float64)
        else:
            df = await get_klines_central(symbol, "1h", days, ensure_download=True)
            if df is None or len(df) < 200:
                _log(status, f"  {symbol}: dados insuficientes para otimizacao, skip")
                continue

            genome = StrategyGenome.from_dict(c.genome_dict)
            result = await asyncio.to_thread(
                _evaluate_single_window,
                genome, df, 0, len(df),
                capital=capital,
                position_size=100.0,
                return_equity=True,
            )
            if result.equity_curve and len(result.equity_curve) > 10:
                eq = np.array(result.equity_curve, dtype=np.float64)
            else:
                _log(status, f"  {symbol}: equity curve vazia, skip")
                continue

        # Convert equity to returns
        returns = np.diff(eq) / np.where(eq[:-1] != 0, eq[:-1], 1.0)
        returns = returns[np.isfinite(returns)]
        if len(returns) > 10:
            returns_dict[symbol] = returns

    if len(returns_dict) < 2:
        raise ValueError(
            f"Diversidade Insuficiente: apenas {len(returns_dict)} simbolo(s) "
            f"com retornos validos. Necessario >= 2."
        )

    # Run portfolio optimization
    portfolio = await asyncio.to_thread(
        build_portfolio,
        returns_dict,
        method=method,
        capital=capital,
    )

    # Serialize result (convert numpy types)
    portfolio_dict = {
        "weights": {k: float(v) for k, v in portfolio.weights.items()},
        "portfolio_sharpe": float(portfolio.portfolio_sharpe),
        "portfolio_return": float(portfolio.portfolio_return),
        "portfolio_volatility": float(portfolio.portfolio_volatility),
        "max_drawdown": float(portfolio.max_drawdown),
        "diversification_ratio": float(portfolio.diversification_ratio),
        "correlation_matrix": portfolio.correlation_matrix,
        "method": method,
        "capital": float(capital),
        "n_symbols": len(returns_dict),
        "symbols": list(returns_dict.keys()),
    }

    status.progress_pct = 85.0
    _log(status, f"Stage D completo: {method} weights={portfolio.weights}")
    return portfolio_dict


# ---------------------------------------------------------------------------
# Stage E: Final Safety Check
# ---------------------------------------------------------------------------

def _stage_safety_check(
    status: FactoryStatus,
    portfolio_result: dict,
) -> dict:
    """Final correlation and safety check on the portfolio."""
    status.current_stage = "safety_check"
    status.progress_pct = 90.0

    corr_matrix = portfolio_result.get("correlation_matrix", {})
    sharpe = portfolio_result.get("portfolio_sharpe", 0.0)
    max_dd = portfolio_result.get("max_drawdown", 0.0)
    div_ratio = portfolio_result.get("diversification_ratio", 1.0)

    # Compute max off-diagonal correlation
    max_corr = 0.0
    symbols = list(corr_matrix.keys())
    for i, si in enumerate(symbols):
        for j, sj in enumerate(symbols):
            if i != j:
                c = abs(corr_matrix.get(si, {}).get(sj, 0.0))
                max_corr = max(max_corr, c)

    # Safety warnings
    warnings = []
    if max_corr > 0.80:
        warnings.append(f"Alta correlacao entre ativos (max={max_corr:.2f})")
    if sharpe < 1.0:
        warnings.append(f"Sharpe do portfolio baixo ({sharpe:.2f})")
    if max_dd > 25.0:
        warnings.append(f"Max drawdown projetado alto ({max_dd:.1f}%)")
    if div_ratio < 1.1:
        warnings.append(f"Baixa diversificacao (ratio={div_ratio:.2f})")

    portfolio_result["safety_check"] = {
        "max_cross_correlation": float(max_corr),
        "expected_sharpe": float(sharpe),
        "projected_max_drawdown": float(max_dd),
        "diversification_ratio": float(div_ratio),
        "warnings": warnings,
        "passed": len(warnings) == 0,
    }

    status.progress_pct = 95.0
    _log(status, f"Stage E: safety_check max_corr={max_corr:.2f}, warnings={len(warnings)}")
    return portfolio_result


# ---------------------------------------------------------------------------
# Main Entry Point
# ---------------------------------------------------------------------------

async def run_factory(
    task_id: str,
    symbols: List[str],
    top_n: int = 5,
    days: int = 360,
    method: str = "risk_parity",
    capital: float = 1000.0,
    min_sharpe: float = 2.0,
    min_trades: int = 30,
    corr_threshold: float = 0.90,
) -> None:
    """
    Executa o pipeline Alpha Factory completo.

    Atualiza _factory_tasks[task_id] conforme progride pelos 5 estagios.

    Args:
        task_id: ID unico desta execucao
        symbols: Lista de simbolos (ex: ["BTCUSDT", "ETHUSDT", "SOLUSDT"])
        top_n: Numero de genomas por simbolo no Stage A
        days: Dias de historico para avaliacao
        method: Metodo de otimizacao ("risk_parity" ou "min_variance")
        capital: Capital total do portfolio
        min_sharpe: Sharpe minimo no Stage A
        min_trades: Trades minimos no Stage A
        corr_threshold: Limiar de correlacao para twin removal
    """
    status = FactoryStatus(
        task_id=task_id,
        status="running",
        current_stage="discovery",
        progress_pct=0.0,
        candidates=[],
        survivors=[],
        started_at=datetime.now(timezone.utc),
    )
    if len(_factory_tasks) > 100:
        keys = list(_factory_tasks.keys())[:50]
        for k in keys:
            del _factory_tasks[k]

    _factory_tasks[task_id] = status

    try:
        # Stage A: Smart Discovery
        candidates = await _stage_discovery(
            status, symbols, top_n, min_sharpe, min_trades
        )
        status.candidates = candidates

        # Stage B: Twin Removal
        survivors_b = await _stage_twin_removal(
            status, candidates, days, capital, corr_threshold
        )

        # Stage C: Stress Validation
        survivors_c = await _stage_validation(
            status, survivors_b, days, capital
        )

        if not survivors_c:
            raise ValueError(
                "Nenhum genoma sobreviveu a validacao. "
                "Pipeline encerrado sem portfolio."
            )

        # Stage D: Portfolio Optimization
        portfolio_result = await _stage_optimization(
            status, survivors_c, days, capital, method
        )

        # Stage E: Safety Check
        portfolio_result = _stage_safety_check(status, portfolio_result)

        # Finalize
        status.survivors = survivors_c
        status.portfolio_result = portfolio_result
        status.current_stage = "done"
        status.status = "done"
        status.progress_pct = 100.0
        status.finished_at = datetime.now(timezone.utc)

        _log(
            status,
            f"Pipeline completo: {len(survivors_c)} genomas, "
            f"{len(portfolio_result.get('symbols', []))} simbolos, "
            f"Sharpe={portfolio_result.get('portfolio_sharpe', 0):.2f}"
        )

    except Exception as e:
        logger.error(f"[Factory {task_id[:8]}] Erro fatal: {e}", exc_info=True)
        status.status = "error"
        status.error = str(e)
        status.finished_at = datetime.now(timezone.utc)
        _log(status, f"ERRO: {e}")


# ---------------------------------------------------------------------------
# Deploy Helper
# ---------------------------------------------------------------------------

async def deploy_factory_result(task_id: str, portfolio_name: str) -> dict:
    """
    Cria um SavedPortfolio a partir dos resultados do factory.

    Retorna info necessaria para iniciar robos em shadow mode.

    Args:
        task_id: ID do factory pipeline concluido
        portfolio_name: Nome para o portfolio salvo

    Returns:
        dict com portfolio_id, genome_ids, weights e info de deploy
    """
    status = _factory_tasks.get(task_id)
    if status is None:
        raise ValueError(f"Factory task {task_id} nao encontrado")
    if status.status != "done":
        raise ValueError(f"Factory task {task_id} nao esta concluido (status={status.status})")
    if status.portfolio_result is None:
        raise ValueError(f"Factory task {task_id} nao tem resultado de portfolio")

    portfolio_result = status.portfolio_result
    weights = portfolio_result.get("weights", {})
    symbols = portfolio_result.get("symbols", [])

    # Collect genome IDs of survivors (best genome per symbol only)
    best_per_symbol: Dict[str, GenomeCandidate] = {}
    for c in status.survivors:
        if c.symbol in weights:
            if c.symbol not in best_per_symbol or c.fitness > best_per_symbol[c.symbol].fitness:
                best_per_symbol[c.symbol] = c

    genome_ids = []
    genome_weights = {}
    for sym, c in best_per_symbol.items():
        genome_ids.append(c.genome_id)
        genome_weights[c.genome_id] = float(weights[sym])

    # Save to DB
    portfolio_id = str(uuid.uuid4())
    async with AsyncSessionLocal() as session:
        portfolio = SavedPortfolioModel(
            id=portfolio_id,
            name=portfolio_name,
            genome_ids=genome_ids,
            weights=genome_weights,
            method=portfolio_result.get("method", "risk_parity"),
        )
        session.add(portfolio)
        await session.commit()

    logger.info(
        f"[Factory {task_id[:8]}] Portfolio '{portfolio_name}' salvo: "
        f"id={portfolio_id}, {len(genome_ids)} genomas"
    )

    return {
        "portfolio_id": portfolio_id,
        "portfolio_name": portfolio_name,
        "genome_ids": genome_ids,
        "weights": genome_weights,
        "symbols": symbols,
        "portfolio_sharpe": float(portfolio_result.get("portfolio_sharpe", 0.0)),
        "max_drawdown": float(portfolio_result.get("max_drawdown", 0.0)),
        "safety_check": portfolio_result.get("safety_check", {}),
        "ready_for_shadow": True,
    }
