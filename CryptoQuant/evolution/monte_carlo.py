"""
Monte Carlo Simulator - Simulação de Monte Carlo para Robustez

Implementa simulação de Monte Carlo para testar robustez de estratégias
sob diferentes cenários de mercado.

Melhorias (Fase 4):
- Stationary Bootstrap (Politis & Romano 1994) - preserva autocorrelação
- Parametric Bootstrap (GARCH fitted) - gera cenários novos
"""

import numpy as np
from typing import Dict, List, Callable, Optional, Any
from dataclasses import dataclass
import random


@dataclass
class MonteCarloResult:
    """Resultado de simulação de Monte Carlo."""
    sharpe_ratios: List[float]
    returns: List[float]
    drawdowns: List[float]
    win_rates: List[float]
    num_trades: List[int]
    
    def get_statistics(self) -> Dict[str, float]:
        """Retorna estatísticas dos resultados (todos como escalares Python)."""
        def to_scalar(val):
            """Converte para escalar Python."""
            if isinstance(val, (np.ndarray, np.generic)):
                try:
                    return float(val.item())
                except:
                    return float(np.nanmean(val)) if val.size > 0 else 0.0
            return float(val) if not np.isnan(val) else 0.0
        
        if len(self.sharpe_ratios) == 0:
            return {
                'mean_sharpe': 0.0, 'std_sharpe': 0.0, 'min_sharpe': 0.0, 'max_sharpe': 0.0,
                'percentile_5_sharpe': 0.0, 'percentile_95_sharpe': 0.0,
                'mean_return': 0.0, 'std_return': 0.0, 'min_return': 0.0, 'max_return': 0.0,
                'mean_drawdown': 0.0, 'max_drawdown': 0.0,
                'mean_win_rate': 0.0, 'mean_num_trades': 0.0, 'pass_rate': 0.0
            }
        
        return {
            'mean_sharpe': to_scalar(np.mean(self.sharpe_ratios)),
            'std_sharpe': to_scalar(np.std(self.sharpe_ratios)),
            'min_sharpe': to_scalar(np.min(self.sharpe_ratios)),
            'max_sharpe': to_scalar(np.max(self.sharpe_ratios)),
            'percentile_5_sharpe': to_scalar(np.percentile(self.sharpe_ratios, 5)),
            'percentile_95_sharpe': to_scalar(np.percentile(self.sharpe_ratios, 95)),
            
            'mean_return': to_scalar(np.mean(self.returns)) if len(self.returns) > 0 else 0.0,
            'std_return': to_scalar(np.std(self.returns)) if len(self.returns) > 0 else 0.0,
            'min_return': to_scalar(np.min(self.returns)) if len(self.returns) > 0 else 0.0,
            'max_return': to_scalar(np.max(self.returns)) if len(self.returns) > 0 else 0.0,
            
            'mean_drawdown': to_scalar(np.mean(self.drawdowns)) if len(self.drawdowns) > 0 else 0.0,
            'max_drawdown': to_scalar(np.max(self.drawdowns)) if len(self.drawdowns) > 0 else 0.0,
            
            'mean_win_rate': to_scalar(np.mean(self.win_rates)) if len(self.win_rates) > 0 else 0.0,
            'mean_num_trades': to_scalar(np.mean(self.num_trades)) if len(self.num_trades) > 0 else 0.0,
            
            'pass_rate': to_scalar(np.mean([s > 0.5 for s in self.sharpe_ratios]))  # % com Sharpe > 0.5
        }


class MonteCarloSimulator:
    """
    Simulador de Monte Carlo para testar robustez de estratégias.
    
    Gera múltiplos cenários de mercado e testa estratégias em cada um.
    """
    
    def __init__(
        self,
        n_simulations: int = 100,
        noise_level: float = 0.1,
        trend_variation: float = 0.2,
        volatility_variation: float = 0.3
    ):
        """
        Inicializa simulador.
        
        Args:
            n_simulations: Número de simulações
            noise_level: Nível de ruído a adicionar (fração)
            trend_variation: Variação de tendência (fração)
            volatility_variation: Variação de volatilidade (fração)
        """
        self.n_simulations = n_simulations
        self.noise_level = noise_level
        self.trend_variation = trend_variation
        self.volatility_variation = volatility_variation
    
    def generate_scenario(
        self,
        base_prices: np.ndarray,
        seed: Optional[int] = None
    ) -> np.ndarray:
        """
        Gera um cenário de mercado baseado em preços base.
        
        Args:
            base_prices: Preços base
            seed: Seed para reprodutibilidade
            
        Returns:
            Preços do cenário gerado
        """
        if seed is not None:
            np.random.seed(seed)
        
        n = len(base_prices)
        
        # Calcula retornos base
        base_returns = np.diff(base_prices) / base_prices[:-1]
        base_volatility = np.std(base_returns)
        base_trend = np.mean(base_returns)
        
        # Varia tendência e volatilidade
        trend = base_trend * (1 + np.random.uniform(-self.trend_variation, self.trend_variation))
        volatility = base_volatility * (1 + np.random.uniform(-self.volatility_variation, self.volatility_variation))
        
        # Gera novos retornos
        new_returns = np.random.normal(trend, volatility, n - 1)
        
        # Adiciona ruído
        noise = np.random.normal(0, base_volatility * self.noise_level, n - 1)
        new_returns += noise
        
        # Reconstrói preços
        new_prices = np.zeros(n)
        new_prices[0] = base_prices[0]
        for i in range(1, n):
            new_prices[i] = new_prices[i-1] * (1 + new_returns[i-1])
        
        return new_prices
    
    def simulate(
        self,
        strategy_func: Callable,
        base_data: Dict[str, np.ndarray],
        base_prices: np.ndarray,
        backtest_func: Optional[Callable] = None
    ) -> MonteCarloResult:
        """
        Executa simulação de Monte Carlo.
        
        Args:
            strategy_func: Função da estratégia
            base_data: Dados base de mercado
            base_prices: Preços base
            backtest_func: Função de backtest (opcional, usa padrão se None)
            
        Returns:
            Resultado da simulação
        """
        from CryptoQuant.simulation.fast_backtester import fast_backtest
        
        sharpe_ratios = []
        returns = []
        drawdowns = []
        win_rates = []
        num_trades = []
        
        for i in range(self.n_simulations):
            try:
                # Gera cenário
                scenario_prices = self.generate_scenario(base_prices, seed=i)
                
                # Prepara dados do cenário
                scenario_data = {}
                for key, values in base_data.items():
                    if key == 'close':
                        scenario_data[key] = scenario_prices
                    else:
                        # Ajusta outros dados proporcionalmente
                        ratio = scenario_prices / base_prices
                        scenario_data[key] = values * ratio[:, np.newaxis] if values.ndim > 1 else values * ratio
                
                # Gera sinais
                entries = strategy_func(scenario_data)
                if len(entries) != len(scenario_prices):
                    entries = np.resize(entries, len(scenario_prices))
                entries = entries.astype(bool)
                
                # Holding adaptativo
                signal_ratio = np.sum(entries) / len(scenario_prices) if len(scenario_prices) > 0 else 0
                holding = 5 if signal_ratio > 0.10 else (20 if signal_ratio > 0.02 else 50)
                exits = np.roll(entries, holding)
                exits[:holding] = False
                
                # Executa backtest usando fast_backtest
                metrics = fast_backtest(scenario_prices, entries, exits, fees=0.001)
                
                # Coleta métricas
                sharpe_ratios.append(metrics.sharpe_ratio)
                returns.append(metrics.total_return)
                drawdowns.append(abs(metrics.max_drawdown))
                win_rates.append(metrics.win_rate)
                num_trades.append(metrics.num_trades)
                
            except Exception as e:
                # Em caso de erro, adiciona valores ruins
                sharpe_ratios.append(-10.0)
                returns.append(-1.0)
                drawdowns.append(1.0)
                win_rates.append(0.0)
                num_trades.append(0)
        
        return MonteCarloResult(
            sharpe_ratios=sharpe_ratios,
            returns=returns,
            drawdowns=drawdowns,
            win_rates=win_rates,
            num_trades=num_trades
        )
    
    def evaluate_robustness(
        self,
        strategy_func: Callable,
        base_data: Dict[str, np.ndarray],
        base_prices: np.ndarray,
        min_pass_rate: float = 0.7,
        min_sharpe: float = 0.5
    ) -> Dict[str, Any]:
        """
        Avalia robustez da estratégia.
        
        Args:
            strategy_func: Função da estratégia
            base_data: Dados base
            base_prices: Preços base
            min_pass_rate: Taxa mínima de passagem (fração)
            min_sharpe: Sharpe mínimo para considerar "passou"
            
        Returns:
            Dicionário com resultado da avaliação
        """
        result = self.simulate(strategy_func, base_data, base_prices)
        stats = result.get_statistics()
        
        # Garante que todos os valores são escalares antes de comparar
        pass_rate_raw = stats.get('pass_rate', 0.0)
        if isinstance(pass_rate_raw, (list, np.ndarray)):
            pass_rate = float(np.mean(pass_rate_raw)) if len(pass_rate_raw) > 0 else 0.0
        else:
            pass_rate = float(pass_rate_raw)
        
        mean_sharpe_raw = stats.get('mean_sharpe', 0.0)
        if isinstance(mean_sharpe_raw, (list, np.ndarray)):
            mean_sharpe = float(np.mean(mean_sharpe_raw)) if len(mean_sharpe_raw) > 0 else 0.0
        else:
            mean_sharpe = float(mean_sharpe_raw)
        
        # Calcula robustez (garante que são escalares)
        robust = pass_rate >= min_pass_rate and mean_sharpe >= min_sharpe
        
        return {
            'robust': robust,
            'pass_rate': pass_rate,
            'statistics': stats,
            'result': result
        }

    @staticmethod
    def _aggregate_results(
        results: List[Dict[str, float]],
    ) -> MonteCarloResult:
        """Converte lista de métricas por simulação em MonteCarloResult."""
        sharpe_ratios = [r.get("sharpe_ratio", -10.0) for r in results]
        returns = [r.get("total_return", -1.0) for r in results]
        drawdowns = [abs(r.get("max_drawdown", 1.0)) for r in results]
        win_rates = [r.get("win_rate", 0.0) for r in results]
        num_trades = [r.get("num_trades", 0) for r in results]
        return MonteCarloResult(
            sharpe_ratios=sharpe_ratios,
            returns=returns,
            drawdowns=drawdowns,
            win_rates=win_rates,
            num_trades=num_trades,
        )

    @staticmethod
    def _stationary_bootstrap_indices(
        n: int,
        avg_block_size: int,
    ) -> np.ndarray:
        """
        Gera índices para stationary bootstrap (Politis & Romano 1994).

        Algoritmo:
        1. Começa em índice aleatório
        2. Continua no bloco com prob (1 - 1/avg_block_size)
        3. Pula para novo índice aleatório com prob (1/avg_block_size)
        """
        if n <= 0 or avg_block_size <= 0:
            return np.arange(n)
        indices = []
        current_idx = random.randint(0, n - 1)
        p_continue = 1.0 - 1.0 / avg_block_size
        while len(indices) < n:
            indices.append(current_idx)
            if random.random() < p_continue:
                current_idx = (current_idx + 1) % n
            else:
                current_idx = random.randint(0, n - 1)
        return np.array(indices[:n], dtype=np.intp)

    def run_stationary_bootstrap(
        self,
        strategy_func: Callable,
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        n_simulations: Optional[int] = None,
        avg_block_size: int = 20,
        fees: float = 0.003,
    ) -> MonteCarloResult:
        """
        Stationary Bootstrap: preserva dependência temporal.

        Args:
            strategy_func: Função da estratégia (data -> entries)
            data: Dados OHLCV
            prices: Preços (close)
            n_simulations: Número de simulações (default: self.n_simulations)
            avg_block_size: Tamanho médio do bloco
            fees: Taxa por trade
        """
        from CryptoQuant.simulation.fast_backtester import fast_backtest

        n = len(prices)
        prices = np.asarray(prices, dtype=float)
        n_sim = n_simulations or self.n_simulations
        results = []

        for _ in range(n_sim):
            try:
                bootstrap_indices = self._stationary_bootstrap_indices(n, avg_block_size)
                bootstrap_data = {
                    key: np.asarray(values, dtype=float)[bootstrap_indices]
                    for key, values in data.items()
                }
                bootstrap_prices = prices[bootstrap_indices]

                entries = strategy_func(bootstrap_data)
                entries = np.asarray(entries)
                if len(entries) != len(bootstrap_prices):
                    entries = np.resize(entries, len(bootstrap_prices))
                entries = entries.astype(bool)

                signal_ratio = np.sum(entries) / len(bootstrap_prices) if len(bootstrap_prices) > 0 else 0
                holding = 5 if signal_ratio > 0.10 else (20 if signal_ratio > 0.02 else 50)
                exits = np.roll(entries, min(holding, len(entries) - 1))
                exits[: min(holding, len(exits))] = False

                metrics = fast_backtest(bootstrap_prices, entries, exits, fees=fees)
                results.append({
                    "sharpe_ratio": float(metrics.sharpe_ratio),
                    "total_return": float(metrics.total_return),
                    "max_drawdown": float(metrics.max_drawdown),
                    "win_rate": float(metrics.win_rate),
                    "num_trades": int(metrics.num_trades),
                })
            except Exception:
                results.append({
                    "sharpe_ratio": -10.0,
                    "total_return": -1.0,
                    "max_drawdown": 1.0,
                    "win_rate": 0.0,
                    "num_trades": 0,
                })

        return self._aggregate_results(results)

    def run_parametric_bootstrap(
        self,
        strategy_func: Callable,
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        n_simulations: Optional[int] = None,
        fees: float = 0.003,
    ) -> MonteCarloResult:
        """
        Parametric Bootstrap usando GARCH fitted nos retornos.

        Gera cenários novos (não apenas resample).
        """
        from CryptoQuant.simulation.fast_backtester import fast_backtest

        prices = np.asarray(prices, dtype=float)
        returns = np.diff(np.log(prices + 1e-12))
        n = len(returns)
        if n < 30:
            return self.simulate(strategy_func, data, prices)

        try:
            from arch import arch_model
        except ImportError:
            return self.simulate(strategy_func, data, prices)

        n_sim = n_simulations or self.n_simulations
        results = []

        try:
            model = arch_model(returns * 100, vol="GARCH", p=1, q=1, rescale=False)
            fitted = model.fit(disp="off")
        except Exception:
            return self.simulate(strategy_func, data, prices)

        def _get_simulated_returns():
            try:
                sim = fitted.simulate(nsims=n)
                if hasattr(sim, "data"):
                    s = sim.data
                elif isinstance(sim, dict) and "data" in sim:
                    s = sim["data"]
                else:
                    s = np.asarray(sim).ravel()
                r = np.asarray(s).ravel()[:n]
                if r.size < n:
                    r = np.resize(r, n)
                return r / 100.0
            except Exception:
                try:
                    from CryptoQuant.data_engine.realistic_data import RealisticDataGenerator
                    gen = RealisticDataGenerator(seed=random.randint(0, 2**31))
                    return gen.generate_garch_returns(n, mu=float(np.mean(returns)), nu=5.0)
                except Exception:
                    return np.random.randn(n).astype(float) * float(np.std(returns)) + float(np.mean(returns))

        for _ in range(n_sim):
            try:
                sim_returns = _get_simulated_returns()
                if len(sim_returns) != n:
                    sim_returns = np.resize(sim_returns, n)
                sim_prices = float(prices[0]) * np.exp(np.cumsum(np.concatenate([[0], sim_returns])))

                sim_data = {}
                for key, values in data.items():
                    if key == "close":
                        sim_data[key] = sim_prices
                    elif key in ("open", "high", "low"):
                        arr = np.roll(sim_prices, 1)
                        arr[0] = sim_prices[0]
                        sim_data[key] = arr
                    else:
                        base_vals = np.asarray(values, dtype=float)
                        sim_data[key] = base_vals[: len(sim_prices)] if len(base_vals) >= len(sim_prices) else np.full(len(sim_prices), 5000.0)

                entries = strategy_func(sim_data)
                entries = np.asarray(entries)
                if len(entries) != len(sim_prices):
                    entries = np.resize(entries, len(sim_prices))
                entries = entries.astype(bool)

                signal_ratio = np.sum(entries) / len(sim_prices) if len(sim_prices) > 0 else 0
                holding = 5 if signal_ratio > 0.10 else (20 if signal_ratio > 0.02 else 50)
                exits = np.roll(entries, min(holding, len(sim_prices) - 1))
                exits[: min(holding, len(exits))] = False

                metrics = fast_backtest(sim_prices, entries, exits, fees=fees)
                results.append({
                    "sharpe_ratio": float(metrics.sharpe_ratio),
                    "total_return": float(metrics.total_return),
                    "max_drawdown": float(metrics.max_drawdown),
                    "win_rate": float(metrics.win_rate),
                    "num_trades": int(metrics.num_trades),
                })
            except Exception:
                results.append({
                    "sharpe_ratio": -10.0,
                    "total_return": -1.0,
                    "max_drawdown": 1.0,
                    "win_rate": 0.0,
                    "num_trades": 0,
                })

        return self._aggregate_results(results)
