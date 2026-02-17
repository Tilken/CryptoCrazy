"""
Position Sizing Avançado.

Métodos:
1. Kelly Criterion (otimiza crescimento log do capital)
2. Half-Kelly (mais conservador)
3. Risk Parity (equaliza risco entre posições)
4. Volatility Targeting (ajusta com volatilidade)
"""

import numpy as np
from typing import Dict, List, Optional


class KellyCriterion:
    """
    Kelly Criterion para otimizar tamanho de posição.

    Fórmula: f* = (p*W - (1-p)*L) / W
    Onde:
        f* = fração do capital
        p = win rate
        W = average win
        L = average loss
    """

    @staticmethod
    def calculate_kelly_fraction(
        win_rate: float,
        avg_win: float,
        avg_loss: float,
        max_leverage: float = 1.0,
    ) -> float:
        """
        Calcula Kelly fraction ótima.

        Args:
            win_rate: Taxa de vitória (0-1)
            avg_win: Ganho médio (positivo)
            avg_loss: Perda média (positivo)
            max_leverage: Limite máximo

        Returns:
            Fração do capital (0-max_leverage)
        """
        if avg_win <= 0 or avg_loss <= 0:
            return 0.0

        kelly = (win_rate * avg_win - (1 - win_rate) * avg_loss) / avg_win
        kelly = max(0.0, min(kelly, max_leverage))
        return float(kelly)

    @staticmethod
    def half_kelly(
        win_rate: float,
        avg_win: float,
        avg_loss: float,
        max_leverage: float = 0.5,
    ) -> float:
        """Half-Kelly (mais conservador, reduz variância)."""
        full_kelly = KellyCriterion.calculate_kelly_fraction(
            win_rate, avg_win, avg_loss, max_leverage * 2
        )
        return full_kelly / 2

    @staticmethod
    def dynamic_kelly(
        trades: List[float],
        lookback: int = 50,
        kelly_fraction: float = 0.5,
    ) -> float:
        """
        Kelly dinâmico baseado em performance recente.

        Args:
            trades: Lista de P&L de trades
            lookback: Janela de análise
            kelly_fraction: Fração do Kelly (0.5 = half-Kelly)

        Returns:
            Fração do capital a usar (0-1)
        """
        recent_trades = trades[-lookback:] if len(trades) >= lookback else trades

        if len(recent_trades) < 10:
            return 0.1

        wins = [t for t in recent_trades if t > 0]
        losses = [t for t in recent_trades if t < 0]

        if not wins or not losses:
            return 0.1

        win_rate = len(wins) / len(recent_trades)
        avg_win = float(np.mean(wins))
        avg_loss = float(np.mean(np.abs(losses)))

        kelly = KellyCriterion.calculate_kelly_fraction(
            win_rate, avg_win, avg_loss
        )
        return float(kelly * kelly_fraction)


class VolatilityTargeting:
    """
    Ajusta posições para manter volatilidade constante.
    Exemplo: Se vol dobra, reduz posição pela metade.
    """

    @staticmethod
    def calculate_vol_adjusted_size(
        target_vol: float,
        current_vol: float,
        base_size: float,
    ) -> float:
        """
        Ajusta tamanho com base em volatilidade.

        Args:
            target_vol: Volatilidade alvo (ex: 0.02 = 2%)
            current_vol: Volatilidade atual
            base_size: Tamanho base da posição
        """
        if current_vol <= 0:
            return float(base_size)

        vol_scalar = target_vol / current_vol
        adjusted_size = base_size * vol_scalar
        adjusted_size = np.clip(
            adjusted_size, base_size * 0.3, base_size * 3.0
        )
        return float(adjusted_size)


class RiskParity:
    """
    Equaliza contribuição de risco entre múltiplas posições.
    """

    @staticmethod
    def calculate_risk_parity_weights(
        volatilities: np.ndarray,
        correlation_matrix: np.ndarray,
    ) -> np.ndarray:
        """
        Calcula pesos que equalizam risco (otimização iterativa).
        """
        try:
            from scipy.optimize import minimize
        except ImportError:
            return np.ones(len(volatilities)) / len(volatilities)

        n = len(volatilities)
        vol = np.asarray(volatilities, dtype=float)
        C = np.asarray(correlation_matrix, dtype=float)
        cov = np.outer(vol, vol) * C

        def risk_contribution(w: np.ndarray) -> np.ndarray:
            w = np.asarray(w)
            portfolio_vol = np.sqrt(w @ cov @ w)
            if portfolio_vol <= 0:
                return np.ones(n) / n
            marginal = cov @ w
            return (w * marginal) / portfolio_vol

        def objective(w: np.ndarray) -> float:
            rc = risk_contribution(w)
            target = 1.0 / n
            return float(np.sum((rc - target) ** 2))

        constraints = [{"type": "eq", "fun": lambda w: np.sum(w) - 1.0}]
        bounds = [(0.0, 1.0) for _ in range(n)]
        result = minimize(
            objective,
            x0=np.ones(n) / n,
            method="SLSQP",
            bounds=bounds,
            constraints=constraints,
        )
        if result.success:
            return np.asarray(result.x)
        return np.ones(n) / n


def test_kelly() -> None:
    """Teste Kelly: 60% win rate, avg win $100, avg loss $50 -> 0.4."""
    kelly = KellyCriterion.calculate_kelly_fraction(0.6, 100.0, 50.0)
    assert 0.35 < kelly < 0.5, f"Kelly deveria ser ~0.4, got {kelly}"
    print(f"[OK] Kelly = {kelly:.2%}")


def test_vol_targeting() -> None:
    """Teste vol targeting: vol dobra -> tamanho cai pela metade."""
    size = VolatilityTargeting.calculate_vol_adjusted_size(
        target_vol=0.02,
        current_vol=0.04,
        base_size=1.0,
    )
    assert 0.4 < size < 0.6, f"Size deveria ser ~0.5, got {size}"
    print(f"[OK] Vol-adjusted size = {size:.2f}x")


if __name__ == "__main__":
    test_kelly()
    test_vol_targeting()
