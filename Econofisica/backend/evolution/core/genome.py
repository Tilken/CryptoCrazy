"""
Genoma de estratégia econofísica.

Define todos os parâmetros evoluíveis com bounds e defaults.
Usa floats puros para compatibilidade com scipy.optimize.differential_evolution.
Parâmetros inteiros são arredondados no uso; booleanos usam threshold 0.5.
"""
import logging
import uuid
from dataclasses import dataclass, field, asdict
from typing import Optional
import numpy as np

logger = logging.getLogger(__name__)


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
    "p_min_threshold": (0.35, 0.65),  # Sprint A: teto 0.70→0.65, piso 0.40→0.35 (mais trades)
    "stop_loss_pct": (0.5, 5.0),
    "take_profit_pct": (1.0, 15.0),
    "position_size_pct": (1.0, 20.0),
    "use_dfa": (0.0, 1.0),
    "multi_scale": (0.0, 1.0),
    "use_lyapunov": (0.0, 1.0),  # Flag: ativar Lyapunov (custoso, OFF por default)
    "use_psd": (0.0, 1.0),       # Flag: ativar PSD beta
    # Leverage dinâmico
    "max_leverage": (1.0, 20.0),              # Alavancagem máxima
    "leverage_confidence_floor": (0.85, 0.95), # v2 2026-05-25: piso elevado 0.50→0.85 para reduzir turnover (entries só em alta convicção)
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
    # Tier 7: Ising Model (Econofísica 2.0)
    # Convention (2026-05-14): f_ising is HIGH when market is healthy (low
    # herding), so positive weight penalizes high-Ising trades (manada).
    # See backend/core/probability/scorer.py:154 for the formula.
    "w_ising_chi": (0.0, 2.0),
    "use_ising": (0.0, 1.0),                 # Flag: ativar features Ising
    # Regime hard-filter (2026-05-14): blocks counter-trend trades when Hurst
    # is above threshold. Genome can evolve `allow_counter_trend` if mean-rev
    # behaviour is actually beneficial on this market.
    "hurst_filter_threshold": (0.55, 0.80),
    "allow_counter_trend": (0.0, 1.0),
    # v2 2026-05-25: timeframe primário fixado em 4h. Bound restrito a [3.0, 3.49]
    # → int(idx) sempre = 3 = "240" (4h). Reduz turnover (TF maior = menos sinais).
    # Anterior: (0.0, 3.49) com 4 slots [5m, 15m, 1h, 4h].
    "timeframe_idx": (3.0, 3.49),
}

# Operational timeframe options (minutes string, matches Bybit + POLL_INTERVAL).
TIMEFRAME_MINUTES = ["5", "15", "60", "240"]
# Map TF minutes to robot_runner POLL_INTERVAL keys.
TF_TO_POLL_KEY = {"5": "5m", "15": "15m", "60": "1h", "240": "4h"}


def timeframe_idx_to_minutes(idx: float) -> str:
    i = max(0, min(int(idx), len(TIMEFRAME_MINUTES) - 1))
    return TIMEFRAME_MINUTES[i]


def timeframe_idx_to_poll_key(idx: float) -> str:
    return TF_TO_POLL_KEY[timeframe_idx_to_minutes(idx)]

# Parâmetros inteiros (arredondar no uso). timeframe_idx flora-se em get_timeframe().
INTEGER_PARAMS = {"hurst_window", "trend_fast_ma", "trend_slow_ma", "hull_period", "timeframe_idx"}

# Chaves em ordem determinística para vetor
GENOME_KEYS = list(GENOME_BOUNDS.keys())


# ──────────────────────────────────────────────────────────────────────────────
# GENOMA REDUZIDO v3 — Fase 0, 2026-09-28
# ──────────────────────────────────────────────────────────────────────────────
# A leva v2 ajustou 44 parametros livres com 49 a 187 trades: 1,11 a 4,25
# observacoes por parametro (mediana 2,09), contra as 10-30 da pratica padrao.
# E o orcamento real de busca era ~3520 avaliacoes (scipy usa
# popsize * n_params individuos: 5 * 44 = 220 por geracao x 16). Com 44 dims e
# 3520 trials, E[max Sharpe | sem edge] ~ 4,04 desvios-padrao — maior que
# qualquer Sharpe in-sample que a leva v2 produziu depois de corrigida a
# anualizacao (0,44 a 3,03).
#
# O v3 evolui 8 parametros e CONGELA os outros 36 nos valores para os quais os
# 15 genomas v2 convergiram, ou em valores teoricos. Isso leva obs/param de
# ~2 para ~12 e derruba o envelope de ruido de selecao.
#
# Base empirica do congelamento (consenso de sinal entre os 15 genomas v2):
#   w_kalman      15/15 positivo   media +1,158  -> EVOLUI (sinal central)
#   w_stability   15/15 positivo   media +1,275  -> EVOLUI (gate de regime)
#   w_ising_chi   15/15 positivo   media +1,220  -> congela em +1,22
#   w_entropy      0/15 positivo   media -1,055  -> congela em -1,06
#   w_vol          0/15 positivo   media -1,042  -> congela em -1,04
#   w_vpin         0/15 positivo   media -0,888  -> congela em -0,89
# Os 6 unanimes descrevem UMA tese: comprar quando o Kalman diz barato, com
# regime estavel, entropia baixa, volatilidade baixa, fluxo nao-toxico e
# suscetibilidade de Ising alta. O v3 mantem a tese e evolui so a intensidade
# dos dois pesos centrais + a economia do trade.

EVOLVABLE_KEYS_V3 = [
    "w_kalman",             # intensidade do sinal de valor justo
    "w_stability",          # intensidade do gate de regime
    "p_min_threshold",      # seletividade de entrada
    "stop_loss_pct",        # economia do trade
    "take_profit_pct",
    "position_size_pct",
    "max_leverage",
    "leverage_confidence_floor",  # controla turnover e alavancagem efetiva
]

# NOTA (Fase 0 2026-09-29): `hurst_filter_threshold` e `allow_counter_trend`
# NAO entram aqui porque o BACKTEST OS IGNORA. Ambos tem 0 ocorrencias em
# fitness.py e scorer.py — sao implementados so em robot_runner.py:722-727,
# no caminho de execucao live. Um sweep confirmou efeito zero: variar
# hurst_filter de 0,60 a 0,80 e allow_ct de 0,0 a 1,0 deu contagens de trade
# IDENTICAS. Na primeira leva v3 eu os tinha posto entre os evoluiveis, de
# modo que a DE buscava 7 dimensoes uteis e 1 de ruido puro.
# E mais um caso da mesma familia do bug de leverage: parametro que existe no
# live e nao no backtest.

# Valores fixos para os 36 restantes. Pesos das features unanimes nas medias
# medidas; flags caras/nao-convergidas desligadas; resto em valor teorico.
FROZEN_V3 = {
    # pesos com consenso unanime na leva v2 (congelados na media medida)
    "w_entropy": -1.06,
    "w_vol": -1.04,
    "w_vpin": -0.89,
    "w_ising_chi": 1.22,
    # pesos sem consenso -> zero (nao entram no scorer)
    "w_hurst": 0.0,
    "w_dfa": 0.0,
    "w_tsallis": 0.0,
    "w_lyapunov": 0.0,
    "w_psd": 0.0,
    "w_autocorr": 0.0,
    "w_obi": 0.0,
    "w_tfi": 0.0,
    "w_oi": 0.0,
    # flags: mantem so as baratas que fazem parte da tese
    "use_ising": 1.0,
    "use_dfa": 1.0,
    "use_lyapunov": 0.0,   # O(n^2), peso sem consenso
    "use_psd": 0.0,
    "use_hull": 0.0,
    "use_mtf": 0.0,
    "multi_scale": 0.0,
    # regime / Kalman em valores teoricos (nao evoluidos)
    "hurst_window": 200.0,
    "hurst_trend_threshold": 0.60,
    "hurst_meanrev_threshold": 0.40,
    "entropy_threshold": 0.90,
    "kalman_q": 0.005,
    "kalman_r": 0.30,
    "kalman_k": 1.0,
    "trend_fast_ma": 12.0,
    "trend_slow_ma": 50.0,
    "meanrev_z_threshold": 2.0,
    "hull_period": 50.0,
    "mtf_hurst_min": 0.65,
    "mtf_kalman_confirm": 0.0,
    # Fase 0 2026-09-29 — CORRECAO. Estava congelado em 0.0, e isso estrangulou
    # a leva v3: BTC produziu 3 trades em 770 dias (fitness no piso duro -1.0,
    # DE sem gradiente). Dois motivos pelos quais 0.0 estava errado:
    #   (a) a tese que o v3 preserva e reversao ao valor justo de Kalman em
    #       regime calmo — que E contra-tendencia por natureza. Bloquear
    #       contra-tendencia bloqueia os trades da propria tese.
    #   (b) os DOIS genomas que passaram os gates da v2 tinham contra-tendencia
    #       PERMITIDA: BNB_t1 allow_ct=0,867 e XRP_t1 allow_ct=0,638.
    # O flag e booleano via `>= 0.5` (robot_runner.py:726).
    "allow_counter_trend": 1.0,        # live-only; os 2 que passaram na v2 tinham >0,5
    "hurst_filter_threshold": 0.696,   # live-only; media dos 15 genomas v2
    # operacional fixo
    "timeframe_idx": 3.0,         # 4h
}

# Sanidade: os dois conjuntos precisam cobrir exatamente os 44 genes.
_missing = set(GENOME_BOUNDS) - set(EVOLVABLE_KEYS_V3) - set(FROZEN_V3)
_overlap = set(EVOLVABLE_KEYS_V3) & set(FROZEN_V3)
assert not _missing, f"genes sem destino no v3: {sorted(_missing)}"
assert not _overlap, f"genes evoluidos E congelados: {sorted(_overlap)}"
assert all(k in GENOME_BOUNDS for k in EVOLVABLE_KEYS_V3), "chave evoluivel inexistente"


# ──────────────────────────────────────────────────────────────────────────────
# Simplification presets (combate overfitting via redução de graus-de-liberdade)
# ──────────────────────────────────────────────────────────────────────────────
# Usage: passar ao `run_evolution(lock_params=SIMPLIFICATION_PRESETS["minimal"])`.
# DE continua explorando todos os dims, mas o fitness usa os valores fixos —
# reduz efetivamente os DoF usados pelo scorer/strategy.

SIMPLIFICATION_PRESETS = {
    # "minimal": somente Hurst + Kalman; desliga tudo que é caro/opcional.
    # Reduz ~7 flags e 5 pesos ao zero = ~12 DoF a menos.
    "minimal": {
        "use_dfa": 0.0,
        "multi_scale": 0.0,
        "use_lyapunov": 0.0,
        "use_psd": 0.0,
        "use_hull": 0.0,
        "use_mtf": 0.0,
        "use_ising": 0.0,
        "w_tsallis": 0.0,
        "w_lyapunov": 0.0,
        "w_psd": 0.0,
        "w_autocorr": 0.0,
        "w_ising_chi": 0.0,
    },
    # "no_ising": mantém física básica, só desliga Ising (mais novo, menos testado).
    "no_ising": {
        "use_ising": 0.0,
        "w_ising_chi": 0.0,
    },
    # "no_expensive": desliga features caras (Lyapunov O(n²), LPPLS já é só pre-filter).
    "no_expensive": {
        "use_lyapunov": 0.0,
        "w_lyapunov": 0.0,
    },
    # "core_only": somente scorer weights core (hurst, entropy, kalman, vol, stability),
    # desliga TODOS os pesos auxiliares + todas flags (máxima simplicidade).
    "core_only": {
        "use_dfa": 0.0,
        "multi_scale": 0.0,
        "use_lyapunov": 0.0,
        "use_psd": 0.0,
        "use_hull": 0.0,
        "use_mtf": 0.0,
        "use_ising": 0.0,
        "w_dfa": 0.0,
        "w_tsallis": 0.0,
        "w_lyapunov": 0.0,
        "w_psd": 0.0,
        "w_autocorr": 0.0,
        "w_ising_chi": 0.0,
        "w_obi": 0.0,
        "w_tfi": 0.0,
        "w_vpin": 0.0,
        "w_oi": 0.0,
    },
}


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
    p_min_threshold: float = 0.50  # Sprint A: default 0.52→0.50 (gerar mais trades)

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
    leverage_confidence_floor: float = 0.87  # v2 2026-05-25: default elevado para reduzir turnover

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

    # Ising Model (Tier 7 — Econofísica 2.0)
    w_ising_chi: float = 0.5                # Convention 2026-05-14: positive penalizes herding

    # Regime hard-filter (2026-05-14)
    hurst_filter_threshold: float = 0.65
    allow_counter_trend: float = 0.0        # Default: block counter-trend in trending regime

    # Operational timeframe (2026-05-15) — floor to int idx of TIMEFRAME_MINUTES
    timeframe_idx: float = 3.0              # v2 2026-05-25: default 3 → "240" min (4h)
    use_ising: float = 0.0                  # OFF por default (evolução pode ligar)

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
        keys: Optional[list] = None,
        frozen: Optional[dict] = None,
    ) -> 'StrategyGenome':
        """
        Cria StrategyGenome a partir de vetor de floats (output do DE).

        Com `keys` o vetor e interpretado como APENAS esses genes, e `frozen`
        fornece os valores dos demais (genoma reduzido v3).
        """
        if keys is not None:
            kwargs = {}
            for i, key in enumerate(keys):
                if i >= len(vec):
                    break
                lo, hi = GENOME_BOUNDS[key]
                val = float(np.clip(float(vec[i]), lo, hi))
                if key in INTEGER_PARAMS:
                    val = float(np.clip(round(val), lo, hi))
                kwargs[key] = val
            for key, val in (frozen or {}).items():
                if key in cls.__dataclass_fields__:
                    kwargs[key] = float(val)
            return cls(
                **kwargs,
                genome_id=genome_id or str(uuid.uuid4()),
                generation=generation,
                parent_id=parent_id,
            )
        expected = len(GENOME_KEYS)
        if len(vec) < expected:
            logger.warning(
                f"from_vector: vetor tem {len(vec)} elementos, esperado {expected}. "
                f"Params faltantes usarao defaults: {GENOME_KEYS[len(vec):]}"
            )
        kwargs = {}
        for i, key in enumerate(GENOME_KEYS):
            if i < len(vec):
                val = float(vec[i])
                # V5 fix: validate bounds
                lo, hi = GENOME_BOUNDS[key]
                val = float(np.clip(val, lo, hi))
                if key in INTEGER_PARAMS:
                    val = float(round(val))
                    val = float(np.clip(val, lo, hi))  # re-clip after round
                kwargs[key] = val
            # else: usa default do dataclass (backward compat com vetores antigos)

        return cls(
            **kwargs,
            genome_id=genome_id or str(uuid.uuid4()),
            generation=generation,
            parent_id=parent_id,
        )

    @classmethod
    def bounds(cls, keys: Optional[list] = None) -> list:
        """
        Lista de (min, max) para scipy.optimize.differential_evolution.

        `keys=None` -> os 44 genes (comportamento historico).
        `keys=EVOLVABLE_KEYS_V3` -> so os 8 evoluiveis do v3, o que REDUZ de
        fato o espaco de busca (e nao apenas os DoF vistos pelo scorer, que era
        o que o mecanismo lock_params/SIMPLIFICATION_PRESETS fazia).
        """
        ks = keys if keys is not None else GENOME_KEYS
        return [GENOME_BOUNDS[k] for k in ks]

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
            # Ising
            "w_ising_chi": self.w_ising_chi,
            "use_ising": self.use_ising >= 0.5,
            # Regime hard-filter (2026-05-14)
            "hurst_filter_threshold": self.hurst_filter_threshold,
            "allow_counter_trend": self.allow_counter_trend,
            # Operational timeframe (2026-05-15)
            "timeframe_idx": self.timeframe_idx,
            "timeframe_minutes": self.get_timeframe_minutes(),
        }

    def get_timeframe_minutes(self) -> str:
        return timeframe_idx_to_minutes(self.timeframe_idx)

    def get_timeframe_poll_key(self) -> str:
        return timeframe_idx_to_poll_key(self.timeframe_idx)
