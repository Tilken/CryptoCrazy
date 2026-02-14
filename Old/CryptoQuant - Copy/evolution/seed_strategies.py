"""
Seed Strategies - Estratégias Semente para Inicialização da População

Estas são estratégias conhecidas que funcionam razoavelmente bem.
A população inicial é "semeada" com estas estratégias para dar um
ponto de partida melhor para a evolução.

Isso resolve o problema de começar do zero e ter que "descobrir"
combinações úteis aleatoriamente.
"""

import numpy as np
from typing import Callable, Dict, List, Tuple
from CryptoQuant.genome.indicators import (
    sma, ema, rsi, macd_line, macd_signal,
    bollinger_upper, bollinger_lower,
    stochastic_k, atr, momentum
)


class SeedStrategy:
    """Classe base para estratégias semente."""
    
    def __init__(self, name: str, description: str):
        self.name = name
        self.description = description
    
    def generate_signals(self, data: Dict[str, np.ndarray]) -> np.ndarray:
        """Gera sinais de entrada. Override nas subclasses."""
        raise NotImplementedError


class SMAcrossover(SeedStrategy):
    """Cruzamento de Médias Móveis."""
    
    def __init__(self, fast_period: int = 10, slow_period: int = 50):
        super().__init__(
            f"SMA_Cross_{fast_period}_{slow_period}",
            f"Compra quando SMA({fast_period}) cruza acima de SMA({slow_period})"
        )
        self.fast_period = fast_period
        self.slow_period = slow_period
    
    def generate_signals(self, data: Dict[str, np.ndarray]) -> np.ndarray:
        close = data.get('close', np.array([]))
        if len(close) == 0:
            return np.array([False])
        
        fast = sma(close, self.fast_period)
        slow = sma(close, self.slow_period)
        
        fast = np.nan_to_num(fast, nan=close[0])
        slow = np.nan_to_num(slow, nan=close[0])
        
        # Cruzamento para cima
        prev_fast = np.roll(fast, 1)
        prev_slow = np.roll(slow, 1)
        cross_up = (prev_fast <= prev_slow) & (fast > slow)
        cross_up[0] = False
        
        return cross_up


class RSIOversold(SeedStrategy):
    """Compra quando RSI está oversold."""
    
    def __init__(self, period: int = 14, threshold: float = 30):
        super().__init__(
            f"RSI_Oversold_{period}_{int(threshold)}",
            f"Compra quando RSI({period}) < {threshold}"
        )
        self.period = period
        self.threshold = threshold
    
    def generate_signals(self, data: Dict[str, np.ndarray]) -> np.ndarray:
        close = data.get('close', np.array([]))
        if len(close) == 0:
            return np.array([False])
        
        rsi_vals = rsi(close, self.period)
        rsi_vals = np.nan_to_num(rsi_vals, nan=50.0)
        
        # RSI cruza abaixo do threshold (momento de compra)
        prev_rsi = np.roll(rsi_vals, 1)
        oversold = (prev_rsi >= self.threshold) & (rsi_vals < self.threshold)
        oversold[0] = False
        
        return oversold


class MACDCrossover(SeedStrategy):
    """Cruzamento de MACD."""
    
    def __init__(self, fast: int = 12, slow: int = 26, signal: int = 9):
        super().__init__(
            "MACD_Crossover",
            f"Compra quando MACD cruza acima da linha de sinal"
        )
        self.fast = fast
        self.slow = slow
        self.signal = signal
    
    def generate_signals(self, data: Dict[str, np.ndarray]) -> np.ndarray:
        close = data.get('close', np.array([]))
        if len(close) == 0:
            return np.array([False])
        
        macd = macd_line(close, self.fast, self.slow)
        sig = macd_signal(close, self.fast, self.slow, self.signal)
        
        macd = np.nan_to_num(macd, nan=0)
        sig = np.nan_to_num(sig, nan=0)
        
        # Cruzamento para cima
        prev_macd = np.roll(macd, 1)
        prev_sig = np.roll(sig, 1)
        cross_up = (prev_macd <= prev_sig) & (macd > sig)
        cross_up[0] = False
        
        return cross_up


class BollingerBounce(SeedStrategy):
    """Compra quando preço toca banda inferior de Bollinger."""
    
    def __init__(self, period: int = 20, std: float = 2.0):
        super().__init__(
            "Bollinger_Bounce",
            f"Compra quando preço cruza abaixo da banda inferior"
        )
        self.period = period
        self.std = std
    
    def generate_signals(self, data: Dict[str, np.ndarray]) -> np.ndarray:
        close = data.get('close', np.array([]))
        if len(close) == 0:
            return np.array([False])
        
        lower = bollinger_lower(close, self.period, self.std)
        lower = np.nan_to_num(lower, nan=close[0])
        
        # Preço cruza abaixo da banda
        prev_close = np.roll(close, 1)
        prev_lower = np.roll(lower, 1)
        bounce = (prev_close >= prev_lower) & (close < lower)
        bounce[0] = False
        
        return bounce


class TrendFollowing(SeedStrategy):
    """Segue tendência: preço acima de múltiplas médias."""
    
    def __init__(self):
        super().__init__(
            "Trend_Following",
            "Compra quando preço > EMA20 > EMA50"
        )
    
    def generate_signals(self, data: Dict[str, np.ndarray]) -> np.ndarray:
        close = data.get('close', np.array([]))
        if len(close) == 0:
            return np.array([False])
        
        ema20 = ema(close, 20)
        ema50 = ema(close, 50)
        
        ema20 = np.nan_to_num(ema20, nan=close[0])
        ema50 = np.nan_to_num(ema50, nan=close[0])
        
        # Tendência de alta: preço > EMA20 > EMA50
        uptrend = (close > ema20) & (ema20 > ema50)
        
        # Só entra quando a tendência começa
        prev_uptrend = np.roll(uptrend, 1)
        entry = uptrend & ~prev_uptrend
        entry[0] = False
        
        return entry


class MomentumBreakout(SeedStrategy):
    """Breakout de momentum."""
    
    def __init__(self, period: int = 20):
        super().__init__(
            f"Momentum_Breakout_{period}",
            f"Compra quando momentum vira positivo"
        )
        self.period = period
    
    def generate_signals(self, data: Dict[str, np.ndarray]) -> np.ndarray:
        close = data.get('close', np.array([]))
        if len(close) == 0:
            return np.array([False])
        
        mom = momentum(close, self.period)
        mom = np.nan_to_num(mom, nan=0)
        
        # Momentum cruza acima de zero
        prev_mom = np.roll(mom, 1)
        breakout = (prev_mom <= 0) & (mom > 0)
        breakout[0] = False
        
        return breakout


class GoldenCross(SeedStrategy):
    """Golden Cross: SMA50 cruza acima de SMA200."""
    
    def __init__(self):
        super().__init__(
            "Golden_Cross",
            "Compra quando SMA50 cruza acima de SMA200"
        )
    
    def generate_signals(self, data: Dict[str, np.ndarray]) -> np.ndarray:
        close = data.get('close', np.array([]))
        if len(close) == 0:
            return np.array([False])
        
        sma50 = sma(close, 50)
        sma200 = sma(close, 200)
        
        sma50 = np.nan_to_num(sma50, nan=close[0])
        sma200 = np.nan_to_num(sma200, nan=close[0])
        
        # Cruzamento
        prev_sma50 = np.roll(sma50, 1)
        prev_sma200 = np.roll(sma200, 1)
        golden = (prev_sma50 <= prev_sma200) & (sma50 > sma200)
        golden[0] = False
        
        return golden


class RSIMACDCombo(SeedStrategy):
    """Combinação de RSI e MACD."""
    
    def __init__(self):
        super().__init__(
            "RSI_MACD_Combo",
            "Compra quando RSI < 40 E MACD positivo"
        )
    
    def generate_signals(self, data: Dict[str, np.ndarray]) -> np.ndarray:
        close = data.get('close', np.array([]))
        if len(close) == 0:
            return np.array([False])
        
        rsi_vals = rsi(close, 14)
        macd_vals = macd_line(close, 12, 26)
        
        rsi_vals = np.nan_to_num(rsi_vals, nan=50)
        macd_vals = np.nan_to_num(macd_vals, nan=0)
        
        # RSI oversold + MACD virando positivo
        rsi_low = rsi_vals < 40
        macd_up = macd_vals > 0
        
        signal = rsi_low & macd_up
        
        # Só entra quando condição começa
        prev_signal = np.roll(signal, 1)
        entry = signal & ~prev_signal
        entry[0] = False
        
        return entry


class StochasticReversal(SeedStrategy):
    """Reversão baseada em Stochastic."""
    
    def __init__(self, period: int = 14, threshold: float = 20):
        super().__init__(
            f"Stochastic_Reversal_{period}",
            f"Compra quando Stochastic sai de oversold"
        )
        self.period = period
        self.threshold = threshold
    
    def generate_signals(self, data: Dict[str, np.ndarray]) -> np.ndarray:
        high = data.get('high', data.get('close', np.array([])))
        low = data.get('low', data.get('close', np.array([])))
        close = data.get('close', np.array([]))
        
        if len(close) == 0:
            return np.array([False])
        
        stoch = stochastic_k(high, low, close, self.period)
        stoch = np.nan_to_num(stoch, nan=50)
        
        # Stochastic cruza acima do threshold (saindo de oversold)
        prev_stoch = np.roll(stoch, 1)
        reversal = (prev_stoch <= self.threshold) & (stoch > self.threshold)
        reversal[0] = False
        
        return reversal


# Lista de todas as estratégias semente disponíveis
def get_all_seed_strategies() -> List[SeedStrategy]:
    """Retorna lista de todas as estratégias semente."""
    return [
        # Crossovers de médias móveis
        SMAcrossover(5, 20),
        SMAcrossover(10, 50),
        SMAcrossover(20, 50),
        SMAcrossover(50, 200),
        
        # RSI
        RSIOversold(14, 30),
        RSIOversold(14, 25),
        RSIOversold(7, 30),
        
        # MACD
        MACDCrossover(),
        
        # Bollinger
        BollingerBounce(20, 2.0),
        BollingerBounce(20, 2.5),
        
        # Tendência
        TrendFollowing(),
        GoldenCross(),
        
        # Momentum
        MomentumBreakout(10),
        MomentumBreakout(20),
        
        # Combos
        RSIMACDCombo(),
        
        # Stochastic
        StochasticReversal(14, 20),
        StochasticReversal(14, 25),
    ]


def evaluate_seed_strategies(
    data: Dict[str, np.ndarray],
    prices: np.ndarray,
    fees: float = 0.001
) -> List[Tuple[SeedStrategy, float, Dict]]:
    """
    Avalia todas as estratégias semente e retorna ordenadas por fitness.
    
    Args:
        data: Dados OHLCV
        prices: Array de preços
        fees: Taxa de transação
        
    Returns:
        Lista de (strategy, fitness, metrics) ordenada por fitness
    """
    from CryptoQuant.simulation import VectorBTBacktester
    
    results = []
    strategies = get_all_seed_strategies()
    
    for strategy in strategies:
        try:
            entries = strategy.generate_signals(data)
            
            if len(entries) != len(prices):
                entries = np.resize(entries, len(prices))
            entries = entries.astype(bool)
            
            # Verifica se há entradas
            if not np.any(entries):
                results.append((strategy, -100.0, {'num_trades': 0}))
                continue
            
            exits = np.roll(entries, 1) & ~entries
            exits[0] = False
            
            backtester = VectorBTBacktester(prices, fees=fees)
            portfolio = backtester.run_backtest(entries, exits)
            metrics = backtester.get_metrics()
            
            fitness = float(metrics.get('sharpe_ratio', -100))
            results.append((strategy, fitness, metrics))
            
        except Exception as e:
            results.append((strategy, -100.0, {'error': str(e)}))
    
    # Ordena por fitness (maior primeiro)
    results.sort(key=lambda x: x[1], reverse=True)
    
    return results


def get_best_seed_strategies(
    data: Dict[str, np.ndarray],
    prices: np.ndarray,
    top_n: int = 5
) -> List[Tuple[str, Callable, float]]:
    """
    Retorna as N melhores estratégias semente como funções callable.
    
    Args:
        data: Dados OHLCV
        prices: Array de preços
        top_n: Número de melhores para retornar
        
    Returns:
        Lista de (nome, função, fitness)
    """
    results = evaluate_seed_strategies(data, prices)
    
    best = []
    for strategy, fitness, metrics in results[:top_n]:
        if fitness > -50:  # Ignora estratégias com erro
            best.append((strategy.name, strategy.generate_signals, fitness))
    
    return best


def print_seed_strategy_report(
    data: Dict[str, np.ndarray],
    prices: np.ndarray
) -> None:
    """Imprime relatório das estratégias semente."""
    results = evaluate_seed_strategies(data, prices)
    
    print("\n" + "="*70)
    print("RELATÓRIO DE ESTRATÉGIAS SEMENTE")
    print("="*70)
    
    for i, (strategy, fitness, metrics) in enumerate(results):
        num_trades = metrics.get('num_trades', 0)
        win_rate = metrics.get('win_rate', 0) * 100
        ret = metrics.get('total_return', 0) * 100
        
        status = "✓" if fitness > 0 else "✗"
        print(f"{i+1:2}. {status} {strategy.name:30} | Sharpe: {fitness:7.3f} | Trades: {num_trades:4} | WR: {win_rate:5.1f}% | Ret: {ret:7.2f}%")
    
    print("="*70)
    
    # Resumo
    positive = sum(1 for _, f, _ in results if f > 0)
    print(f"Estratégias com Sharpe > 0: {positive}/{len(results)}")
    
    if positive > 0:
        best = results[0]
        print(f"Melhor: {best[0].name} (Sharpe: {best[1]:.3f})")
