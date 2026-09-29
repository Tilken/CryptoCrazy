"""
Modelo de Ising Inverso — Campo Social / Fragilidade Sistêmica.

Mapeia retornos financeiros para spins binários (+1/-1) e computa
observáveis do modelo de Ising como indicadores de estado do mercado.

Analogia física:
  - Spins = decisões de traders (compra +1 / venda -1)
  - Magnetização = consenso do mercado
  - Suscetibilidade = sensibilidade a perturbações (fragilidade)
  - Temperatura = nível de ruído do mercado
  - Acoplamento = força de imitação entre agentes

Implementação pura numpy (sem dependência de coniii/Boost).
Usa aproximação de campo médio (Sessak-Monasson) para J_ij.

Referência: Bouchaud, J-P. "Crises and Collective Socio-Economic Phenomena" (2013).
"""
import numpy as np
import logging
from dataclasses import dataclass
from typing import Dict

logger = logging.getLogger(__name__)


@dataclass
class IsingResult:
    """Ising model analysis result."""
    magnetization: float         # m = <s>, [-1, 1]. |m| ~ 1 = herding
    susceptibility: float        # chi = N * var(s). High = fragile
    effective_temperature: float # T_eff. Low = ordered/herding
    coupling_strength: float     # J_mean. High = strong imitation
    fragility_index: float       # Composite [0, 1]. 1 = max fragility
    regime: str                  # "ordered" | "critical" | "disordered"


class IsingModel:
    """
    Market-adapted Ising model for detecting herding and fragility.
    All methods are static — no state required.
    """

    @staticmethod
    def returns_to_spins(returns: np.ndarray) -> np.ndarray:
        """Convert returns to binary spins: +1 (up) / -1 (down)."""
        return np.where(returns >= 0, 1.0, -1.0)

    @staticmethod
    def magnetization(spins: np.ndarray) -> float:
        """
        Order parameter m = <s>.

        |m| -> 1: strong consensus (herding)
        |m| -> 0: balanced market (random/efficient)
        """
        if len(spins) == 0:
            return 0.0
        return float(np.mean(spins))

    @staticmethod
    def susceptibility(spins: np.ndarray) -> float:
        """
        Magnetic susceptibility chi = var(s) = <s^2> - <s>^2.

        For binary spins (+1/-1), <s^2> = 1, so chi = 1 - <s>^2.
        Already bounded [0, 1]: chi=0 when all agree, chi=1 when balanced.

        High chi -> system near critical point, fragile to perturbations.
        """
        n = len(spins)
        if n < 5:
            return 0.0

        mean_s = np.mean(spins)
        mean_s2 = np.mean(spins ** 2)  # For binary +/-1, this is always 1.0
        var_s = mean_s2 - mean_s ** 2

        chi_norm = var_s  # Already normalized: N * var / N = var
        return float(np.clip(chi_norm, 0.0, 1.0))

    @staticmethod
    def effective_temperature(returns: np.ndarray) -> float:
        """
        Effective temperature from return distribution.

        Low T -> ordered (less noise, more herding)
        High T -> disordered (noisy, independent agents)

        Normalized to [0, 1] via tanh.
        """
        if len(returns) < 5:
            return 0.5

        std_r = float(np.std(returns))
        t_eff = std_r * np.sqrt(2 * np.pi * np.e)
        # Typical crypto vol ~ 0.01-0.05 per bar
        return float(np.clip(np.tanh(t_eff * 20), 0.0, 1.0))

    @staticmethod
    def mean_field_coupling(spins: np.ndarray, window: int = 50) -> float:
        """
        Mean-field coupling strength J from rolling magnetization.

        High J -> strong imitation/herding tendency.
        Estimated from autocorrelation of rolling magnetization.
        """
        n = len(spins)
        if n < window + 10:
            return 0.0

        # Rolling magnetization
        kernel = np.ones(window) / window
        m_rolling = np.convolve(spins, kernel, mode="valid")

        if len(m_rolling) < 10:
            return 0.0

        # Autocorrelation at lag 1
        m0 = m_rolling[:-1]
        m1 = m_rolling[1:]

        std0 = float(np.std(m0))
        std1 = float(np.std(m1))
        if std0 < 1e-10 or std1 < 1e-10:
            return 0.0

        autocorr = float(np.corrcoef(m0, m1)[0, 1])
        if np.isnan(autocorr):
            return 0.0

        return float(np.clip(autocorr, 0.0, 1.0))

    @staticmethod
    def pairwise_coupling_matrix(
        multi_returns: Dict[str, np.ndarray],
    ) -> Dict[str, Dict[str, float]]:
        """
        Pairwise Ising couplings J_ij via mean-field inversion.

        J_ij = -C^{-1}_{ij} (inverse of spin correlation matrix)
        Sessak-Monasson mean-field approximation.
        """
        symbols = list(multi_returns.keys())
        n_assets = len(symbols)

        if n_assets < 2:
            return {}

        min_len = min(len(r) for r in multi_returns.values())
        if min_len < 20:
            return {}

        spins_matrix = np.column_stack([
            IsingModel.returns_to_spins(multi_returns[s][-min_len:])
            for s in symbols
        ])

        # Correlation of spins
        corr = np.corrcoef(spins_matrix, rowvar=False)

        # Inverse correlation = coupling (mean-field)
        try:
            corr_reg = corr + 0.01 * np.eye(n_assets)  # Regularize
            j_matrix = -np.linalg.inv(corr_reg)
            np.fill_diagonal(j_matrix, 0.0)
        except np.linalg.LinAlgError:
            j_matrix = np.zeros((n_assets, n_assets))

        # Normalize to [-1, 1]
        max_j = np.max(np.abs(j_matrix))
        if max_j > 1e-10:
            j_matrix /= max_j

        result = {}
        for i, si in enumerate(symbols):
            result[si] = {}
            for j, sj in enumerate(symbols):
                result[si][sj] = round(float(j_matrix[i][j]), 4)

        return result

    @classmethod
    def compute_fragility(
        cls,
        returns: np.ndarray,
        window: int = 50,
    ) -> IsingResult:
        """
        Compute full Ising analysis for a single asset.

        fragility_index = weighted combination of:
          0.35 * susceptibility (high = fragile)
          0.25 * |magnetization| (high = herding)
          0.20 * (1 - temperature) (low T = ordered = fragile)
          0.20 * coupling_strength (high = imitation)
        """
        if len(returns) < 10:
            return IsingResult(
                magnetization=0.0, susceptibility=0.0,
                effective_temperature=0.5, coupling_strength=0.0,
                fragility_index=0.0, regime="disordered"
            )

        spins = cls.returns_to_spins(returns)

        m = cls.magnetization(spins)
        chi = cls.susceptibility(spins)
        t_eff = cls.effective_temperature(returns)
        j = cls.mean_field_coupling(spins, window)

        fragility = (
            0.35 * chi
            + 0.25 * abs(m)
            + 0.20 * (1.0 - t_eff)
            + 0.20 * j
        )
        fragility = float(np.clip(fragility, 0.0, 1.0))

        # Regime classification
        if chi > 0.7 and abs(m) < 0.3:
            regime = "critical"     # High chi, low m = critical point
        elif abs(m) > 0.6:
            regime = "ordered"      # Strong consensus = herding
        else:
            regime = "disordered"   # Normal/healthy market

        return IsingResult(
            magnetization=round(m, 4),
            susceptibility=round(chi, 4),
            effective_temperature=round(t_eff, 4),
            coupling_strength=round(j, 4),
            fragility_index=round(fragility, 4),
            regime=regime,
        )
