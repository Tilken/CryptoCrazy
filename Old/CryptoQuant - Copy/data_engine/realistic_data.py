"""
Gerador de dados sintéticos REALISTAS para testes robustos.

Problemas com dados gaussianos:
- Não têm fat tails (eventos extremos)
- Não têm volatility clustering
- Não têm autocorrelação na volatilidade

Solução: GARCH(1,1) + Student-t innovations.
"""

import numpy as np
from typing import Any, Dict, List, Optional, Tuple

try:
    from arch import arch_model
    _HAS_ARCH = True
except ImportError:
    _HAS_ARCH = False


def _garch11_student_t_manual(
    n_periods: int,
    mu: float = 0.0005,
    omega: float = 0.00001,
    alpha: float = 0.1,
    beta: float = 0.85,
    nu: float = 5.0,
    seed: int = 42,
) -> np.ndarray:
    """
    Simula retornos com GARCH(1,1) + Student-t (implementação manual).

    sigma2_t = omega + alpha * r2_{t-1} + beta * sigma2_{t-1}
    r_t = mu + sigma_t * z_t,  z_t ~ Student-t(nu)
    """
    rng = np.random.default_rng(seed)
    returns = np.zeros(n_periods + 1)
    sigma2 = np.zeros(n_periods + 1)
    sigma2[0] = omega / (1 - alpha - beta)  # unconditional variance
    for t in range(1, n_periods + 1):
        z = rng.standard_t(df=nu)
        returns[t] = mu + np.sqrt(sigma2[t - 1]) * z
        sigma2[t] = omega + alpha * returns[t] ** 2 + beta * sigma2[t - 1]
    return returns[1:]  # drop initial


class RealisticDataGenerator:
    """
    Gera dados sintéticos que imitam propriedades estatísticas de mercados reais.
    """

    def __init__(self, seed: int = 42):
        self.seed = seed
        np.random.seed(seed)

    def generate_garch_returns(
        self,
        n_periods: int,
        mu: float = 0.0005,
        omega: float = 0.00001,
        alpha: float = 0.1,
        beta: float = 0.85,
        nu: float = 5.0,
    ) -> np.ndarray:
        """
        Gera retornos com GARCH(1,1) + Student-t.

        Características:
        - Volatility clustering (alta vol seguida de alta vol)
        - Fat tails (eventos extremos mais frequentes)
        - Autocorrelação na volatilidade (não nos retornos)

        Args:
            n_periods: Número de períodos.
            mu: Drift (ex.: 0.0005 = 0.05% por período).
            omega: Constante GARCH.
            alpha: Peso ARCH (choque nos retornos).
            beta: Peso GARCH (persistência da vol).
            nu: Graus de liberdade da Student-t (menor = caudas mais pesadas).

        Returns:
            Array de retornos (n_periods,).
        """
        return _garch11_student_t_manual(
            n_periods=n_periods,
            mu=mu,
            omega=omega,
            alpha=alpha,
            beta=beta,
            nu=nu,
            seed=self.seed,
        )

    def generate_regime_switching_data(
        self,
        n_periods: int,
        regimes: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """
        Gera dados com mudanças de regime (trending -> sideways -> crash).

        Returns:
            returns: Array de retornos.
            regime_labels: Array de labels por período.
        """
        if regimes is None:
            regimes = [
                {
                    "type": "trending",
                    "periods": n_periods // 3,
                    "mu": 0.001,
                    "sigma": 0.015,
                },
                {
                    "type": "sideways",
                    "periods": n_periods // 3,
                    "mu": 0.0,
                    "sigma": 0.01,
                },
                {
                    "type": "crash",
                    "periods": n_periods // 3,
                    "mu": -0.003,
                    "sigma": 0.035,
                },
            ]

        all_returns = []
        all_labels = []

        for regime in regimes:
            n = regime["periods"]
            mu = regime["mu"]
            sigma = regime["sigma"]
            label = regime["type"]

            if regime["type"] == "crash":
                returns = (
                    np.random.standard_t(df=3, size=n) * sigma + mu
                )
            else:
                returns = np.random.randn(n) * sigma + mu

            all_returns.extend(returns)
            all_labels.extend([label] * n)

        return np.array(all_returns), np.array(all_labels)

    def returns_to_ohlcv(
        self,
        returns: np.ndarray,
        initial_price: float = 100.0,
        volume_mean: float = 5000.0,
    ) -> Dict[str, np.ndarray]:
        """
        Converte retornos em dados OHLCV.

        Args:
            returns: Retornos log ou simples (será tratado como log-returns se pequenos).
            initial_price: Preço inicial.
            volume_mean: Média do volume (Poisson).

        Returns:
            Dict com 'open', 'high', 'low', 'close', 'volume'.
        """
        n = len(returns)
        if np.all(np.abs(returns) < 0.5):
            prices = initial_price * np.exp(np.cumsum(returns))
        else:
            prices = initial_price * np.cumprod(1 + returns)

        high_pct = np.abs(np.random.randn(n) * 0.005)
        low_pct = np.abs(np.random.randn(n) * 0.005)

        open_ = np.roll(prices, 1)
        open_[0] = initial_price
        high = prices * (1 + high_pct)
        low = prices * (1 - low_pct)
        low = np.minimum(low, np.minimum(open_, prices))
        high = np.maximum(high, np.maximum(open_, prices))

        volume = np.random.poisson(volume_mean, n).astype(np.float64)

        return {
            "open": open_,
            "high": high,
            "low": low,
            "close": prices,
            "volume": volume,
        }


def test_realistic_data() -> None:
    """Valida que dados gerados têm propriedades realistas."""
    gen = RealisticDataGenerator(seed=42)
    returns = gen.generate_garch_returns(1000)

    # Testa fat tails (rejeição de normalidade)
    try:
        from scipy import stats

        _, p_value = stats.jarque_bera(returns)
        assert p_value < 0.05, (
            f"Dados devem rejeitar normalidade (fat tails). p_value={p_value:.4f}"
        )
    except ImportError:
        # Fallback: kurtose > 3 indica fat tails
        from scipy import stats as scipy_stats

        kurt = scipy_stats.kurtosis(returns)
        assert kurt > 0, f"Esperado kurtose > 0 (fat tails), obtido {kurt:.2f}"

    # Testa volatility clustering (autocorrelação em |retornos|)
    abs_returns = np.abs(returns)
    try:
        from statsmodels.tsa.stattools import acf

        autocorr = acf(abs_returns, nlags=10, fft=True)
        lag1 = autocorr[1] if len(autocorr) > 1 else 0
        assert lag1 > 0.05, (
            f"Deve haver autocorrelação na volatilidade. lag1={lag1:.4f}"
        )
    except ImportError:
        # Fallback: correlação manual entre |r_t| e |r_{t-1}|
        lag1 = np.corrcoef(abs_returns[:-1], abs_returns[1:])[0, 1]
        assert lag1 > 0.03, (
            f"Esperada autocorr(|r|) > 0.03, obtido {lag1:.4f}"
        )

    print("[OK] Dados realistas validados!")


if __name__ == "__main__":
    test_realistic_data()
