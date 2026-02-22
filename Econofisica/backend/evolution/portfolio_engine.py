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

from backend.evolution.engine import run_evolution, get_evolution_status, get_best_genomes, EvoStatus
from backend.evolution.genome import StrategyGenome
from backend.evolution.fitness import _evaluate_single_window, FitnessResult
from backend.evolution.walk_forward import WalkForwardConfig
from backend.evolution.portfolio_optimizer import build_portfolio, PortfolioResult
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
    error: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None

    def to_dict(self) -> dict:
        return asdict(self)

def _extract_equity_returns(genome, df, start_idx, end_idx, capital, position_size):
    result = _evaluate_single_window(genome, df, start_idx, end_idx, capital, position_size)
    n_bars = max(end_idx - start_idx, 1)
    if result.n_trades == 0: return np.zeros(n_bars)
    daily_ret = (1 + result.total_return_pct/100.0)**(1.0/n_bars) - 1
    rets = np.full(n_bars, daily_ret)
    noise = result.max_drawdown/100.0 * 0.1
    return rets + np.random.normal(0, max(noise, 0.001), n_bars)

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
        from backend.core.data.central import get_klines_central
        symbols_data_5m = {}
        for symbol in symbols:
            status.symbol_status[symbol] = "downloading"
            # Carrega base 5m para possibilitar MTF interno (15m + 4h)
            df = await get_klines_central(symbol, "5m", days, ensure_download=True)
            if df is not None and len(df) >= 1000:
                symbols_data_5m[symbol] = df
                status.symbol_status[symbol] = "pending"
            else:
                status.symbol_status[symbol] = "error"

        # Evolução
        status.status = "evolving"
        for symbol in [s for s in symbols if status.symbol_status[s] != "error"]:
            status.symbol_status[symbol] = "running"
            evo_id = str(uuid.uuid4())
            status.symbol_task_ids[symbol] = evo_id
            
            # Chama run_evolution passando a base 5m (ela cuidará do resample MTF)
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
            else: status.symbol_status[symbol] = "error"

        # Comparativo de Métodos
        status.status = "optimizing"
        successful = [s for s in symbols if status.symbol_status[s] == "done"]
        if len(successful) < 2:
            status.status = "error"; status.error = "Moedas insuficientes"; return

        rets_dict = {}
        for s in successful:
            g = StrategyGenome.from_dict(status.best_genomes_per_symbol[s][0]["genome"])
            # Para otimização de pesos, usamos o timeframe operacional (resample da base 5m)
            df_base = symbols_data_5m[s]
            df_test = df_base.resample(f"{TIMEFRAME_MINUTES.get(timeframe, 60)}min").agg({
                "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
            }).dropna()
            
            # Nota: Otimizador de portfólio ainda usa avaliação single-TF para velocidade nos pesos
            rets_dict[s] = _extract_equity_returns(g, df_test, int(len(df_test)*0.7), len(df_test), capital, position_size)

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
        status.status = "error"; status.error = str(e)

def get_portfolio_status(task_id: str) -> Optional[PortfolioEvoStatus]:
    return _active_portfolio_evolutions.get(task_id)

def cancel_portfolio_evolution(task_id: str) -> bool:
    st = _active_portfolio_evolutions.get(task_id)
    if not st: return False
    from backend.evolution.engine import cancel_evolution
    for sid, tid in st.symbol_task_ids.items():
        if st.symbol_status.get(sid) == "running": cancel_evolution(tid)
    st.status = "error"; st.error = "Cancelado"
    return True
