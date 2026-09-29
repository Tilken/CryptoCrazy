"""
Avaliador de fitness para genomas de estratégia.

Fitness composto (v3 — rescaled):
  0.35 × sharpe_norm              ← sortino/6.0, clipped [-1, 1]
  0.15 × calibration_bonus        ← max(0, (1-brier)-0.60), no negative penalty
  0.15 × profit_factor_norm
  - 0.15 × max_drawdown/100
  - 0.20 × trade_penalty²         ← adaptive target: max(20, n_oos_bars//500)

Hard floor: n_trades < 10 → fitness = -1.0

Suporta LONG e SHORT trades (duplica oportunidades de trade).

Walk-forward validation: fitness calculado no out-of-sample (últimos 30%).
Suporta rolling walk-forward via evaluate_genome_walk_forward().

─── Otimizações de velocidade ────────────────────────────────────────────────
1. Imports no topo do módulo (não dentro do loop).
2. Kalman pré-computado UMA VEZ para o dataset completo (O(n) vs O(n²)).
3. Janela de lookback fixa para strategy.compute (evita df crescente + .copy()).
4. Cache de features físicas: recomputa apenas a cada PHYSICS_INTERVAL barras.
5. returns_full pré-computado antes do loop.
"""
import logging
import numpy as np
import pandas as pd
from dataclasses import dataclass
from typing import Optional, List

import numba

from backend.core.strategies import get_strategy
from backend.core.strategies.base import BaseStrategy
from backend.core.execution.sizing import (
    effective_leverage as _sz_effective_leverage,
    size_position as _sz_size_position,
    MAX_EFFECTIVE_LEVERAGE as _SZ_LEV_CAP,
)
from backend.core.physics.features import PhysicsFeatures
from backend.core.probability.scorer import TradeScorer, ScorerWeights
from backend.core.probability.calibration import brier_score
from backend.evolution.core.genome import StrategyGenome

logger = logging.getLogger(__name__)

# Intervalo de atualização das features físicas (em barras).
# 20 barras de 15m = 5 horas. Features fisicas mudam lentamente.
_PHYSICS_INTERVAL = 20
_MICRO_INTERVAL = 5  # Microestrutura OHLCV proxies a cada 5 bars (leves)

# Janela de lookback mínima para strategy.compute.
_MIN_LOOKBACK = 200

# Mínimo de trades para não cair no hard floor de fitness
# Sprint A (2026-03-01): 10→30 para forçar diversificação temporal
_MIN_TRADES_FLOOR = 30

# Abaixo disto = rejeição imediata (fitness = -1.0, sem chance de sobreviver)
_MIN_TRADES_HARD_REJECT = 10

# Sprint D: Thresholds proporcionais para janelas WF individuais (~22 dias OOS)
# Racional: 30 trades/365d × 22d_OOS ≈ 1.8 trades esperados por janela
# Floor proporcional: usar mínimo absoluto sensato (3 hard, 8 soft)
_MIN_TRADES_WF_HARD_REJECT = 3   # Hard reject por janela WF individual
_MIN_TRADES_WF_FLOOR = 8         # Floor soft por janela WF individual

# Custos de transação realistas (Bybit VIP0 taker = 0.1% por lado)
# Round-trip: 0.2% (entry fee + exit fee). Sem isto, todas as métricas estão infladas.
_DEFAULT_FEE_RATE = 0.001

# Threshold de trade count para penalidade quadrática
_TRADE_TARGET = 50

# Degrees-of-freedom: n_trades minimo por parametro EVOLUIDO.
#
# Fase 0 (2026-09-28): 2,0 -> 10,0. A regra de "2 trades por parametro" era um
# selo de aprovacao para o overfitting: a leva v2 ajustou 44 parametros livres
# com 49 a 187 trades (1,11 a 4,25 obs/param, mediana 2,09) e a penalidade de
# DoF nem chegava a morder. A pratica padrao em aprendizado estatistico e
# 10-30 observacoes por parametro.
#
# `_DOF_BASE_PARAMS` deixa de ser 28 hardcoded: o numero de parametros e lido
# do conjunto que a evolucao REALMENTE esta buscando (8 no genoma v3, 44 no
# legado), via _dof_param_count(). Fixar em 28 fazia a penalidade ignorar a
# reducao de espaco de busca.
_DOF_TRADES_PER_PARAM = 10.0
_DOF_BASE_PARAMS = 28  # fallback para o genoma legado de 44 genes
_DOF_PENALTY_MAX = 0.12  # Penalidade máxima por insuficiência de DoF


def funding_per_bar(bar_minutes: float) -> float:
    """
    Funding pro-rata por barra, como fração do notional.

    Perp liquida funding a cada 8h (480 min). Uma barra de 4h paga metade da
    taxa de 8h. Retorna 0 quando desabilitado em settings.
    """
    try:
        from backend.config.settings import settings

        if not settings.funding_enabled:
            return 0.0
        return float(settings.funding_rate_8h) * (float(bar_minutes) / 480.0)
    except Exception:
        return 0.0


def trade_floors(
    n_bars_window: int,
    bar_minutes: float,
    n_params: int,
    wf_window_mode: bool = False,
) -> tuple:
    """
    Pisos de contagem de trades PROPORCIONAIS à janela avaliada.

    Semana 1 (2026-09-29) — a patologia que este helper resolve.

    O maquinário de fitness usava contagens ABSOLUTAS (_MIN_TRADES_FLOOR=30,
    _MIN_TRADES_HARD_REJECT=10 na janela cheia; 8 e 3 por janela WF). Isso
    pressupõe um turnover que o design v2 não produz: a estratégia faz 10-141
    trades em 770 dias. Consequências medidas nesta sessão:

      * com WF de 5 janelas, cada janela de teste recebia 2-5 trades — abaixo
        do hard reject de 3 — e o fitness virava -1.0 para toda a população;
      * na janela cheia, 10-29 trades caíam no cap de -1.0 (removido), um
        plateau que cobria ~2/3 do espaço alcançável.

    Em ambos os casos a DE otimizava uma constante. A v2 cortou turnover para
    reduzir fees e, ao fazer isso, quebrou o próprio otimizador.

    O piso agora deriva de PODER ESTATÍSTICO, não de um número mágico:
    para estimar um Sharpe você quer ~10 observações por parâmetro livre
    (`_DOF_TRADES_PER_PARAM`), escalado pela fração da janela avaliada.

        soft_floor  = DOF_TRADES_PER_PARAM * n_params * fração_da_janela
        hard_reject = soft_floor / 8, nunca abaixo de 3

    A divisão de trabalho importa: o `hard_reject` é só o mínimo NUMÉRICO
    (abaixo dele um Sortino não significa nada e o fitness vira -1.0, que é um
    penhasco por construção). O poder estatístico é trabalho do `soft_floor`,
    que alimenta a `progressive_trade_penalty` CONTÍNUA. Se o hard_reject
    carregasse a exigência de poder estatístico (soft_floor/3 = 27 na janela
    cheia), ele rejeitaria a mediana do espaço alcançável (~22 trades) e
    recriaria o plateau que esta sessão acabou de remover.

    `fração_da_janela` usa 2 anos de barras como referência, de modo que uma
    janela WF de 1/5 do histórico exige 1/5 dos trades — e não o mesmo número
    absoluto que a janela cheia.

    Retorna (hard_reject, soft_floor), ambos inteiros >= 3.
    """
    bars_2y = (2 * 365 * 24 * 60) / max(bar_minutes, 1.0)
    frac = max(0.05, min(1.0, float(n_bars_window) / max(bars_2y, 1.0)))
    soft = _DOF_TRADES_PER_PARAM * max(1, int(n_params)) * frac
    soft_floor = max(3, int(round(soft)))
    hard_reject = max(3, int(round(soft_floor / 8.0)))
    if wf_window_mode:
        # Janela WF já vem curta; o `frac` acima cuida da escala. Mantém o piso
        # mínimo de 3 para não aceitar janelas sem informação nenhuma.
        hard_reject = max(3, min(hard_reject, soft_floor))
    return hard_reject, soft_floor


def _resolve_n_trials(explicit: Optional[int] = None) -> int:
    """
    Nº de avaliações já feitas pela busca, para a correção de multiple testing
    do DSR.

    Fase 0 2026-09-29 — BUG. Isto era lido APENAS do thread-local
    `engine._de_context.current`, que o engine seta na thread PRINCIPAL. As
    avaliações rodam em workers de um ThreadPoolExecutor, onde o thread-local
    NAO esta setado, entao caia sempre no default n_trials=1 — isto e, a
    correcao de multiple testing do DSR NUNCA se aplicava durante a evolucao.

    Efeito medido no genoma f8e1b5a2 do run 4 (BTC, 22 trades, 440 avaliacoes):
        n_trials=1   -> DSR 0.9494   <- o que era reportado (JSON: 0.9893)
        n_trials=440 -> DSR 0.0000   <- o valor correto
    Ou seja, o gate "DSR >= 0.95" continuava passando de graca mesmo depois de
    corrigidas as unidades. Agora o engine passa n_trials explicitamente.
    """
    if explicit is not None and explicit >= 1:
        return int(explicit)
    try:
        from backend.evolution.core.engine import _de_context

        return int((getattr(_de_context, "current", None) or {}).get("_n_evals", 1))
    except Exception:
        return 1


def _dof_param_count(fallback: int = _DOF_BASE_PARAMS) -> int:
    """Nº de parâmetros que a evolução corrente está de fato buscando."""
    try:
        from backend.evolution.core.engine import _de_context

        ctx = getattr(_de_context, "current", None) or {}
        keys = ctx.get("evolvable_keys")
        if keys:
            return len(keys)
    except Exception:
        pass
    return fallback


@dataclass
class FitnessResult:
    genome_id: str
    fitness: float
    sharpe: float
    brier_score: float
    max_drawdown: float
    n_trades: int
    profit_factor: float
    win_rate: float
    total_return_pct: float
    n_longs: int = 0
    n_shorts: int = 0
    sortino: float = 0.0
    dsr: float = 0.0  # Deflated Sharpe Ratio [0,1]
    skewness: float = 0.0  # Realized skewness dos trade returns
    error: Optional[str] = None
    equity_curve: Optional[list] = None  # Per-bar equity for portfolio optimization
    # 2026-05-08: behavioral fingerprint (32-byte sign pattern) — sempre populado.
    # Permite o engine detectar colapso comportamental sem manter o equity_curve
    # inteiro em memoria (32 bytes vs ~40KB por eval).
    equity_fingerprint: bytes = b""


def _compute_equity_fingerprint(bar_equity_arr, n_bins: int = 32) -> bytes:
    """Comprime equity-curve em sign-pattern de N bins para diversidade.

    Usado dentro do fitness path para popular FitnessResult.equity_fingerprint
    sem precisar guardar o curve completo em cache.
    """
    if bar_equity_arr is None:
        return b""
    arr = np.asarray(bar_equity_arr, dtype=np.float64)
    if arr.size < 2:
        return b""
    returns = np.diff(arr) / np.maximum(np.abs(arr[:-1]), 1e-10)
    if returns.size < n_bins:
        signs = (returns > 0).astype(np.uint8)
        out = np.zeros(n_bins, dtype=np.uint8)
        out[: signs.size] = signs
        return bytes(out)
    chunks = np.array_split(returns, n_bins)
    signs = np.array([1 if c.mean() > 0 else 0 for c in chunks], dtype=np.uint8)
    return bytes(signs)


# Pesos do fitness (rebalanceados v2 — mais peso em trade count e drawdown)
W_SHARPE = 0.35
W_CALIBRATION = 0.15
W_PROFIT_FACTOR = 0.15
W_DRAWDOWN = 0.15
W_TRADE_COUNT = 0.20


_MINUTES_PER_YEAR = 365.0 * 24.0 * 60.0


def trades_per_year(n_trades: int, n_bars: int, bar_minutes: float) -> float:
    """
    Taxa REAL de trades por ano na janela avaliada.

    Fase 0 (2026-09-28) — bug de unidade corrigido. `_compute_sharpe` recebia
    retornos POR TRADE e anualizava com sqrt(252), o que só está certo se
    houver 252 trades/ano. A leva v2 fazia 24 a 94 trades/ano, então todo
    Sharpe/Sortino reportado estava inflado por sqrt(252/taxa_real) — fator
    médio medido de 2,36x. Sharpe 6,30 do BNB era, de fato, 3,03.

    Retorna 0.0 quando não há como estimar (o chamador então reporta 0).
    """
    if n_trades < 2 or n_bars <= 0 or bar_minutes <= 0:
        return 0.0
    window_years = (n_bars * bar_minutes) / _MINUTES_PER_YEAR
    if window_years <= 1e-9:
        return 0.0
    return float(n_trades) / window_years


def _compute_sharpe(returns: list, periods_per_year: float = 252) -> float:
    """
    Sharpe anualizado. `periods_per_year` DEVE ser a frequência real dos
    `returns` (trades/ano quando os returns são por-trade) — ver trades_per_year().
    """
    if len(returns) < 2:
        return 0.0
    if periods_per_year <= 0:
        return 0.0
    r = np.array(returns, dtype=float)
    std = np.std(r, ddof=1)
    if std < 1e-10:
        return 0.0
    return float((np.mean(r) / std) * np.sqrt(periods_per_year))


def _sharpe_per_observation(returns: list) -> float:
    """
    Sharpe POR OBSERVAÇÃO (não anualizado). É a escala correta para o DSR,
    cujo benchmark E[max SR] também é por-observação.
    """
    if len(returns) < 2:
        return 0.0
    r = np.array(returns, dtype=float)
    std = np.std(r, ddof=1)
    if std < 1e-10:
        return 0.0
    return float(np.mean(r) / std)


_SORTINO_MIN_DOWNSIDE = 3


def _compute_sortino(returns: list, periods_per_year: float = 252, target: float = 0.0) -> float:
    """
    Sortino ratio — penaliza apenas downside volatility.

    Melhor que Sharpe para crypto: não penaliza ganhos grandes (upside vol).
    Sortino = (mean_r - target) / downside_std * sqrt(N)

    MED-07 fix: quando o número de retornos abaixo do target é muito pequeno
    (< 3), o denominador é estatisticamente instável e pode inflar o ratio
    artificialmente (ou explodir se len(downside)==0). Usamos o desvio-padrão
    total como proxy conservador, que nunca é zero salvo retornos idênticos
    e preserva a escala do Sortino sem explodir o fitness.
    """
    if len(returns) < 2:
        return 0.0
    r = np.array(returns, dtype=float)
    excess = r - target
    mean_excess = float(np.mean(excess))
    downside = r[r < target] - target

    if len(downside) < _SORTINO_MIN_DOWNSIDE:
        total_std = float(np.std(r, ddof=1)) if len(r) > 1 else 0.0
        if total_std < 1e-10:
            return 0.0
        return float((mean_excess / total_std) * np.sqrt(periods_per_year))

    downside_std = float(np.sqrt(np.mean(downside ** 2)))
    if downside_std < 1e-10:
        return 0.0
    return float((mean_excess / downside_std) * np.sqrt(periods_per_year))


def _compute_deflated_sharpe(
    observed_sharpe: float,
    n_returns: int,
    skewness: float,
    kurtosis_excess: float,
    n_trials: int,
) -> float:
    """
    Deflated Sharpe Ratio — Bailey & Lopez de Prado (2014).

    Corrige Sharpe observado pelo numero de tentativas (selection bias),
    skewness e kurtosis dos retornos.

    DSR < 0.95 → Sharpe provavelmente espurio (apareceu por sorte/otimizacao).

    Args:
        observed_sharpe: Sharpe ratio observado (annualizado)
        n_returns: Numero de retornos na amostra
        skewness: Skewness dos retornos
        kurtosis_excess: Excess kurtosis dos retornos (kurtosis - 3)
        n_trials: Total de genomas avaliados (multiple testing correction)

    Returns:
        dsr: Probabilidade de o Sharpe ser genuino [0, 1]
    """
    from scipy.stats import norm

    if n_returns < 2 or n_trials < 1:
        return 0.0

    # Expected maximum Sharpe under null hypothesis (multiple testing)
    if n_trials < 2:
        e_max_sr = 0.0
    else:
        ln_k = np.log(n_trials)
        euler = 0.5772156649
        e_max_sr = (
            np.sqrt(2 * ln_k) * (1 - euler / (2 * ln_k))
            + euler / (2 * np.sqrt(2 * ln_k))
        )

    # Standard error of SR (adjusted for non-normality)
    sr = observed_sharpe
    se_sr = np.sqrt(
        (1.0 + 0.5 * sr**2 - skewness * sr + (kurtosis_excess / 4.0) * sr**2)
        / max(n_returns - 1, 1)
    )

    if se_sr < 1e-10:
        return 1.0 if observed_sharpe > 0 else 0.0

    z = (observed_sharpe - e_max_sr) / se_sr
    return float(np.clip(norm.cdf(z), 0.0, 1.0))


def _compute_max_drawdown(equity_curve: list) -> float:
    if not equity_curve:
        return 0.0
    peak = equity_curve[0]
    max_dd = 0.0
    for val in equity_curve:
        peak = max(peak, val)
        dd = (peak - val) / peak * 100 if peak > 0 else 0
        max_dd = max(max_dd, dd)
    return max_dd


def _profit_factor(trades: list) -> float:
    gains = sum(t["pnl"] for t in trades if t["pnl"] > 0)
    losses = sum(abs(t["pnl"]) for t in trades if t["pnl"] < 0)
    if losses < 1e-10:
        return gains if gains > 0 else 1.0
    return gains / losses


def _compute_physics_base(
    prices: np.ndarray,
    returns_full: np.ndarray,
    i: int,
    volumes: np.ndarray = None,
    opens: np.ndarray = None,
    highs: np.ndarray = None,
    lows: np.ndarray = None,
    timeframe: str = "15m",
) -> tuple:
    """
    Features fisicas BASE — independentes do genoma.
    Resultado cacheavel globalmente entre todos os genomas.
    Retorna 9-tupla: (entropy, vr, lt, ts, autocorr, skewness, illiquidity, dfa_a, psd_b)

    MED-09: timeframe (default "15m" — evolution operational TF) é propagado ao
    Yang-Zhang para annualização correta.
    MED-21: Hurst REMOVIDO deste tuple — depende de genome.hurst_window, calculado
    em `_compute_physics_block` (genome-conditional, igual Lyapunov/Ising).
    """
    ret_50 = returns_full[max(0, i - 50):i]

    entropy = BaseStrategy.shannon_entropy(ret_50) if len(ret_50) > 1 else 0.5

    vr = 1.0
    if i >= 21 and opens is not None and highs is not None and lows is not None:
        # Yang-Zhang volatility (14x more efficient than close-to-close)
        s = max(0, i + 1 - 70)
        e = i + 1
        vr = PhysicsFeatures.yang_zhang_volatility(opens[s:e], highs[s:e], lows[s:e], prices[s:e], window=20, timeframe=timeframe)
        if vr <= 0 or not np.isfinite(vr):
            vr = 1.0
    elif i >= 64:
        close_vr = prices[max(0, i + 1 - 70):i + 1]
        vr = PhysicsFeatures.volatility_regime(close_vr).vol_ratio

    lt = 3.0
    if i >= 20:
        lt = PhysicsFeatures.levy_tail_index(returns_full[max(0, i - 100):i])

    ts = 0.5
    ret_ts = returns_full[max(0, i - 100):i]
    if len(ret_ts) >= 10:
        ts = PhysicsFeatures.tsallis_entropy(ret_ts)

    autocorr = 0.0
    ret_ac = returns_full[max(0, i - 60):i]
    if len(ret_ac) >= 12:
        autocorr = PhysicsFeatures.return_autocorrelation(ret_ac)

    skewness = 0.0
    ret_sk = returns_full[max(0, i - 60):i]
    if len(ret_sk) >= 10:
        skewness = PhysicsFeatures.realized_skewness(ret_sk)

    illiquidity = 0.0
    if volumes is not None and i >= 10:
        ret_am = returns_full[max(0, i - 20):i]
        vol_am = volumes[max(0, i - 20):i]
        if len(ret_am) >= 5 and len(vol_am) >= 5:
            illiquidity = PhysicsFeatures.amihud_illiquidity(ret_am, vol_am)

    # DFA e PSD: computados sempre (custo baixo), genoma decide se usa
    dfa_a = 0.5
    ret_dfa = returns_full[max(0, i - 200):i]
    if len(ret_dfa) >= 40:
        dfa_a = PhysicsFeatures.dfa(ret_dfa)

    psd_b = 1.0
    ret_psd = returns_full[max(0, i - 200):i]
    if len(ret_psd) >= 32:
        psd_b = PhysicsFeatures.psd_beta(ret_psd)

    return (entropy, vr, lt, ts, autocorr, skewness, illiquidity, dfa_a, psd_b)


def _compute_physics_block(
    genome: StrategyGenome,
    prices: np.ndarray,
    returns_full: np.ndarray,
    i: int,
    highs: np.ndarray = None,
    lows: np.ndarray = None,
    opens: np.ndarray = None,
    volumes: np.ndarray = None,
    global_cache: dict = None,
    timeframe: str = "15m",
) -> tuple:
    """
    Computa features fisicas para uma barra. Retorna 13-tupla.
    Usa cache global para features base (compartilhado entre genomas).

    Shared-feature cache (2026-05-14):
      ``global_cache`` agora também guarda os resultados de features
      conditional-mas-genome-independent (Lyapunov, Ising chi, multi-scale RS,
      Hurst-por-janela) sob chaves tupla, para reuso entre os 40+ genomas que
      avaliam a mesma janela WF. Antes: 40 evals × WF window → 40 chamadas de
      Lyapunov/Ising por bloco. Depois: 1 chamada por bloco.
    """
    block = i // _PHYSICS_INTERVAL

    # Features base (independentes do genoma) — cache global
    # Usa .get() atômico (thread-safe sob GIL) ao invés de check-then-read
    base = global_cache.get(block) if global_cache is not None else None
    if base is None:
        base = _compute_physics_base(prices, returns_full, i, volumes, opens, highs, lows, timeframe=timeframe)
        if global_cache is not None:
            global_cache[block] = base  # dict assignment é atômico sob GIL

    entropy, vr, lt, ts, autocorr, skewness, illiquidity, dfa_a, psd_b = base

    # Hurst — depende de genome.hurst_window mas é genome-independent dado window.
    # Cacheia por (block, hurst_window): se 2 genomas têm a mesma janela,
    # calculamos só uma vez.
    hurst_window = int(genome.hurst_window)
    hurst_win = min(hurst_window, i + 1)
    if hurst_win >= 8:
        hurst_key = ("hurst", block, hurst_window)
        hurst = global_cache.get(hurst_key) if global_cache is not None else None
        if hurst is None:
            hurst = BaseStrategy.hurst_exponent(prices[max(0, i + 1 - hurst_win):i + 1])
            if global_cache is not None:
                global_cache[hurst_key] = hurst
    else:
        hurst = 0.5

    # Features condicionais (dependem do genoma)
    # DFA: usa resultado do cache se genoma nao ativa, retorna default
    if genome.use_dfa < 0.5:
        dfa_a = 0.5

    # PSD: idem
    if genome.use_psd < 0.5:
        psd_b = 1.0

    # Multi-scale Hurst — gated by use_multi_scale, mas computação é
    # genome-independent. Cacheia por block.
    rs = 0.5
    if genome.multi_scale >= 0.5 and i >= 30:
        ms_key = ("ms", block)
        rs_cached = global_cache.get(ms_key) if global_cache is not None else None
        if rs_cached is None:
            close_ms = prices[max(0, i + 1 - 350):i + 1]
            rs_cached = PhysicsFeatures.multi_scale_hurst(close_ms).regime_stability
            if global_cache is not None:
                global_cache[ms_key] = rs_cached
        rs = rs_cached

    # Lyapunov — computação é genome-independent (janela fixa 150), gated por flag.
    # Cacheia por block — o feature mais caro e mais beneficiado pelo cache.
    ly = 0.0
    if genome.use_lyapunov >= 0.5:
        ly_key = ("ly", block)
        ly_cached = global_cache.get(ly_key) if global_cache is not None else None
        if ly_cached is None:
            close_ly = prices[max(0, i + 1 - 150):i + 1]
            if len(close_ly) >= 20:
                ly_cached = PhysicsFeatures.lyapunov_exponent(close_ly)
            else:
                ly_cached = 0.0
            if global_cache is not None:
                global_cache[ly_key] = ly_cached
        ly = ly_cached

    # Ising susceptibility — computação é genome-independent (janela fixa 100).
    # Default 0.5 = NEUTRO quando use_ising desligado. Antes era 0.0 (que
    # significaria "mercado totalmente saudável" e dava bônus máximo no scorer).
    ising_chi = 0.5
    if genome.use_ising >= 0.5:
        is_key = ("is", block)
        is_cached = global_cache.get(is_key) if global_cache is not None else None
        if is_cached is None:
            ret_ising = returns_full[max(0, i - 100):i]
            if len(ret_ising) >= 20:
                from backend.core.physics.social_field import IsingModel
                spins = IsingModel.returns_to_spins(ret_ising)
                is_cached = IsingModel.susceptibility(spins)
            else:
                is_cached = 0.5
            if global_cache is not None:
                global_cache[is_key] = is_cached
        ising_chi = is_cached

    return (hurst, entropy, dfa_a, vr, rs, lt, ts, ly, psd_b, autocorr, skewness, illiquidity, ising_chi)


# ─── Numba JIT Trade Execution Kernel ─────────────────────────────────────
# Pré-computa signals e features em Python, executa trades em código compilado.
# ~50-100x mais rápido que o loop Python equivalente.

@numba.njit(cache=True, nogil=True)
def _numba_trade_loop(
    signals,      # int64[N]: 1=buy, -1=sell, 0=hold
    p_wins,       # float64[N]: P(win) para cada barra
    prices,       # float64[N]: close prices
    highs,        # float64[N]: high prices
    lows,         # float64[N]: low prices
    vpin_arr,     # float64[N]: VPIN para posicao scaling
    skewness_arr, # float64[N]: realized skewness
    illiq_arr,    # float64[N]: Amihud illiquidity
    # Genome params (scalars)
    p_min_threshold,
    stop_loss_pct,
    take_profit_pct,
    max_leverage,
    lev_floor,
    fee_rate,     # float64: fee por lado (0.001 = 0.1% Bybit VIP0 taker)
    pos_pct_frac, # float64: fracao do capital CORRENTE usada como margem (0.10 = 10%)
    capital_init,
    # Loop range
    start_idx,
    end_idx,
    # v2 2026-05-25: min hold gate (em bars; 0 = desabilitado)
    min_hold_bars=0,
    # Fase 0 2026-09-28: funding por barra, fracao do notional.
    # = funding_rate_8h * (minutos_por_barra / 480). Long paga, short recebe.
    funding_per_bar=0.0,
):
    """
    Trade execution loop compilado com Numba.

    Retorna:
        trade_pnls: float64[max_trades] - PnL de cada trade
        trade_pcts: float64[max_trades] - PnL % de cada trade
        trade_dirs: int64[max_trades] - 1=long, -1=short
        trade_p_wins: float64[max_trades] - P(win) na abertura
        n_trades: int - total de trades
        n_longs: int
        n_shorts: int
        equity: float64[N+1] - curva de equity (trade-close snapshots)
        equity_len: int - comprimento real da equity
        cap: float64 - capital final
        bar_equity: float64[N+2] - per-bar mark-to-market equity
        bar_eq_len: int - comprimento real da bar_equity
    """
    n = end_idx - start_idx
    max_trades = n // 2 + 1  # Máximo possível de trades

    trade_pnls = np.empty(max_trades, dtype=np.float64)
    trade_pcts = np.empty(max_trades, dtype=np.float64)
    trade_dirs = np.empty(max_trades, dtype=np.int64)
    trade_p_wins = np.empty(max_trades, dtype=np.float64)
    equity = np.empty(n + 2, dtype=np.float64)
    bar_equity = np.empty(n + 2, dtype=np.float64)

    cap = capital_init
    equity[0] = cap
    bar_equity[0] = cap
    eq_idx = 1
    bar_eq_idx = 1

    n_trades = 0
    n_longs = 0
    n_shorts = 0

    # Position state: 0=no position, 1=long, -1=short
    pos_dir = 0
    pos_entry = 0.0
    pos_qty = 0.0
    pos_notional = 0.0   # exposição total
    pos_margin = 0.0     # capital bloqueado = notional / lev  (Fase 0)
    pos_funding = 0.0    # funding acumulado (custo>0 para long, receita<0 short)
    pos_eq_open = 0.0    # equity no instante da abertura (base do pnl_pct)
    pos_sl = 0.0
    pos_tp = 0.0
    pos_p_win = 0.5
    pos_open_idx = 0  # v2: idx de abertura para min_hold gate

    max_lev_allowed = min(max_leverage, 10.0)
    sl_mult_long = 1.0 - stop_loss_pct / 100.0
    tp_mult_long = 1.0 + take_profit_pct / 100.0
    sl_mult_short = 1.0 + stop_loss_pct / 100.0
    tp_mult_short = 1.0 - take_profit_pct / 100.0

    for idx in range(start_idx, end_idx):
        current_price = prices[idx]
        high_price = highs[idx]
        low_price = lows[idx]
        signal = signals[idx]
        p_win = p_wins[idx]
        vpin = vpin_arr[idx]
        skew = skewness_arr[idx]
        illiq = illiq_arr[idx]

        # ── Stops check ──
        if pos_dir != 0:
            sl_hit = False
            tp_hit = False
            if pos_dir == 1:  # long
                if pos_sl > 0 and low_price <= pos_sl:
                    sl_hit = True
                if pos_tp > 0 and high_price >= pos_tp:
                    tp_hit = True
            else:  # short
                if pos_sl > 0 and high_price >= pos_sl:
                    sl_hit = True
                if pos_tp > 0 and low_price <= pos_tp:
                    tp_hit = True

            if sl_hit or tp_hit:
                if sl_hit:
                    exit_p = pos_sl
                else:
                    exit_p = pos_tp
                if pos_dir == 1:
                    exit_p *= (1.0 - fee_rate)
                    pnl = (exit_p - pos_entry) * pos_qty
                else:
                    exit_p *= (1.0 + fee_rate)
                    pnl = (pos_entry - exit_p) * pos_qty
                pnl -= pos_funding
                cap += pos_margin + pnl
                if cap <= 0.0:
                    cap = 0.0
                eq_safe = pos_eq_open if pos_eq_open > 1e-8 else 1e-8
                pnl_pct = pnl / eq_safe

                trade_pnls[n_trades] = pnl
                trade_pcts[n_trades] = pnl_pct
                trade_dirs[n_trades] = pos_dir
                trade_p_wins[n_trades] = pos_p_win
                n_trades += 1

                equity[eq_idx] = cap
                eq_idx += 1
                pos_dir = 0
                bar_equity[bar_eq_idx] = cap
                bar_eq_idx += 1
                if cap <= 0.0:
                    break
                continue

        # ── Risk modifiers ──
        risk_mult = 1.0
        if skew < -1.0:
            risk_mult *= 0.75
        # VPIN position scaling
        if vpin > 0.5:
            vpin_scale = 1.0 - 0.75 * min(1.0, (vpin - 0.5) / 0.5)
            rm = max(0.25, vpin_scale)
            risk_mult *= rm
        slippage = 0.001 if illiq > 0.7 else 0.0

        # ── Leverage ──
        eff_lev = 1.0
        if max_lev_allowed > 1.01:
            p_excess = max(0.0, p_win - lev_floor)
            p_range = max(0.01, 1.0 - lev_floor)
            lr = min(1.0, p_excess / p_range)
            eff_lev = 1.0 + (max_lev_allowed - 1.0) * lr
            if eff_lev < 1.0:
                eff_lev = 1.0
            if eff_lev > 10.0:
                eff_lev = 10.0

        # ── Trade execution ──
        # OPEN LONG — fee na entrada: entry price ajustado para cima
        if signal == 1 and pos_dir == 0 and p_win >= p_min_threshold:
            # Fase 0: semantica de MARGEM (espelha core/execution/sizing.py).
            margin = cap * pos_pct_frac * risk_mult
            notional = margin * eff_lev
            if notional > 1.0 and margin <= cap:
                entry_p = current_price * (1.0 + fee_rate)
                qty = notional / entry_p
                pos_eq_open = cap
                cap -= margin
                pos_dir = 1
                pos_entry = entry_p
                pos_qty = qty
                pos_notional = notional
                pos_margin = margin
                pos_funding = 0.0
                pos_sl = current_price * sl_mult_long
                pos_tp = current_price * tp_mult_long
                pos_p_win = p_win
                pos_open_idx = idx  # v2: registrar idx pra min_hold gate
                n_longs += 1

        # CLOSE LONG — fee na saída + slippage
        # v2: min_hold gate aplicado APENAS a close-by-signal (SL/TP sempre ativos)
        elif signal == -1 and pos_dir == 1 and (idx - pos_open_idx) >= min_hold_bars:
            exit_p = current_price * (1.0 - slippage) * (1.0 - fee_rate)
            pnl = (exit_p - pos_entry) * pos_qty
            pnl -= pos_funding
            cap += pos_margin + pnl
            if cap <= 0.0:
                cap = 0.0
            eq_safe = pos_eq_open if pos_eq_open > 1e-8 else 1e-8
            pnl_pct = pnl / eq_safe

            trade_pnls[n_trades] = pnl
            trade_pcts[n_trades] = pnl_pct
            trade_dirs[n_trades] = 1
            trade_p_wins[n_trades] = pos_p_win
            n_trades += 1

            equity[eq_idx] = cap
            eq_idx += 1
            pos_dir = 0
            if cap <= 0.0:
                bar_equity[bar_eq_idx] = cap
                bar_eq_idx += 1
                break

        # OPEN SHORT — fee na entrada: entry price ajustado para baixo
        elif signal == -1 and pos_dir == 0 and p_win >= p_min_threshold:
            margin = cap * pos_pct_frac * risk_mult
            notional = margin * eff_lev
            if notional > 1.0 and margin <= cap:
                entry_p = current_price * (1.0 - fee_rate)
                qty = notional / entry_p
                pos_eq_open = cap
                cap -= margin
                pos_dir = -1
                pos_entry = entry_p
                pos_qty = qty
                pos_notional = notional
                pos_margin = margin
                pos_funding = 0.0
                pos_sl = current_price * sl_mult_short
                pos_tp = current_price * tp_mult_short
                pos_p_win = p_win
                pos_open_idx = idx  # v2: registrar idx pra min_hold gate
                n_shorts += 1

        # CLOSE SHORT — fee na saída + slippage
        # v2: min_hold gate (SL/TP do bloco acima sempre ativos)
        elif signal == 1 and pos_dir == -1 and (idx - pos_open_idx) >= min_hold_bars:
            exit_p = current_price * (1.0 + slippage) * (1.0 + fee_rate)
            pnl = (pos_entry - exit_p) * pos_qty
            pnl -= pos_funding
            cap += pos_margin + pnl
            if cap <= 0.0:
                cap = 0.0
            eq_safe = pos_eq_open if pos_eq_open > 1e-8 else 1e-8
            pnl_pct = pnl / eq_safe

            trade_pnls[n_trades] = pnl
            trade_pcts[n_trades] = pnl_pct
            trade_dirs[n_trades] = -1
            trade_p_wins[n_trades] = pos_p_win
            n_trades += 1

            equity[eq_idx] = cap
            eq_idx += 1
            pos_dir = 0
            if cap <= 0.0:
                bar_equity[bar_eq_idx] = cap
                bar_eq_idx += 1
                break

        # Per-bar mark-to-market equity
        if pos_dir != 0:
            # Funding: cobrado pro-rata por barra sobre o NOTIONAL.
            # Long paga (custo positivo), short recebe (custo negativo).
            if funding_per_bar != 0.0:
                pos_funding += funding_per_bar * pos_notional * pos_dir
            if pos_dir == 1:
                unrealized = (current_price - pos_entry) * pos_qty
            else:
                unrealized = (pos_entry - current_price) * pos_qty
            bar_equity[bar_eq_idx] = cap + pos_margin + unrealized - pos_funding
            bar_eq_idx += 1
        else:
            bar_equity[bar_eq_idx] = cap
            bar_eq_idx += 1

    # ── Close remaining position (com fee de saída) ──
    if pos_dir != 0:
        last_p = prices[end_idx - 1] if end_idx - 1 < len(prices) else prices[-1]
        if pos_dir == 1:
            exit_p = last_p * (1.0 - fee_rate)
            pnl = (exit_p - pos_entry) * pos_qty
        else:
            exit_p = last_p * (1.0 + fee_rate)
            pnl = (pos_entry - exit_p) * pos_qty
        pnl -= pos_funding
        cap += pos_margin + pnl
        if cap <= 0.0:
            cap = 0.0
        eq_safe = pos_eq_open if pos_eq_open > 1e-8 else 1e-8
        pnl_pct = pnl / eq_safe

        trade_pnls[n_trades] = pnl
        trade_pcts[n_trades] = pnl_pct
        trade_dirs[n_trades] = pos_dir
        trade_p_wins[n_trades] = pos_p_win
        n_trades += 1

        equity[eq_idx] = cap
        eq_idx += 1
        bar_equity[bar_eq_idx] = cap
        bar_eq_idx += 1

    return (
        trade_pnls[:n_trades],
        trade_pcts[:n_trades],
        trade_dirs[:n_trades],
        trade_p_wins[:n_trades],
        n_trades, n_longs, n_shorts,
        equity[:eq_idx], eq_idx, cap,
        bar_equity[:bar_eq_idx], bar_eq_idx,
    )


def _evaluate_single_window(
    genome: StrategyGenome,
    df,
    start_idx: int,
    end_idx: int,
    capital: float = 1000.0,
    position_size: float = 100.0,
    periods_per_year: int = 252,
    macro_df: Optional[pd.DataFrame] = None,
    bubble_context: Optional[dict] = None,
    oi_aligned: Optional[np.ndarray] = None,
    fee_rate: Optional[float] = None,
    global_physics_cache: Optional[dict] = None,
    wf_window_mode: bool = False,
    return_equity: bool = False,
    n_trials_explicit: Optional[int] = None,
    timeframe: str = "15m",
    dfs_by_tf: Optional[dict] = None,
    native_tf: str = "15",
) -> FitnessResult:
    """
    Avalia um genoma em uma janela específica do DataFrame.

    Args:
        genome: Genoma a avaliar
        df: DataFrame COMPLETO com OHLCV
        start_idx: Índice inicial da janela OOS (inclusive)
        end_idx: Índice final da janela OOS (exclusive)
        capital: Capital inicial
        position_size: Tamanho de posição em USDT
        periods_per_year: Para Sharpe anualizado
    """
    _fee = fee_rate if fee_rate is not None else _DEFAULT_FEE_RATE
    # Fase 0: o sizing passa a usar genome.position_size_pct (% do capital),
    # como o PaperExecutor sempre fez. Antes o backtest usava o argumento
    # `position_size` como valor FIXO em USDT (100 num capital de 1000) e
    # IGNORAVA o gene — outra fonte de divergencia backtest<->paper.
    _pos_pct_of_capital = float(getattr(genome, 'position_size_pct', 10.0))
    # TF-aware (2026-05-15): genome's timeframe_idx selects which df.
    # If different from native, swap df and rescale WF indices proportionally.
    # When TF differs from native, global cache is disabled (was pre-computed
    # for native TF only) — slower per-genome, correct semantics.
    try:
        genome_tf = genome.get_timeframe_minutes()  # "5", "15", "60", "240"
    except Exception:
        genome_tf = native_tf
    if dfs_by_tf is not None and genome_tf != native_tf and genome_tf in dfs_by_tf:
        # Rescale start_idx, end_idx from native-TF space to genome-TF space.
        # bars in genome-TF = bars in native-TF × (minutes_native / minutes_genome)
        try:
            ratio = float(native_tf) / float(genome_tf)
        except Exception:
            ratio = 1.0
        start_idx = max(0, int(start_idx * ratio))
        end_idx = max(start_idx + 1, int(end_idx * ratio))
        df = dfs_by_tf[genome_tf]
        timeframe = f"{genome_tf}m"
        # Per-TF cache fallback: separate scope to avoid mixing with native cache.
        global_physics_cache = None
    try:
        strategy_params = genome.get_strategy_params()
        strategy = get_strategy("combined", strategy_params)

        scorer = TradeScorer(ScorerWeights(
            w_hurst=genome.w_hurst,
            w_entropy=genome.w_entropy,
            w_kalman=genome.w_kalman,
            w_dfa=genome.w_dfa,
            w_vol=genome.w_vol,
            w_stability=genome.w_stability,
            w_tsallis=genome.w_tsallis,
            w_lyapunov=genome.w_lyapunov,
            w_psd=genome.w_psd,
            w_autocorr=genome.w_autocorr,
            w_ising_chi=genome.w_ising_chi,
            w_obi=genome.w_obi,
            w_tfi=genome.w_tfi,
            w_vpin=genome.w_vpin,
            w_oi=genome.w_oi,
        ))

        n = len(df)
        warmup = max(strategy.params.get("warmup", 50) + 10, int(genome.hurst_window) + 10)

        actual_start = max(warmup, start_idx)
        if actual_start >= end_idx or (end_idx - actual_start) < 20:
            return FitnessResult(
                genome_id=genome.genome_id, fitness=-10.0, sharpe=0.0,
                brier_score=0.25, max_drawdown=100.0, n_trades=0,
                profit_factor=0.0, win_rate=0.0, total_return_pct=0.0,
                error="Janela OOS insuficiente",
            )

        prices = df["close"].values
        highs = df["high"].values
        lows = df["low"].values
        opens = df["open"].values
        volumes = df["volume"].values if "volume" in df.columns else None
        timestamps = df.index.values # DatetimeIndex como numpy array

        # Sincronização Macro (Pré-calculada)
        macro_prices = None
        macro_indices = None
        if macro_df is not None:
            macro_prices = macro_df["close"].values
            macro_ts = macro_df.index.values
            # Para cada ponto em df, encontra o último índice disponível em macro_df
            macro_indices = np.searchsorted(macro_ts, timestamps, side='right') - 1
            macro_indices = np.clip(macro_indices, -1, len(macro_df) - 1)

        # ── Pré-computação ──────────────────────────────────────────────────
        returns_full = np.diff(np.log(prices + 1e-10))

        # Kalman filter full-pass para pre-computar precos justos
        kalman_xs_full, _ = BaseStrategy.kalman_filter(prices, genome.kalman_q, genome.kalman_r)

        # Lookback para slicing de sub-dataframes
        lookback = max(500, warmup + 50)

        # Cache de features fisicas (reset por janela)
        _phys_cache = {}
        # Micro cache: usa o global_physics_cache compartilhado entre genomas
        # quando disponível (chaves prefixadas "mc"), senão fica local-por-genoma.
        # Genome-independent — sempre cacheavel.
        _micro_cache = global_physics_cache if global_physics_cache is not None else {}

        # Estado do backtest
        cap = capital
        position = None
        trades = []
        equity = [cap]
        trade_returns = []
        n_longs = 0
        n_shorts = 0
        p_win_predictions = []
        outcomes = []
        bar_equity = [cap]

        for i in range(actual_start, min(end_idx, n)):
            # ── Sinal de estratégia com fatiamento NumPy ──
            lb_start = max(0, i + 1 - lookback)
            # sub_df_lite: passamos apenas o necessário ou criamos um view NumPy
            # Para manter compatibilidade com strategy.compute(df), usamos o slice do df, 
            # mas o loop pesado de features já usa NumPy.
            sub_df = df.iloc[lb_start:i + 1]
            
            sub_macro_df = None
            if macro_df is not None and macro_indices is not None:
                mi = macro_indices[i]
                if mi >= 0:
                    sub_macro_df = macro_df.iloc[:mi + 1]
            
            signal = strategy.compute(sub_df, macro_df=sub_macro_df)

            current_price = float(prices[i])
            high_price = float(highs[i])
            low_price = float(lows[i])

            # ── Verifica stops (LONG e SHORT) ────────────────────────────────
            if position:
                if position["direction"] == "long":
                    sl_hit = position["sl"] and low_price <= position["sl"]
                    tp_hit = position["tp"] and high_price >= position["tp"]
                else:  # short
                    sl_hit = position["sl"] and high_price >= position["sl"]
                    tp_hit = position["tp"] and low_price <= position["tp"]

                if sl_hit or tp_hit:
                    exit_price = position["sl"] if sl_hit else position["tp"]
                    # Aplica fee de saída ao exit price
                    if position["direction"] == "long":
                        exit_price *= (1 - _fee)
                        pnl = (exit_price - position["entry_price"]) * position["quantity"]
                    else:  # short
                        exit_price *= (1 + _fee)
                        pnl = (position["entry_price"] - exit_price) * position["quantity"]
                    cap += position["margin"] + pnl
                    if cap <= 0:
                        cap = 0
                    pnl_pct = pnl / max(position["eq_open"], 1e-8)
                    trades.append({"pnl": pnl, "pnl_pct": pnl_pct, "dir": position["direction"]})
                    trade_returns.append(pnl_pct)
                    equity.append(cap)
                    bar_equity.append(cap)
                    if position.get("p_win") is not None:
                        p_win_predictions.append(position["p_win"])
                        outcomes.append(1 if pnl > 0 else 0)
                    position = None
                    if cap <= 0:
                        break
                    continue

            # ── Features físicas com cache ────────────────────────────────────
            block = i // _PHYSICS_INTERVAL
            if block not in _phys_cache:
                _phys_cache[block] = _compute_physics_block(
                    genome, prices, returns_full, i,
                    highs=highs, lows=lows, opens=opens, volumes=volumes,
                    global_cache=global_physics_cache,
                    timeframe=timeframe,
                )

            hurst, entropy, dfa_alpha, vol_ratio, regime_stability, levy_tail, \
                tsallis_s, lyap, psd_b, autocorr, skewness, illiquidity, ising_chi = _phys_cache[block]

            # Kalman deviation pré-computado (C1 fix: guard NaN/Inf)
            fair_price = float(kalman_xs_full[i])
            if not np.isfinite(fair_price):
                fair_price = current_price
            kalman_std = max(
                np.std(prices[max(0, i - 20):i + 1]) * genome.kalman_k, 1e-10
            )
            kalman_deviation = (current_price - fair_price) / kalman_std
            if not np.isfinite(kalman_deviation):
                kalman_deviation = 0.0

            features = {
                "hurst": hurst, "entropy": entropy, "dfa_alpha": dfa_alpha,
                "vol_ratio": vol_ratio, "regime_stability": regime_stability,
                "levy_tail": levy_tail, "kalman_deviation": kalman_deviation,
                "tsallis_entropy": tsallis_s, "lyapunov_exponent": lyap,
                "psd_beta": psd_b,
                "autocorrelation": autocorr,
                "ising_susceptibility": ising_chi,
            }

            # ── Microestrutura: OHLCV proxies + OI real ────────────────────────
            # Cached every _MICRO_INTERVAL bars. Chave prefixada ("mc", block)
            # para coexistir com base/hurst/ly/is/ms no mesmo global cache.
            micro_block = i // _MICRO_INTERVAL
            mc_key = ("mc", micro_block)
            _mc_cached = _micro_cache.get(mc_key)
            if _mc_cached is None:
                _ms = max(0, i + 1 - 100)
                _me = i + 1
                _o_sl = opens[_ms:_me]
                _h_sl = highs[_ms:_me]
                _l_sl = lows[_ms:_me]
                _c_sl = prices[_ms:_me]
                _v_sl = volumes[_ms:_me] if volumes is not None else np.ones(_me - _ms)
                _mc_cached = (
                    PhysicsFeatures.obi_proxy(_o_sl, _h_sl, _l_sl, _c_sl),
                    PhysicsFeatures.tfi_proxy(_o_sl, _h_sl, _l_sl, _c_sl, _v_sl),
                    PhysicsFeatures.vpin_proxy_ohlcv(_o_sl, _h_sl, _l_sl, _c_sl, _v_sl),
                    PhysicsFeatures.oi_change_from_series(oi_aligned, i),
                )
                _micro_cache[mc_key] = _mc_cached
            obi, tfi, vpin, oi_change = _mc_cached
            features["obi"] = obi
            features["tfi"] = tfi
            features["vpin"] = vpin
            features["oi_change"] = oi_change

            # OI-price divergence: sign(delta_OI) * sign(delta_price)
            # +1 = OI confirms price direction, -1 = divergence (exhaustion)
            if i >= 1:
                delta_price = prices[i] - prices[i - 1]
                oi_price_div = float(np.sign(oi_change) * np.sign(delta_price))
            else:
                oi_price_div = 0.0
            features["oi_price_divergence"] = oi_price_div

            p_win, _ = scorer.score(features, signal.action)

            # ── Leverage dinâmico (Fase 0: fonte unica em core/execution/sizing.py)
            effective_leverage = _sz_effective_leverage(
                p_win, genome.max_leverage, genome.leverage_confidence_floor
            )

            # ── Risk modifiers: skewness, illiquidity e VPIN ──────────────────
            risk_mult = 1.0
            # Realized skewness < -1.0 → reduz posicao em 25% (crash risk)
            if skewness < -1.0:
                risk_mult *= 0.75
            # VPIN como escala de posição: alta toxicidade → reduz 25-75%
            # vpin ∈ [0, 1]: 0.5+ = moderada, 0.8+ = alta toxicidade
            if vpin > 0.5:
                vpin_scale = 1.0 - 0.75 * min(1.0, (vpin - 0.5) / 0.5)
                risk_mult *= max(0.25, vpin_scale)
            # Amihud illiquidity > 0.7 → aplica 0.1% slippage extra por trade
            slippage_extra = 0.001 if illiquidity > 0.7 else 0.0

            # ── Executa trades: LONG e SHORT ─────────────────────────────────

            # ABRIR LONG: sinal buy, sem posição, P(win) >= threshold
            # Fee na entrada: entry price ajustado para cima
            if signal.action == "buy" and position is None and p_win >= genome.p_min_threshold:
                entry_p = current_price * (1 + _fee)
                _szd = _sz_size_position(
                    cap, _pos_pct_of_capital, effective_leverage, entry_p, risk_mult
                )
                if not _szd.rejected:
                    sl = current_price * (1 - genome.stop_loss_pct / 100)
                    tp = current_price * (1 + genome.take_profit_pct / 100)
                    eq_open = cap
                    cap -= _szd.margin
                    position = {
                        "direction": "long",
                        "entry_price": entry_p,
                        "quantity": _szd.quantity,
                        "notional": _szd.notional,
                        "margin": _szd.margin,
                        "eq_open": eq_open,
                        "sl": sl, "tp": tp,
                        "p_win": p_win,
                    }
                    n_longs += 1

            # FECHAR LONG: sinal sell com posição long aberta
            # Fee na saída + slippage
            elif signal.action == "sell" and position and position["direction"] == "long":
                exit_p = current_price * (1 - slippage_extra) * (1 - _fee)
                pnl = (exit_p - position["entry_price"]) * position["quantity"]
                cap += position["margin"] + pnl
                if cap <= 0:
                    cap = 0
                pnl_pct = pnl / max(position["eq_open"], 1e-8)
                trades.append({"pnl": pnl, "pnl_pct": pnl_pct, "dir": "long"})
                trade_returns.append(pnl_pct)
                equity.append(cap)
                if position.get("p_win") is not None:
                    p_win_predictions.append(position["p_win"])
                    outcomes.append(1 if pnl > 0 else 0)
                position = None
                if cap <= 0:
                    # MED-05 fix: Numba path appends bar_equity before break; align paths.
                    bar_equity.append(cap)
                    break

            # ABRIR SHORT: sinal sell, sem posição, P(win) >= threshold
            # Fee na entrada: entry price ajustado para baixo
            elif signal.action == "sell" and position is None and p_win >= genome.p_min_threshold:
                entry_p = current_price * (1 - _fee)
                _szd = _sz_size_position(
                    cap, _pos_pct_of_capital, effective_leverage, entry_p, risk_mult
                )
                if not _szd.rejected:
                    # SHORT: SL acima da entrada, TP abaixo
                    sl = current_price * (1 + genome.stop_loss_pct / 100)
                    tp = current_price * (1 - genome.take_profit_pct / 100)
                    eq_open = cap
                    cap -= _szd.margin
                    position = {
                        "direction": "short",
                        "entry_price": entry_p,
                        "quantity": _szd.quantity,
                        "notional": _szd.notional,
                        "margin": _szd.margin,
                        "eq_open": eq_open,
                        "sl": sl, "tp": tp,
                        "p_win": p_win,
                    }
                    n_shorts += 1

            # FECHAR SHORT: sinal buy com posição short aberta
            # Fee na saída + slippage
            elif signal.action == "buy" and position and position["direction"] == "short":
                exit_p = current_price * (1 + slippage_extra) * (1 + _fee)
                pnl = (position["entry_price"] - exit_p) * position["quantity"]
                cap += position["margin"] + pnl
                if cap <= 0:
                    cap = 0
                pnl_pct = pnl / max(position["eq_open"], 1e-8)
                trades.append({"pnl": pnl, "pnl_pct": pnl_pct, "dir": "short"})
                trade_returns.append(pnl_pct)
                equity.append(cap)
                if position.get("p_win") is not None:
                    p_win_predictions.append(position["p_win"])
                    outcomes.append(1 if pnl > 0 else 0)
                position = None
                if cap <= 0:
                    # MED-05 fix: align with Numba path bar_equity append before break
                    bar_equity.append(cap)
                    break

            # Per-bar mark-to-market equity
            if position is not None:
                if position["direction"] == "long":
                    unrealized = (current_price - position["entry_price"]) * position["quantity"]
                else:
                    unrealized = (position["entry_price"] - current_price) * position["quantity"]
                bar_equity.append(cap + position["margin"] + unrealized)
            else:
                bar_equity.append(cap)

        # Fecha posição final (com fee de saída)
        if position:
            last_price = float(prices[min(end_idx - 1, n - 1)])
            if position["direction"] == "long":
                exit_p = last_price * (1 - _fee)
                pnl = (exit_p - position["entry_price"]) * position["quantity"]
            else:
                exit_p = last_price * (1 + _fee)
                pnl = (position["entry_price"] - exit_p) * position["quantity"]
            cap += position["margin"] + pnl
            if cap <= 0:
                cap = 0
            pnl_pct = pnl / max(position["eq_open"], 1e-8)
            trades.append({"pnl": pnl, "pnl_pct": pnl_pct, "dir": position["direction"]})
            trade_returns.append(pnl_pct)
            equity.append(cap)
            # MED-05 fix: Numba path appends bar_equity on final close; keep both paths aligned.
            bar_equity.append(cap)
            if position.get("p_win") is not None:
                p_win_predictions.append(position["p_win"])
                outcomes.append(1 if pnl > 0 else 0)

        if len(trades) == 0:
            return FitnessResult(
                genome_id=genome.genome_id, fitness=-5.0, sharpe=0.0,
                brier_score=0.25, max_drawdown=0.0, n_trades=0,
                profit_factor=0.0, win_rate=0.0, total_return_pct=0.0,
            )

        # ── Métricas ────────────────────────────────────────────────────────
        # Fase 0: anualização pela taxa REAL de trades, não sqrt(252).
        _bar_min = float(genome_tf) if str(genome_tf).isdigit() else 15.0
        _tpy = trades_per_year(len(trades), max(1, end_idx - start_idx), _bar_min)
        sharpe = _compute_sharpe(trade_returns, _tpy)
        sortino = _compute_sortino(trade_returns, _tpy)
        max_dd = _compute_max_drawdown(bar_equity if bar_equity is not None else equity)
        pf = _profit_factor(trades)
        win_rate = len([t for t in trades if t["pnl"] > 0]) / len(trades)
        total_ret = (cap - capital) / capital * 100
        bs = brier_score(p_win_predictions, outcomes) if p_win_predictions else 0.25

        # Deflated Sharpe Ratio — corrige por multiple testing.
        # Fase 0: usa Sharpe POR OBSERVAÇÃO. Antes passava o Sharpe anualizado
        # contra um E[max SR] por-observação (escalas diferentes por ~16x), o que
        # saturava o DSR em 1,000 para qualquer Sharpe positivo — 8 dos 15
        # genomas v2 passaram o gate "DSR>=0,95" com DSR=1,0 tendo Sortino
        # walk-forward negativo. Recalculado consistente, os 15 dão 0,0000.
        r_arr = np.array(trade_returns, dtype=float)
        n_trials = _resolve_n_trials(n_trials_explicit)
        skew_r = float(np.mean(((r_arr - r_arr.mean()) / max(r_arr.std(), 1e-10))**3)) if len(r_arr) > 2 else 0.0
        kurt_r = float(np.mean(((r_arr - r_arr.mean()) / max(r_arr.std(), 1e-10))**4) - 3.0) if len(r_arr) > 3 else 0.0
        dsr = _compute_deflated_sharpe(
            _sharpe_per_observation(trade_returns), len(r_arr), skew_r, kurt_r, max(n_trials, 1)
        )

        # ── Fitness composto ─────────────────────────────────────────────────
        # Usa Sortino para fitness (melhor para crypto — só penaliza downside)
        # Sharpe mantido para reporting/display
        sharpe_norm = max(min(sortino / 6.0, 1.0), -1.0)
        pf_norm = max(min((pf - 1.0) / 2.0, 1.0), -1.0)
        dd_penalty = max_dd / 100.0
        calibration_bonus = max(0.0, (1.0 - bs) - 0.60)

        # MED-06 fix: Usa TAXA de trades (trades/bar), não contagem absoluta.
        # O piso antigo obrigava short datasets a atingir contagem absoluta alta
        # mesmo com rate correta; rate-based é dataset-invariante.
        n_oos_bars = max(1, end_idx - start_idx)
        target_rate = 1.0 / 200.0  # 1 trade a cada 200 barras
        actual_rate = len(trades) / n_oos_bars
        trade_penalty = max(0.0, 1.0 - actual_rate / target_rate) ** 2

        # Semana 1 2026-09-29: pisos PROPORCIONAIS a janela (ver trade_floors()).
        n_trades_here = len(trades)
        hard_reject, soft_floor = trade_floors(
            n_bars_window=max(1, end_idx - start_idx),
            bar_minutes=_bar_min,
            n_params=_dof_param_count(),
            wf_window_mode=wf_window_mode,
        )

        # Sprint A: Penalidade progressiva para trades < soft_floor
        if n_trades_here < soft_floor:
            progressive_trade_penalty = 0.30 * (1.0 - n_trades_here / soft_floor)
        else:
            progressive_trade_penalty = 0.0

        # Sprint A: Bônus logarítmico para trade frequency (incentiva diversificação temporal)
        import math
        trade_bonus = min(0.05, 0.05 * math.log1p(n_trades_here) / math.log1p(100))

        # P2: Penalidade de complexidade L1/sparsity (Ernie Chan: parcimónia)
        # Reforçada: 0.03→0.08 (era trivial, agora ~16% do range de fitness)
        n_active_features = sum(1 for f in [
            genome.use_dfa, genome.multi_scale, genome.use_lyapunov,
            genome.use_psd, genome.use_hull, genome.use_mtf, genome.use_ising,
        ] if f >= 0.5)
        complexity_penalty = 0.08 * (n_active_features / 7.0)

        # P4: Penalidade de skewness negativa (Ernie Chan: assimetria fat tails)
        skewness_penalty = max(0.0, -skew_r) * 0.05

        # P5: Degrees-of-freedom penalty — n_trades deve ser >> n_params efetivos
        # Sem isto, 41 params + 17 trades = overfitting garantido
        n_effective_params = _dof_param_count() + n_active_features
        min_trades_dof = _DOF_TRADES_PER_PARAM * n_effective_params
        if n_trades_here < min_trades_dof:
            dof_penalty = _DOF_PENALTY_MAX * (1.0 - n_trades_here / max(1, min_trades_dof)) ** 2
        else:
            dof_penalty = 0.0

        # P6 (v2 2026-05-25): Turnover penalty — limite ~target_trades_per_year (default 360).
        # Penaliza excesso quadraticamente (overtrading consome fee/spread).
        # Premissa: bars_per_year ≈ 2190 (TF=4h default v2). Para TFs distintos a escala
        # deveria adaptar, mas mantemos constante para simplicidade.
        from backend.config.settings import settings as _stngs
        _BARS_YEAR_TF4H = 2190.0
        _period_frac = max(0.01, n_oos_bars / _BARS_YEAR_TF4H)
        _target_for_period = _stngs.target_trades_per_year * _period_frac
        _excess = max(0.0, n_trades_here - _target_for_period)
        turnover_penalty = _stngs.turnover_penalty_alpha * (_excess ** 2) / max(1.0, float(n_trades_here))

        fitness = (
            W_SHARPE * sharpe_norm
            + W_CALIBRATION * calibration_bonus
            + W_PROFIT_FACTOR * pf_norm
            - W_DRAWDOWN * dd_penalty
            - W_TRADE_COUNT * trade_penalty
            - progressive_trade_penalty
            + trade_bonus
            - complexity_penalty
            - skewness_penalty
            - dof_penalty
            - turnover_penalty
        )

        # Hard rejection: trades < hard_reject (poucos trades demais para dizer algo)
        if n_trades_here < hard_reject:
            fitness = -1.0
        # Fase 0 2026-09-29: o CAP em -1.0 para hard_reject <= n < soft_floor foi
        # REMOVIDO. Ele anulava por completo a `progressive_trade_penalty`
        # calculada logo acima (0.30 * (1 - n/soft_floor)): todo genoma com 10 a
        # 29 trades recebia exatamente -1.0, independente da qualidade. Como a
        # estrategia v2/v3 faz 11-48 trades em 770 dias, ~2/3 do espaco alcancavel
        # era um plateau plano e a DE otimizava uma CONSTANTE — foi o que produziu
        # os genomas degenerados dos runs 1, 2 e 3 (fitness -1.0000 em todos).
        # A penalidade progressiva ja expressa a mesma preferencia, com gradiente.

        # ── LPPLS Bubble Filter: ajusta fitness em regime de bolha ──────────
        if bubble_context and bubble_context.get("active"):
            bubble_conf = bubble_context.get("confidence", 0.0)
            bubble_dd_penalty = dd_penalty * 0.15 * bubble_conf
            fitness -= bubble_dd_penalty
            if genome.stop_loss_pct < 2.0:
                fitness += 0.03 * bubble_conf

        return FitnessResult(
            genome_id=genome.genome_id,
            fitness=round(float(fitness), 4),
            sharpe=round(float(sharpe), 4),
            brier_score=round(float(bs), 4),
            max_drawdown=round(float(max_dd), 4),
            n_trades=len(trades),
            profit_factor=round(float(pf), 4),
            win_rate=round(float(win_rate), 4),
            total_return_pct=round(float(total_ret), 4),
            n_longs=n_longs,
            n_shorts=n_shorts,
            sortino=round(float(sortino), 4),
            dsr=round(float(dsr), 4),
            skewness=round(float(skew_r), 4),
            equity_curve=bar_equity if return_equity else None,
            equity_fingerprint=_compute_equity_fingerprint(bar_equity),
        )

    except Exception as e:
        logger.error(f"Erro ao avaliar genoma {genome.genome_id}: {e}", exc_info=True)
        return FitnessResult(
            genome_id=genome.genome_id, fitness=-10.0, sharpe=0.0,
            brier_score=0.25, max_drawdown=100.0, n_trades=0,
            profit_factor=0.0, win_rate=0.0, total_return_pct=0.0,
            error=str(e),
        )


def _evaluate_single_window_fast(
    genome: StrategyGenome,
    df,
    start_idx: int,
    end_idx: int,
    capital: float = 1000.0,
    position_size: float = 100.0,
    periods_per_year: int = 252,
    macro_df: Optional[pd.DataFrame] = None,
    bubble_context: Optional[dict] = None,
    oi_aligned: Optional[np.ndarray] = None,
    fee_rate: Optional[float] = None,
    global_physics_cache: Optional[dict] = None,
    wf_window_mode: bool = False,
    return_equity: bool = False,
    n_trials_explicit: Optional[int] = None,
    timeframe: str = "15m",
    dfs_by_tf: Optional[dict] = None,
    native_tf: str = "15",
) -> FitnessResult:
    """
    Avaliação FAST via Numba: pré-computa features em Python, executa trades em JIT.
    ~50-100x mais rápido que _evaluate_single_window para a parte de trade execution.

    TF-aware (2026-05-15): if genome's timeframe_idx selects a TF != native,
    swap to the resampled df and rescale WF indices proportionally. Global
    physics cache (pre-computed for native TF) is disabled in that branch.
    """
    # TF-aware swap (must happen before n=len(df) and pre-computation).
    try:
        _genome_tf = genome.get_timeframe_minutes()
    except Exception:
        _genome_tf = native_tf
    if dfs_by_tf is not None and _genome_tf != native_tf and _genome_tf in dfs_by_tf:
        try:
            ratio = float(native_tf) / float(_genome_tf)
        except Exception:
            ratio = 1.0
        start_idx = max(0, int(start_idx * ratio))
        end_idx = max(start_idx + 1, int(end_idx * ratio))
        df = dfs_by_tf[_genome_tf]
        timeframe = f"{_genome_tf}m"
        # Cache pre-computed para native_tf não é válido para outros TFs.
        global_physics_cache = None
    try:
        strategy_params = genome.get_strategy_params()
        strategy = get_strategy("combined", strategy_params)

        scorer = TradeScorer(ScorerWeights(
            w_hurst=genome.w_hurst, w_entropy=genome.w_entropy,
            w_kalman=genome.w_kalman, w_dfa=genome.w_dfa,
            w_vol=genome.w_vol, w_stability=genome.w_stability,
            w_tsallis=genome.w_tsallis, w_lyapunov=genome.w_lyapunov,
            w_psd=genome.w_psd, w_autocorr=genome.w_autocorr,
            w_ising_chi=genome.w_ising_chi,
            w_obi=genome.w_obi, w_tfi=genome.w_tfi,
            w_vpin=genome.w_vpin, w_oi=genome.w_oi,
        ))

        n = len(df)
        warmup = max(strategy.params.get("warmup", 50) + 10, int(genome.hurst_window) + 10)
        actual_start = max(warmup, start_idx)
        if actual_start >= end_idx or (end_idx - actual_start) < 20:
            return FitnessResult(
                genome_id=genome.genome_id, fitness=-10.0, sharpe=0.0,
                brier_score=0.25, max_drawdown=100.0, n_trades=0,
                profit_factor=0.0, win_rate=0.0, total_return_pct=0.0,
                error="Janela OOS insuficiente",
            )

        prices = df["close"].values.astype(np.float64)
        highs_arr = df["high"].values.astype(np.float64)
        lows_arr = df["low"].values.astype(np.float64)
        opens = df["open"].values.astype(np.float64)
        volumes = df["volume"].values.astype(np.float64) if "volume" in df.columns else np.ones(n, dtype=np.float64)
        timestamps = df.index.values

        # Macro synchronization
        macro_prices = None
        macro_indices = None
        if macro_df is not None:
            macro_prices = macro_df["close"].values
            macro_ts = macro_df.index.values
            macro_indices = np.clip(
                np.searchsorted(macro_ts, timestamps, side='right') - 1,
                -1, len(macro_df) - 1
            )

        # ── Pre-computation ──
        returns_full = np.diff(np.log(prices + 1e-10))
        kalman_xs_full, _ = BaseStrategy.kalman_filter(prices, genome.kalman_q, genome.kalman_r)
        lookback = max(500, warmup + 50)

        # Physics and micro caches
        _phys_cache = {}
        gcache = global_physics_cache  # Task-isolated; passed by caller
        # Share micro cache across genomes via the global cache (prefixed keys).
        _micro_cache = gcache if gcache is not None else {}

        # ── Phase 1: Pre-compute signals, features, P(win) for ALL bars ──
        loop_end = min(end_idx, n)
        total_bars = loop_end - actual_start

        signals_arr = np.zeros(n, dtype=np.int64)
        p_wins_arr = np.full(n, 0.5, dtype=np.float64)
        vpin_full = np.zeros(n, dtype=np.float64)
        skewness_full = np.zeros(n, dtype=np.float64)
        illiq_full = np.zeros(n, dtype=np.float64)

        for i in range(actual_start, loop_end):
            # Strategy signal
            lb_start = max(0, i + 1 - lookback)
            sub_df = df.iloc[lb_start:i + 1]

            sub_macro_df = None
            if macro_df is not None and macro_indices is not None:
                mi = macro_indices[i]
                if mi >= 0:
                    sub_macro_df = macro_df.iloc[:mi + 1]

            signal = strategy.compute(sub_df, macro_df=sub_macro_df)

            if signal.action == "buy":
                signals_arr[i] = 1
            elif signal.action == "sell":
                signals_arr[i] = -1
            # else: 0 (hold)

            # Physics features (cached every _PHYSICS_INTERVAL bars)
            block = i // _PHYSICS_INTERVAL
            if block not in _phys_cache:
                _phys_cache[block] = _compute_physics_block(
                    genome, prices, returns_full, i,
                    highs=highs_arr, lows=lows_arr, opens=opens, volumes=volumes,
                    global_cache=gcache,
                    timeframe=timeframe,
                )

            hurst, entropy, dfa_alpha, vol_ratio, regime_stability, levy_tail, \
                tsallis_s, lyap, psd_b, autocorr, skewness, illiquidity, ising_chi = _phys_cache[block]

            skewness_full[i] = skewness
            illiq_full[i] = illiquidity

            # Kalman deviation
            fair_price = float(kalman_xs_full[i])
            if not np.isfinite(fair_price):
                fair_price = float(prices[i])
            kalman_std = max(
                np.std(prices[max(0, i - 20):i + 1]) * genome.kalman_k, 1e-10
            )
            kalman_deviation = (float(prices[i]) - fair_price) / kalman_std
            if not np.isfinite(kalman_deviation):
                kalman_deviation = 0.0

            features = {
                "hurst": hurst, "entropy": entropy, "dfa_alpha": dfa_alpha,
                "vol_ratio": vol_ratio, "regime_stability": regime_stability,
                "levy_tail": levy_tail, "kalman_deviation": kalman_deviation,
                "tsallis_entropy": tsallis_s, "lyapunov_exponent": lyap,
                "psd_beta": psd_b, "autocorrelation": autocorr,
                "ising_susceptibility": ising_chi,
            }

            # Micro features — chave prefixada ("mc", block) para coexistir no
            # global cache compartilhado entre genomas.
            micro_block = i // _MICRO_INTERVAL
            mc_key = ("mc", micro_block)
            _mc_cached = _micro_cache.get(mc_key)
            if _mc_cached is None:
                _ms = max(0, i + 1 - 100)
                _me = i + 1
                _o_sl = opens[_ms:_me]
                _h_sl = highs_arr[_ms:_me]
                _l_sl = lows_arr[_ms:_me]
                _c_sl = prices[_ms:_me]
                _v_sl = volumes[_ms:_me]
                _mc_cached = (
                    PhysicsFeatures.obi_proxy(_o_sl, _h_sl, _l_sl, _c_sl),
                    PhysicsFeatures.tfi_proxy(_o_sl, _h_sl, _l_sl, _c_sl, _v_sl),
                    PhysicsFeatures.vpin_proxy_ohlcv(_o_sl, _h_sl, _l_sl, _c_sl, _v_sl),
                    PhysicsFeatures.oi_change_from_series(oi_aligned, i),
                )
                _micro_cache[mc_key] = _mc_cached
            obi, tfi, vpin, oi_change = _mc_cached
            features["obi"] = obi
            features["tfi"] = tfi
            features["vpin"] = vpin
            features["oi_change"] = oi_change
            vpin_full[i] = vpin

            # OI-price divergence
            if i >= 1:
                delta_price = prices[i] - prices[i - 1]
                features["oi_price_divergence"] = float(np.sign(oi_change) * np.sign(delta_price))
            else:
                features["oi_price_divergence"] = 0.0

            p_win, _ = scorer.score(features, signal.action)
            p_wins_arr[i] = p_win

        # ── Phase 2: Numba trade execution ──
        _fee = fee_rate if fee_rate is not None else _DEFAULT_FEE_RATE
        # Fase 0: o kernel recebe a MARGEM base (= capital * pos_pct/100) e
        # aplica notional = margem * eff_lev. Antes recebia um valor FIXO em
        # USDT e ignorava genome.position_size_pct.
        _pos_pct_frac = float(getattr(genome, 'position_size_pct', 10.0)) / 100.0
        # Fase 0: min_hold_bars NUNCA era passado — o kernel usava o default 0,
        # entao o gate de min_hold da v2 existia apenas no PaperExecutor. O paper
        # v2 (secao 10.2) afirma que ele era aplicado "no Numba kernel do
        # backtest via parametro min_hold_bars"; nao era.
        _bar_min_k = float(_genome_tf) if str(_genome_tf).isdigit() else 15.0
        try:
            from backend.config.settings import settings as _mh_stngs
            _min_hold_bars = int(max(0, round(float(_mh_stngs.min_hold_hours) * 60.0 / _bar_min_k)))
        except Exception:
            _min_hold_bars = 0
        _funding_per_bar = funding_per_bar(_bar_min_k)
        result_tuple = _numba_trade_loop(
            signals_arr, p_wins_arr, prices, highs_arr, lows_arr,
            vpin_full, skewness_full, illiq_full,
            genome.p_min_threshold,
            genome.stop_loss_pct,
            genome.take_profit_pct,
            genome.max_leverage,
            genome.leverage_confidence_floor,
            _fee,
            _pos_pct_frac,
            capital,
            actual_start,
            loop_end,
            _min_hold_bars,
            _funding_per_bar,
        )

        trade_pnls, trade_pcts, trade_dirs, trade_p_wins_out, \
            n_trades, n_longs, n_shorts, equity_arr, eq_len, final_cap, \
            bar_equity_arr, bar_eq_len = result_tuple

        if n_trades == 0:
            return FitnessResult(
                genome_id=genome.genome_id, fitness=-5.0, sharpe=0.0,
                brier_score=0.25, max_drawdown=0.0, n_trades=0,
                profit_factor=0.0, win_rate=0.0, total_return_pct=0.0,
            )

        # ── Phase 3: Metrics ──
        trade_returns = trade_pcts.tolist()
        # Fase 0: anualização pela taxa REAL de trades, não sqrt(252).
        _bar_min = float(_genome_tf) if str(_genome_tf).isdigit() else 15.0
        _tpy = trades_per_year(int(n_trades), max(1, end_idx - start_idx), _bar_min)
        sharpe = _compute_sharpe(trade_returns, _tpy)
        sortino = _compute_sortino(trade_returns, _tpy)
        max_dd = _compute_max_drawdown(bar_equity_arr[:bar_eq_len].tolist())

        gains = float(np.sum(trade_pnls[trade_pnls > 0]))
        losses = float(np.sum(np.abs(trade_pnls[trade_pnls < 0])))
        pf = gains / losses if losses > 1e-10 else (gains if gains > 0 else 1.0)

        win_rate = float(np.sum(trade_pnls > 0)) / n_trades
        total_ret = (final_cap - capital) / capital * 100

        # Brier score
        p_preds = trade_p_wins_out.tolist()
        outcomes = [1 if p > 0 else 0 for p in trade_pnls.tolist()]
        bs = brier_score(p_preds, outcomes) if p_preds else 0.25

        # DSR
        r_arr = np.array(trade_returns, dtype=float)
        n_trials = _resolve_n_trials(n_trials_explicit)
        skew_r = float(np.mean(((r_arr - r_arr.mean()) / max(r_arr.std(), 1e-10))**3)) if len(r_arr) > 2 else 0.0
        kurt_r = float(np.mean(((r_arr - r_arr.mean()) / max(r_arr.std(), 1e-10))**4) - 3.0) if len(r_arr) > 3 else 0.0
        # Fase 0: Sharpe POR OBSERVAÇÃO (mesma escala do E[max SR]).
        dsr = _compute_deflated_sharpe(
            _sharpe_per_observation(trade_returns), len(r_arr), skew_r, kurt_r, max(n_trials, 1)
        )

        # Fitness composto (Sortino-based)
        sharpe_norm = max(min(sortino / 6.0, 1.0), -1.0)
        pf_norm = max(min((pf - 1.0) / 2.0, 1.0), -1.0)
        dd_penalty = max_dd / 100.0
        calibration_bonus = max(0.0, (1.0 - bs) - 0.60)
        # MED-06 fix: TAXA de trades (trades/bar), dataset-invariante
        # (mesma lógica do path Python em _evaluate_single_window)
        n_oos_bars = max(1, end_idx - start_idx)
        target_rate = 1.0 / 200.0
        actual_rate = n_trades / n_oos_bars
        trade_penalty = max(0.0, 1.0 - actual_rate / target_rate) ** 2

        # Semana 1 2026-09-29: pisos PROPORCIONAIS a janela (ver trade_floors()).
        hard_reject, soft_floor = trade_floors(
            n_bars_window=max(1, end_idx - start_idx),
            bar_minutes=_bar_min,
            n_params=_dof_param_count(),
            wf_window_mode=wf_window_mode,
        )

        # Sprint A: Penalidade progressiva para trades < soft_floor
        if n_trades < soft_floor:
            progressive_trade_penalty = 0.30 * (1.0 - n_trades / soft_floor)
        else:
            progressive_trade_penalty = 0.0

        # Sprint A: Bônus logarítmico para trade frequency
        import math
        trade_bonus = min(0.05, 0.05 * math.log1p(n_trades) / math.log1p(100))

        # P2: Penalidade de complexidade L1/sparsity (Ernie Chan: parcimónia)
        # Reforçada: 0.03→0.08 (era trivial, agora ~16% do range de fitness)
        n_active_features = sum(1 for f in [
            genome.use_dfa, genome.multi_scale, genome.use_lyapunov,
            genome.use_psd, genome.use_hull, genome.use_mtf, genome.use_ising,
        ] if f >= 0.5)
        complexity_penalty = 0.08 * (n_active_features / 7.0)

        # P4: Penalidade de skewness negativa (Ernie Chan: assimetria fat tails)
        skewness_penalty = max(0.0, -skew_r) * 0.05

        # P5: Degrees-of-freedom penalty — n_trades deve ser >> n_params efetivos
        n_effective_params = _dof_param_count() + n_active_features
        min_trades_dof = _DOF_TRADES_PER_PARAM * n_effective_params
        if n_trades < min_trades_dof:
            dof_penalty = _DOF_PENALTY_MAX * (1.0 - n_trades / max(1, min_trades_dof)) ** 2
        else:
            dof_penalty = 0.0

        # P6 (v2 2026-05-25): turnover penalty (idem ramo wf_window_mode acima).
        from backend.config.settings import settings as _stngs
        _BARS_YEAR_TF4H = 2190.0
        _period_frac = max(0.01, n_oos_bars / _BARS_YEAR_TF4H)
        _target_for_period = _stngs.target_trades_per_year * _period_frac
        _excess = max(0.0, n_trades - _target_for_period)
        turnover_penalty = _stngs.turnover_penalty_alpha * (_excess ** 2) / max(1.0, float(n_trades))

        fitness = (
            W_SHARPE * sharpe_norm
            + W_CALIBRATION * calibration_bonus
            + W_PROFIT_FACTOR * pf_norm
            - W_DRAWDOWN * dd_penalty
            - W_TRADE_COUNT * trade_penalty
            - progressive_trade_penalty
            + trade_bonus
            - complexity_penalty
            - skewness_penalty
            - dof_penalty
            - turnover_penalty
        )

        # Hard rejection: trades < hard_reject
        if n_trades < hard_reject:
            fitness = -1.0
        # Fase 0 2026-09-29: cap em -1.0 removido (ver nota no caminho Python:
        # anulava a progressive_trade_penalty e criava um plateau que consumia
        # ~2/3 do espaco alcancavel, deixando a DE sem gradiente).

        if bubble_context and bubble_context.get("active"):
            bubble_conf = bubble_context.get("confidence", 0.0)
            bubble_dd_penalty = dd_penalty * 0.15 * bubble_conf
            fitness -= bubble_dd_penalty
            if genome.stop_loss_pct < 2.0:
                fitness += 0.03 * bubble_conf

        return FitnessResult(
            genome_id=genome.genome_id,
            fitness=round(float(fitness), 4),
            sharpe=round(float(sharpe), 4),
            brier_score=round(float(bs), 4),
            max_drawdown=round(float(max_dd), 4),
            n_trades=n_trades,
            profit_factor=round(float(pf), 4),
            win_rate=round(float(win_rate), 4),
            total_return_pct=round(float(total_ret), 4),
            n_longs=n_longs,
            n_shorts=n_shorts,
            sortino=round(float(sortino), 4),
            dsr=round(float(dsr), 4),
            skewness=round(float(skew_r), 4),
            equity_curve=bar_equity_arr[:bar_eq_len].tolist() if return_equity else None,
            equity_fingerprint=_compute_equity_fingerprint(bar_equity_arr[:bar_eq_len]),
        )

    except Exception as e:
        logger.error(f"Erro ao avaliar genoma FAST {genome.genome_id}: {e}", exc_info=True)
        # Fallback para versão Python pura
        return _evaluate_single_window(
            genome, df, start_idx, end_idx, capital, position_size,
            periods_per_year, macro_df, bubble_context, oi_aligned,
            return_equity=return_equity,
        )


def evaluate_genome(
    genome: StrategyGenome,
    df,
    capital: float = 1000.0,
    position_size: float = 100.0,
    train_split: float = 0.70,
    periods_per_year: int = 252,
    macro_df: Optional[pd.DataFrame] = None,
    bubble_context: Optional[dict] = None,
    oi_aligned: Optional[np.ndarray] = None,
    global_physics_cache: Optional[dict] = None,
    timeframe: str = "15m",
    dfs_by_tf: Optional[dict] = None,
    native_tf: str = "15",
    n_trials_explicit: Optional[int] = None,
) -> FitnessResult:
    """
    Avalia um genoma com split único (backward compatible).

    train_split=0.70 -> avalia os ultimos 30%. train_split=0.0 -> janela inteira.
    """
    n = len(df)
    split_idx = int(n * train_split)
    return _evaluate_single_window_fast(
        genome, df,
        start_idx=split_idx,
        end_idx=n,
        capital=capital,
        position_size=position_size,
        periods_per_year=periods_per_year,
        macro_df=macro_df,
        bubble_context=bubble_context,
        oi_aligned=oi_aligned,
        global_physics_cache=global_physics_cache,
        timeframe=timeframe,
        dfs_by_tf=dfs_by_tf,
        native_tf=native_tf,
        n_trials_explicit=n_trials_explicit,
    )


def evaluate_genome_walk_forward(
    genome: StrategyGenome,
    df,
    windows: List[tuple],
    capital: float = 1000.0,
    position_size: float = 100.0,
    periods_per_year: int = 252,
    aggregation: str = "mean",
    macro_df: Optional[pd.DataFrame] = None,
    bubble_context: Optional[dict] = None,
    oi_aligned: Optional[np.ndarray] = None,
    fee_rate: Optional[float] = None,
    global_physics_cache: Optional[dict] = None,
    timeframe: str = "15m",
    dfs_by_tf: Optional[dict] = None,
    native_tf: str = "15",
) -> FitnessResult:
    """
    Avalia um genoma em múltiplas janelas de walk-forward.
    """
    if not windows:
        return evaluate_genome(genome, df, capital, position_size, macro_df=macro_df, bubble_context=bubble_context, oi_aligned=oi_aligned, global_physics_cache=global_physics_cache, timeframe=timeframe, dfs_by_tf=dfs_by_tf, native_tf=native_tf)

    results = []
    for _, _, test_start, test_end in windows:
        result = _evaluate_single_window_fast(
            genome, df,
            start_idx=test_start,
            end_idx=test_end,
            capital=capital,
            position_size=position_size,
            periods_per_year=periods_per_year,
            macro_df=macro_df,
            bubble_context=bubble_context,
            oi_aligned=oi_aligned,
            fee_rate=fee_rate,
            global_physics_cache=global_physics_cache,
            wf_window_mode=True,  # Sprint D: thresholds proporcionais por janela
            timeframe=timeframe,
            dfs_by_tf=dfs_by_tf,
            native_tf=native_tf,
        )
        results.append(result)

    # Filtra resultados com erro
    valid = [r for r in results if r.error is None]
    if not valid:
        return results[0] if results else FitnessResult(
            genome_id=genome.genome_id, fitness=-10.0, sharpe=0.0,
            brier_score=0.25, max_drawdown=100.0, n_trades=0,
            profit_factor=0.0, win_rate=0.0, total_return_pct=0.0,
            error="Todas as janelas falharam",
        )

    fitnesses = [r.fitness for r in valid]

    if aggregation == "min":
        agg_fitness = min(fitnesses)
    elif aggregation == "median":
        agg_fitness = float(np.median(fitnesses))
    else:  # mean
        agg_fitness = float(np.mean(fitnesses))

    # WF Consistency penalty: penaliza alta variância entre janelas
    # Estratégia que funciona em 1 janela mas falha nas outras = regime-dependent = overfit
    if len(fitnesses) >= 3:
        fitness_std = float(np.std(fitnesses))
        consistency_penalty = min(0.10, fitness_std * 0.5)
        agg_fitness -= consistency_penalty

    # Métricas agregadas
    total_trades = sum(r.n_trades for r in valid)
    avg_sharpe = float(np.mean([r.sharpe for r in valid]))
    avg_sortino = float(np.mean([r.sortino for r in valid]))
    avg_dsr = float(np.mean([r.dsr for r in valid]))
    worst_dd = max(r.max_drawdown for r in valid)
    avg_pf = float(np.mean([r.profit_factor for r in valid]))
    avg_wr = float(np.mean([r.win_rate for r in valid]))
    avg_ret = float(np.mean([r.total_return_pct for r in valid]))
    avg_bs = float(np.mean([r.brier_score for r in valid]))
    avg_skew = float(np.mean([r.skewness for r in valid]))
    total_longs = sum(r.n_longs for r in valid)
    total_shorts = sum(r.n_shorts for r in valid)

    # Sprint A: Hard rejection + hard floor (walk-forward aggregated)
    if total_trades < _MIN_TRADES_HARD_REJECT:
        agg_fitness = -1.0
    elif total_trades < _MIN_TRADES_FLOOR:
        agg_fitness = min(agg_fitness, -1.0)

    return FitnessResult(
        genome_id=genome.genome_id,
        fitness=round(float(agg_fitness), 4),
        sharpe=round(avg_sharpe, 4),
        sortino=round(avg_sortino, 4),
        dsr=round(avg_dsr, 4),
        brier_score=round(avg_bs, 4),
        max_drawdown=round(worst_dd, 4),
        n_trades=total_trades,
        profit_factor=round(avg_pf, 4),
        win_rate=round(avg_wr, 4),
        total_return_pct=round(avg_ret, 4),
        skewness=round(avg_skew, 4),
        n_longs=total_longs,
        n_shorts=total_shorts,
    )


def evaluate_genome_cpcv(
    genome: StrategyGenome,
    df,
    cpcv_paths: List[list],
    capital: float = 1000.0,
    position_size: float = 100.0,
    periods_per_year: int = 252,
    macro_df: Optional[pd.DataFrame] = None,
    bubble_context: Optional[dict] = None,
    oi_aligned: Optional[np.ndarray] = None,
    global_physics_cache: Optional[dict] = None,
    timeframe: str = "15m",
) -> FitnessResult:
    """
    Avalia um genoma usando CPCV (Combinatorial Purged Cross-Validation).

    Para cada path CPCV, avalia todas as windows e agrega Sortino.
    Fitness final = percentil 10 do Sortino across all paths.
    Isto penaliza estratégias que só funcionam em regimes específicos.

    Args:
        cpcv_paths: Lista de paths. Cada path é lista de
                    (train_start, train_end, test_start, test_end).
    """
    if not cpcv_paths:
        return evaluate_genome(
            genome, df, capital, position_size,
            macro_df=macro_df, bubble_context=bubble_context, oi_aligned=oi_aligned,
            global_physics_cache=global_physics_cache, timeframe=timeframe,
        )

    path_sortinos = []
    path_fitnesses = []
    all_results = []

    for path_windows in cpcv_paths:
        # Avalia genome em todas as windows deste path
        path_results = []
        for _, _, test_start, test_end in path_windows:
            result = _evaluate_single_window_fast(
                genome, df,
                start_idx=test_start, end_idx=test_end,
                capital=capital, position_size=position_size,
                periods_per_year=periods_per_year,
                macro_df=macro_df,
                bubble_context=bubble_context,
                oi_aligned=oi_aligned,
                global_physics_cache=global_physics_cache,
                wf_window_mode=True,  # Sprint D: thresholds proporcionais por janela
                timeframe=timeframe,
            )
            path_results.append(result)

        valid = [r for r in path_results if r.error is None and r.n_trades > 0]
        if valid:
            path_sortino = float(np.mean([r.sortino for r in valid]))
            path_fitness = float(np.mean([r.fitness for r in valid]))
            path_sortinos.append(path_sortino)
            path_fitnesses.append(path_fitness)
            all_results.extend(valid)

    if not path_sortinos:
        return FitnessResult(
            genome_id=genome.genome_id, fitness=-10.0, sharpe=0.0,
            brier_score=0.25, max_drawdown=100.0, n_trades=0,
            profit_factor=0.0, win_rate=0.0, total_return_pct=0.0,
            error="CPCV: nenhum path produziu resultados válidos",
        )

    # Fitness = percentil 10 (conservador: penaliza regime-dependency)
    p10_fitness = float(np.percentile(path_fitnesses, 10))
    p10_sortino = float(np.percentile(path_sortinos, 10))

    # Métricas agregadas de todos os resultados
    total_trades = sum(r.n_trades for r in all_results)
    avg_sharpe = float(np.mean([r.sharpe for r in all_results]))
    worst_dd = max(r.max_drawdown for r in all_results)
    avg_pf = float(np.mean([r.profit_factor for r in all_results]))
    avg_wr = float(np.mean([r.win_rate for r in all_results]))
    avg_ret = float(np.mean([r.total_return_pct for r in all_results]))
    avg_bs = float(np.mean([r.brier_score for r in all_results]))
    total_longs = sum(r.n_longs for r in all_results)
    total_shorts = sum(r.n_shorts for r in all_results)

    if total_trades < _MIN_TRADES_FLOOR:
        p10_fitness = min(p10_fitness, -1.0)

    logger.debug(
        f"[CPCV] {len(path_sortinos)} paths válidos, "
        f"Sortino p10={p10_sortino:.3f}, fitness p10={p10_fitness:.4f}"
    )

    avg_dsr = float(np.mean([r.dsr for r in all_results]))

    return FitnessResult(
        genome_id=genome.genome_id,
        fitness=round(p10_fitness, 4),
        sharpe=round(avg_sharpe, 4),
        sortino=round(p10_sortino, 4),
        dsr=round(avg_dsr, 4),
        brier_score=round(avg_bs, 4),
        max_drawdown=round(worst_dd, 4),
        n_trades=total_trades,
        profit_factor=round(avg_pf, 4),
        win_rate=round(avg_wr, 4),
        total_return_pct=round(avg_ret, 4),
        n_longs=total_longs,
        n_shorts=total_shorts,
    )
