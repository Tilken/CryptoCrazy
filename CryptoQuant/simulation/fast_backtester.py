"""
Fast Backtester - Backtester Ultra-Rápido com Numpy Puro

Implementação vetorizada sem dependências pesadas (VectorBT).
Usado para avaliação de fitness durante evolução genética.
VectorBT é usado apenas para validação final.

Performance: ~100x mais rápido que VectorBT para avaliações simples.
"""

import numpy as np
from typing import Dict, Tuple, Optional
from dataclasses import dataclass

# Numba JIT with graceful fallback
try:
    from numba import jit
except ImportError:
    def jit(*args, **kwargs):
        def decorator(func):
            return func
        return decorator


@dataclass
class FastMetrics:
    """Métricas de performance do backtest."""
    total_return: float
    sharpe_ratio: float
    max_drawdown: float
    win_rate: float
    num_trades: int
    profit_factor: float
    avg_trade_return: float
    
    def to_dict(self) -> Dict:
        return {
            'total_return': self.total_return,
            'sharpe_ratio': self.sharpe_ratio,
            'max_drawdown': self.max_drawdown,
            'win_rate': self.win_rate,
            'num_trades': self.num_trades,
            'profit_factor': self.profit_factor,
            'avg_trade_return': self.avg_trade_return
        }


@jit(nopython=True, cache=True)
def _calculate_returns(
    prices: np.ndarray,
    entries: np.ndarray,
    exits: np.ndarray,
    fees: float = 0.0005
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Calcula retornos de trades de forma vetorizada.
    
    Returns:
        trade_returns: array de retornos por trade
        trade_entries: índices de entrada
        trade_exits: índices de saída
    """
    n = len(prices)
    
    # Listas para armazenar trades
    max_trades = n // 2  # Máximo possível de trades
    trade_returns = np.zeros(max_trades)
    trade_entries = np.zeros(max_trades, dtype=np.int64)
    trade_exits = np.zeros(max_trades, dtype=np.int64)
    
    in_position = False
    entry_price = 0.0
    entry_idx = 0
    trade_count = 0
    
    for i in range(n):
        if not in_position and entries[i]:
            # Entrada
            in_position = True
            entry_price = prices[i] * (1 + fees)  # Custo de entrada
            entry_idx = i
        elif in_position and (exits[i] or i == n - 1):
            # Saída
            exit_price = prices[i] * (1 - fees)  # Custo de saída
            ret = (exit_price - entry_price) / entry_price
            
            if trade_count < max_trades:
                trade_returns[trade_count] = ret
                trade_entries[trade_count] = entry_idx
                trade_exits[trade_count] = i
                trade_count += 1
            
            in_position = False
    
    return trade_returns[:trade_count], trade_entries[:trade_count], trade_exits[:trade_count]


@jit(nopython=True, cache=True)
def _calculate_equity_curve(
    prices: np.ndarray,
    entries: np.ndarray,
    exits: np.ndarray,
    fees: float = 0.0005
) -> np.ndarray:
    """
    Calcula curva de equity.
    """
    n = len(prices)
    equity = np.ones(n)
    
    in_position = False
    entry_price = 0.0
    position_equity = 1.0
    
    for i in range(n):
        if not in_position and entries[i]:
            in_position = True
            entry_price = prices[i] * (1 + fees)
            position_equity = equity[i-1] if i > 0 else 1.0
        
        if in_position:
            current_return = (prices[i] - entry_price) / entry_price
            equity[i] = position_equity * (1 + current_return)
            
            if exits[i] or i == n - 1:
                # Aplica fee de saída
                equity[i] *= (1 - fees)
                in_position = False
        else:
            equity[i] = equity[i-1] if i > 0 else 1.0
    
    return equity


@jit(nopython=True, cache=True)
def _calculate_max_drawdown(equity: np.ndarray) -> float:
    """Calcula máximo drawdown."""
    peak = equity[0]
    max_dd = 0.0
    
    for i in range(len(equity)):
        if equity[i] > peak:
            peak = equity[i]
        if peak > 1e-20:  # evita divisão por zero
            dd = (peak - equity[i]) / peak
            if dd > max_dd:
                max_dd = dd
    
    return -max_dd  # Negativo por convenção


@jit(nopython=True, cache=True)
def _calculate_sharpe(returns: np.ndarray, risk_free: float = 0.0) -> float:
    """Calcula Sharpe Ratio anualizado."""
    if len(returns) < 2:
        return 0.0
    
    mean_ret = np.mean(returns)
    std_ret = np.std(returns)
    
    if std_ret == 0 or np.isnan(std_ret):
        return 0.0
    
    # Assume 252 dias de trading por ano
    annualized = np.sqrt(252) * (mean_ret - risk_free) / std_ret
    
    return annualized


def fast_backtest(
    prices: np.ndarray,
    entries: np.ndarray,
    exits: np.ndarray,
    fees: float = 0.0005
) -> FastMetrics:
    """
    Executa backtest rápido e retorna métricas.
    
    Args:
        prices: Array de preços (close)
        entries: Array booleano de sinais de entrada
        exits: Array booleano de sinais de saída
        fees: Taxa por trade (default 0.05%)
        
    Returns:
        FastMetrics com resultados
    """
    # Garante tipos corretos
    prices = np.asarray(prices, dtype=np.float64)
    entries = np.asarray(entries, dtype=np.bool_)
    exits = np.asarray(exits, dtype=np.bool_)
    
    # Calcula retornos por trade
    trade_returns, trade_entries, trade_exits = _calculate_returns(
        prices, entries, exits, fees
    )
    
    num_trades = len(trade_returns)
    
    if num_trades == 0:
        return FastMetrics(
            total_return=0.0,
            sharpe_ratio=0.0,
            max_drawdown=0.0,
            win_rate=0.0,
            num_trades=0,
            profit_factor=0.0,
            avg_trade_return=0.0
        )
    
    # Calcula equity curve
    equity = _calculate_equity_curve(prices, entries, exits, fees)
    
    # Métricas
    total_return = equity[-1] - 1.0
    max_drawdown = _calculate_max_drawdown(equity)
    
    # Daily returns para Sharpe
    daily_returns = np.diff(equity) / equity[:-1]
    sharpe = _calculate_sharpe(daily_returns)
    
    # Win rate
    wins = np.sum(trade_returns > 0)
    win_rate = wins / num_trades if num_trades > 0 else 0.0
    
    # Profit factor
    gross_profit = np.sum(trade_returns[trade_returns > 0])
    gross_loss = abs(np.sum(trade_returns[trade_returns < 0]))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else 999.0
    
    # Average trade return
    avg_trade_return = np.mean(trade_returns)
    
    return FastMetrics(
        total_return=float(total_return),
        sharpe_ratio=float(sharpe),
        max_drawdown=float(max_drawdown),
        win_rate=float(win_rate),
        num_trades=int(num_trades),
        profit_factor=float(profit_factor),
        avg_trade_return=float(avg_trade_return)
    )


def fast_evaluate_fitness(
    strategy_func,
    data: Dict[str, np.ndarray],
    prices: np.ndarray,
    exit_mode: str = "holding",
    min_trades: int = 5,
    fees: float = 0.0005,
    fitness_formula: str = "sharpe_simple",
) -> float:
    """
    Avalia fitness de uma estratégia de forma RÁPIDA.

    fitness_formula:
    - "sharpe_simple": Sharpe + bônus/penalidade (retorno, win rate, DD extremo).
    - "sharpe_with_dd": 0.7*Sharpe + 0.3*(1 - |max_drawdown|); controla risco de forma explícita.
    """
    try:
        # Gera sinais de entrada
        entries = strategy_func(data)

        # Garante tamanho correto
        if len(entries) != len(prices):
            entries = np.resize(entries, len(prices))

        # Converte para bool
        entries = np.asarray(entries)
        if entries.dtype != bool:
            if np.issubdtype(entries.dtype, np.floating):
                entries = entries > 0.5
            else:
                entries = entries.astype(bool)

        # Verifica se há sinais
        signal_count = np.sum(entries)
        if signal_count == 0:
            return -10.0

        # Modo de saída
        if exit_mode == "holding":
            signal_ratio = signal_count / len(prices)
            if signal_ratio > 0.10:
                holding = 5
            elif signal_ratio > 0.02:
                holding = 20
            elif signal_ratio > 0.005:
                holding = 50
            else:
                holding = 100

            exits = np.roll(entries, holding)
            exits[:holding] = False
        else:
            exits = np.roll(entries, 1) & ~entries
            exits[0] = False

        # Backtest rápido
        metrics = fast_backtest(prices, entries, exits, fees)

        # Verifica trades mínimos
        if metrics.num_trades < min_trades:
            penalty = (min_trades - metrics.num_trades) / max(1, min_trades)
            return max(-5.0, -penalty * 5)

        sharpe = float(metrics.sharpe_ratio)
        dd = float(metrics.max_drawdown)

        if fitness_formula == "sharpe_with_dd":
            # Composto: 0.7*Sharpe + 0.3*(1 - |max_drawdown|); DD em [0,1] => termo em [0, 1]
            dd_term = 1.0 - min(1.0, abs(dd))
            fitness = 0.7 * sharpe + 0.3 * dd_term
        else:
            # sharpe_simple (comportamento original)
            fitness = sharpe
            if metrics.total_return > 0:
                fitness += 0.1
            if metrics.win_rate > 0.5:
                fitness += 0.1
            if dd < -0.5:
                fitness *= 0.8

        # Garante valor finito
        if not np.isfinite(fitness):
            return -1.0

        return float(fitness)

    except Exception:
        return -100.0
