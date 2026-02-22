"""
Genoma de estratégia econofísica.

Define todos os parâmetros evoluíveis com bounds e defaults.
Usa floats puros para compatibilidade com scipy.optimize.differential_evolution.
Parâmetros inteiros são arredondados no uso; booleanos usam threshold 0.5.
"""
import uuid
from dataclasses import dataclass, field, asdict
from typing import Optional
import numpy as np


# Bounds para cada parâmetro: (min, max)
GENOME_BOUNDS = {
    "hurst_window": (30.0, 300.0),
    "hurst_trend_threshold": (0.55, 0.75),
    "hurst_meanrev_threshold": (0.25, 0.45),
    "entropy_threshold": (0.60, 0.95),
    "kalman_q": (0.0001, 0.01),
    "kalman_r": (0.01, 1.0),
    "kalman_k": (0.5, 3.0),
    "trend_fast_ma": (5.0, 30.0),
    "trend_slow_ma": (20.0, 100.0),
    "meanrev_z_threshold": (1.0, 3.0),
    "w_hurst": (-2.0, 2.0),
    "w_entropy": (-2.0, 0.0),
    "w_kalman": (0.0, 2.0),
    "w_dfa": (-2.0, 2.0),
    "w_vol": (-2.0, 0.0),
    "w_stability": (0.0, 2.0),
    # Novas features: astronomia/oceanografia
    "w_tsallis": (-2.0, 2.0),    # Entropia Tsallis (complexidade)
    "w_lyapunov": (-2.0, 2.0),   # Expoente de Lyapunov (caos)
    "w_psd": (-2.0, 2.0),        # Slope PSD (ruído colorido)
    "p_min_threshold": (0.40, 0.70),
    "stop_loss_pct": (0.5, 5.0),
    "take_profit_pct": (1.0, 15.0),
    "position_size_pct": (1.0, 20.0),
    "use_dfa": (0.0, 1.0),
    "multi_scale": (0.0, 1.0),
    "use_lyapunov": (0.0, 1.0),  # Flag: ativar Lyapunov (custoso, OFF por default)
    "use_psd": (0.0, 1.0),       # Flag: ativar PSD beta
    # Leverage dinâmico
    "max_leverage": (1.0, 20.0),              # Alavancagem máxima
    "leverage_confidence_floor": (0.50, 0.70), # P(win) mínimo para começar a alavancar
    # Hull Moving Average
    "hull_period": (10.0, 100.0),             # Periodo do HMA
    "use_hull": (0.0, 1.0),                   # Flag: usar HMA em vez de SMA crossover
    # Autocorrelation weight
    "w_autocorr": (-2.0, 2.0),               # Peso da autocorrelacao no scorer
    # Tier 0: Microestrutura (Novos genes)
    "w_obi": (-2.0, 2.0),                    # Peso do Order Book Imbalance
    "w_tfi": (-2.0, 2.0),                    # Peso do Trade Flow Imbalance
    "w_vpin": (-2.0, 0.0),                   # Peso da toxicidade (apenas penaliza)
    "w_oi": (-2.0, 2.0),                     # Peso do Open Interest Delta
    # Tier 5: Multi-Timeframe (MTF)
    "use_mtf": (0.0, 1.0),                   # Flag: ativar filtro macro (4h/1d)
    "mtf_hurst_min": (0.55, 0.75),           # Hurst mínimo no macro para TRENDING
    "mtf_kalman_confirm": (0.0, 1.0),        # Flag: preço deve estar no mesmo lado do Kalman macro
}

# Parâmetros inteiros (arredondar no uso)
INTEGER_PARAMS = {"hurst_window", "trend_fast_ma", "trend_slow_ma", "hull_period"}

# Chaves em ordem determinística para vetor
GENOME_KEYS = list(GENOME_BOUNDS.keys())


@dataclass
class StrategyGenome:
    """
    Parâmetros evoluíveis de uma estratégia econofísica.

    Todos os parâmetros são floats para compatibilidade com scipy DE.
    """
    # Regime Detection
    hurst_window: float = 100.0
    hurst_trend_threshold: float = 0.62
    hurst_meanrev_threshold: float = 0.38
    entropy_threshold: float = 0.80
    kalman_q: float = 0.001
    kalman_r: float = 0.1
    kalman_k: float = 1.5
    trend_fast_ma: float = 10.0
    trend_slow_ma: float = 50.0
    meanrev_z_threshold: float = 1.5

    # Probability Weights
    w_hurst: float = 0.8
    w_entropy: float = -0.6
    w_kalman: float = 0.5
    w_dfa: float = 0.7
    w_vol: float = -0.4
    w_stability: float = 0.6
    p_min_threshold: float = 0.52

    # Risk
    stop_loss_pct: float = 2.0
    take_profit_pct: float = 4.0
    position_size_pct: float = 10.0

    # Pesos novas features (astronomia/oceanografia)
    w_tsallis: float = 0.4      # Tsallis entropy (alta = caótico → penaliza)
    w_lyapunov: float = -0.5    # Lyapunov (positivo = caótico → penaliza)
    w_psd: float = 0.3          # PSD beta (pink noise ≈ ideal → favorece)

    # Feature flags (0.0 = off, 1.0 = on)
    use_dfa: float = 1.0
    multi_scale: float = 1.0
    use_lyapunov: float = 0.0   # OFF por default (custoso; evolução pode ligar)
    use_psd: float = 1.0        # ON por default (barato via FFT)

    # Leverage dinâmico
    max_leverage: float = 1.0               # 1x = sem alavancagem (default conservador)
    leverage_confidence_floor: float = 0.55  # P(win) mínimo para começar a alavancar

    # Hull Moving Average
    hull_period: float = 30.0               # Periodo do HMA (arredondado no uso)
    use_hull: float = 0.0                   # Flag: usar HMA (0=off, 1=on)

    # Autocorrelation
    w_autocorr: float = 0.0                 # Peso da autocorrelacao no scorer

    # Microestrutura (Tier 0)
    w_obi: float = 0.6
    w_tfi: float = 0.5
    w_vpin: float = -0.4
    w_oi: float = 0.3

    # Multi-Timeframe (Tier 5)
    use_mtf: float = 1.0                    # ON por default
    mtf_hurst_min: float = 0.60
    mtf_kalman_confirm: float = 1.0

    # Identity (não evoluem)
    genome_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    generation: int = 0
    parent_id: Optional[str] = None

    def to_vector(self) -> np.ndarray:
        """Converte para vetor de floats para scipy.optimize."""
        return np.array([getattr(self, k) for k in GENOME_KEYS], dtype=float)

    @classmethod
    def from_vector(
        cls,
        vec: np.ndarray,
        genome_id: str = None,
        generation: int = 0,
        parent_id: str = None,
    ) -> 'StrategyGenome':
        """Cria StrategyGenome a partir de vetor de floats (output do DE)."""
        kwargs = {}
        for i, key in enumerate(GENOME_KEYS):
            val = float(vec[i])
            if key in INTEGER_PARAMS:
                val = float(round(val))
            kwargs[key] = val

        return cls(
            **kwargs,
            genome_id=genome_id or str(uuid.uuid4()),
            generation=generation,
            parent_id=parent_id,
        )

    @classmethod
    def bounds(cls) -> list:
        """Retorna lista de (min, max) para scipy.optimize.differential_evolution."""
        return [GENOME_BOUNDS[k] for k in GENOME_KEYS]

    def to_dict(self) -> dict:
        """Serializa para JSON."""
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> 'StrategyGenome':
        """Deserializa de JSON."""
        valid = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**valid)

    def get_strategy_params(self) -> dict:
        """Converte para formato strategy_params usado pelas estratégias existentes."""
        return {
            "hurst_window": int(self.hurst_window),
            "hurst_trend_threshold": self.hurst_trend_threshold,
            "hurst_meanrev_threshold": self.hurst_meanrev_threshold,
            "entropy_threshold": self.entropy_threshold,
            "process_noise": self.kalman_q,
            "measurement_noise": self.kalman_r,
            "k_threshold": self.kalman_k,
            "fast_ma": int(self.trend_fast_ma),
            "slow_ma": int(self.trend_slow_ma),
            "z_threshold": self.meanrev_z_threshold,
            "stop_loss_pct": self.stop_loss_pct,
            "take_profit_pct": self.take_profit_pct,
            "use_hull": self.use_hull >= 0.5,
            "hull_period": int(self.hull_period),
            # Pesos do Scorer
            "w_obi": self.w_obi,
            "w_tfi": self.w_tfi,
            "w_vpin": self.w_vpin,
            "w_oi": self.w_oi,
            "w_hurst": self.w_hurst,
            "w_entropy": self.w_entropy,
            "w_kalman": self.w_kalman,
            "w_dfa": self.w_dfa,
            "w_vol": self.w_vol,
            "w_stability": self.w_stability,
            "w_tsallis": self.w_tsallis,
            "w_lyapunov": self.w_lyapunov,
            "w_psd": self.w_psd,
            "w_autocorr": self.w_autocorr,
            "p_min_threshold": self.p_min_threshold,
            # MTF Params
            "use_mtf": self.use_mtf >= 0.5,
            "mtf_hurst_min": self.mtf_hurst_min,
            "mtf_kalman_confirm": self.mtf_kalman_confirm >= 0.5,
        }
