"""
Stress Testing: testa estratégias em cenários extremos.

Cenários incluídos:
1. 2008 Financial Crisis (-55% drawdown)
2. 2020 COVID Crash (-35% em 2 semanas)
3. Flash Crashes (-20% em 1 dia)
4. Prolonged Sideways (6 meses sem tendência)
5. High Volatility (VIX > 40)
"""

import numpy as np
from typing import Dict, List, Callable, Optional, Any


class StressScenario:
    """Representa um cenário de stress."""

    def __init__(
        self,
        name: str,
        returns_pattern: np.ndarray,
        description: str,
    ):
        self.name = name
        self.returns_pattern = np.asarray(returns_pattern, dtype=float)
        self.description = description


class StressTester:
    """
    Testa robustez de estratégias em cenários extremos.
    """

    def __init__(self, seed: int = 42):
        np.random.seed(seed)
        self.scenarios = self._create_scenarios()

    def _create_scenarios(self) -> Dict[str, StressScenario]:
        """Cria biblioteca de cenários de stress."""
        scenarios = {}

        # 1. Crash severo (2008-style)
        crash_2008 = self._generate_crash_scenario(
            duration=252,
            total_drawdown=-0.55,
            volatility=0.04,
        )
        scenarios["2008_crash"] = StressScenario(
            "2008 Financial Crisis",
            crash_2008,
            "Drawdown -55% ao longo de 1 ano",
        )

        # 2. Crash rápido (COVID-style)
        crash_covid = self._generate_flash_crash_scenario(
            duration=10,
            total_drawdown=-0.35,
        )
        scenarios["covid_crash"] = StressScenario(
            "2020 COVID Crash",
            crash_covid,
            "Drawdown -35% em 2 semanas",
        )

        # 3. Flash crash
        flash_crash = self._generate_flash_crash_scenario(
            duration=1,
            total_drawdown=-0.20,
        )
        scenarios["flash_crash"] = StressScenario(
            "Flash Crash",
            flash_crash,
            "Drawdown -20% em 1 dia",
        )

        # 4. Sideways prolongado
        sideways = np.random.randn(126).astype(float) * 0.005
        scenarios["sideways"] = StressScenario(
            "Prolonged Sideways",
            sideways,
            "6 meses sem tendência (vol < 0.5%)",
        )

        # 5. Alta volatilidade
        high_vol = np.random.randn(63).astype(float) * 0.06
        scenarios["high_volatility"] = StressScenario(
            "High Volatility Regime",
            high_vol,
            "3 meses com vol > 6%",
        )

        return scenarios

    def _generate_crash_scenario(
        self,
        duration: int,
        total_drawdown: float,
        volatility: float,
    ) -> np.ndarray:
        """Gera cenário de crash gradual."""
        trend = np.linspace(0, total_drawdown, duration)
        n_returns = duration - 1
        noise = np.random.randn(n_returns).astype(float) * volatility
        returns = np.diff(trend) + noise
        return returns

    def _generate_flash_crash_scenario(
        self,
        duration: int,
        total_drawdown: float,
    ) -> np.ndarray:
        """Gera cenário de crash abrupto."""
        returns = np.zeros(max(1, duration), dtype=float)
        returns[0] = total_drawdown
        if len(returns) > 1:
            returns[1:] = np.random.randn(len(returns) - 1).astype(float) * 0.03
        return returns

    def _create_test_data(
        self,
        prices: np.ndarray,
        base_data: Dict[str, np.ndarray],
    ) -> Dict[str, np.ndarray]:
        """Cria dados OHLCV a partir de preços para a estratégia."""
        n = len(prices)
        data = {}
        for key in base_data.keys():
            if key == "close":
                data[key] = np.asarray(prices, dtype=float)
            elif key in ("open", "high", "low"):
                data[key] = np.roll(prices, 1).astype(float)
                data[key][0] = prices[0]
                if key == "high":
                    data[key] = np.maximum(data[key], prices)
                elif key == "low":
                    data[key] = np.minimum(data[key], prices)
            elif key == "volume":
                base_vol = base_data["volume"]
                if len(base_vol) >= n:
                    data[key] = np.asarray(base_vol[:n], dtype=float)
                else:
                    data[key] = np.full(n, 5000.0, dtype=float)
            else:
                base_vals = np.asarray(base_data[key], dtype=float)
                if base_vals.size >= n:
                    data[key] = base_vals[:n].copy()
                else:
                    val = float(np.nanmean(base_vals)) if base_vals.size > 0 else 0.0
                    data[key] = np.full(n, val, dtype=float)
        return data

    def test_strategy(
        self,
        strategy_func: Callable[[Dict[str, np.ndarray]], np.ndarray],
        base_data: Dict[str, np.ndarray],
        scenario_name: str,
        fees: float = 0.003,
        holding_period: int = 20,
    ) -> Dict[str, Any]:
        """
        Testa estratégia em um cenário específico.

        Args:
            strategy_func: Função que recebe data (OHLCV) e retorna array de entries
            base_data: Dados base (OHLCV)
            scenario_name: Nome do cenário
            fees: Taxa por trade
            holding_period: Período de holding para saída

        Returns:
            Métricas de performance no cenário
        """
        from CryptoQuant.simulation.fast_backtester import fast_backtest

        if scenario_name not in self.scenarios:
            return {
                "scenario": scenario_name,
                "error": f"Cenário não encontrado: {scenario_name}",
                "sharpe_ratio": -10.0,
                "max_drawdown": 1.0,
                "total_return": -1.0,
                "num_trades": 0,
            }

        scenario = self.scenarios[scenario_name]
        base_prices = np.asarray(base_data["close"], dtype=float)
        if len(base_prices) == 0:
            base_prices = np.array([100.0])

        # Aplica cenário aos preços
        last_base = float(base_prices[-1])
        scenario_prices = last_base * np.exp(np.cumsum(np.concatenate([[0], scenario.returns_pattern])))
        scenario_prices = scenario_prices[: len(scenario.returns_pattern) + 1]

        test_data = self._create_test_data(scenario_prices, base_data)

        try:
            entries = strategy_func(test_data)
            entries = np.asarray(entries)
            if len(entries) != len(scenario_prices):
                entries = np.resize(entries, len(scenario_prices))
            entries = entries.astype(bool)

            exits = np.roll(entries, min(holding_period, len(entries) - 1))
            exits[: min(holding_period, len(exits))] = False

            metrics = fast_backtest(
                scenario_prices,
                entries,
                exits,
                fees=fees,
            )
            return {
                "scenario": scenario.name,
                "description": scenario.description,
                "sharpe_ratio": float(metrics.sharpe_ratio),
                "max_drawdown": float(metrics.max_drawdown),
                "total_return": float(metrics.total_return),
                "num_trades": int(metrics.num_trades),
            }
        except Exception as e:
            return {
                "scenario": scenario.name,
                "description": scenario.description,
                "error": str(e),
                "sharpe_ratio": -10.0,
                "max_drawdown": 1.0,
                "total_return": -1.0,
                "num_trades": 0,
            }

    def run_all_scenarios(
        self,
        strategy_func: Callable[[Dict[str, np.ndarray]], np.ndarray],
        base_data: Dict[str, np.ndarray],
        fees: float = 0.003,
        holding_period: int = 20,
    ) -> Dict[str, Dict[str, Any]]:
        """
        Executa todos os cenários de stress.

        Returns:
            Dict com resultados de cada cenário
        """
        results = {}
        for scenario_name in self.scenarios:
            results[scenario_name] = self.test_strategy(
                strategy_func,
                base_data,
                scenario_name,
                fees=fees,
                holding_period=holding_period,
            )

        return results

    def run_all_scenarios_summary(
        self,
        strategy_func: Callable[[Dict[str, np.ndarray]], np.ndarray],
        base_data: Dict[str, np.ndarray],
        fees: float = 0.003,
        holding_period: int = 20,
        min_sharpe_to_pass: float = 0.0,
    ) -> Dict[str, Any]:
        """
        Executa todos os cenários e retorna resumo (média Sharpe, pior DD, passou?).
        """
        results = self.run_all_scenarios(
            strategy_func, base_data, fees=fees, holding_period=holding_period
        )
        sharpes = [r["sharpe_ratio"] for r in results.values() if "sharpe_ratio" in r]
        drawdowns = [r["max_drawdown"] for r in results.values() if "max_drawdown" in r]
        avg_sharpe = float(np.mean(sharpes)) if sharpes else 0.0
        worst_dd = float(np.min(drawdowns)) if drawdowns else 1.0
        passed = all(
            r.get("sharpe_ratio", -1) > min_sharpe_to_pass for r in results.values()
        )
        return {
            "results": results,
            "avg_sharpe": avg_sharpe,
            "worst_drawdown": worst_dd,
            "passed": passed,
        }


def test_stress_testing() -> None:
    """Teste básico de stress testing."""
    from CryptoQuant.data_engine.realistic_data import RealisticDataGenerator

    gen = RealisticDataGenerator(seed=42)
    returns = gen.generate_garch_returns(500)
    data = gen.returns_to_ohlcv(returns)

    def dummy_strategy(d: Dict[str, np.ndarray]) -> np.ndarray:
        close = d["close"]
        return close > np.roll(close, 20)

    tester = StressTester(seed=42)
    results = tester.run_all_scenarios(dummy_strategy, data)
    assert len(results) == 5
    print("[OK] Stress testing: 5 cenarios executados")


if __name__ == "__main__":
    test_stress_testing()
