"""Hedge dinâmico condicionado a regime — porte do hedge_monitor.py da v2.

O original (branch feat/felipool-v2-2026-05-25, órfão) roda como scheduler
ao vivo: a cada 4h reavalia 6 sinais de mercado, agrega num score em
[-1,+1], mapeia para 5 estados e só troca de estado se passar por
cooldown + confidence threshold. Aqui ele vira uma função PURA do histórico
— `build_hedge_schedule` devolve a fração de hedge dia a dia — para poder
ser backtestada pela mesma régua dos hedges estáticos.

ESTADOS (idênticos ao original)
    FULL_SHORT  delta −1.0  → hedge_ratio +1.0 (delta-neutro)
    HALF_SHORT  delta −0.5  → hedge_ratio +0.5
    NO_HEDGE    delta  0.0  → hedge_ratio  0.0 (LP nua)
    HALF_LONG   delta +0.5  → hedge_ratio −0.5 (long perp: dobra a direção)
    FULL_LONG   delta +1.0  → hedge_ratio −1.0

(O sinal inverte porque no motor deste branch hedge_ratio positivo = SHORT.)

ADAPTAÇÕES — declaradas, não escondidas:

1. **Sem volume e sem open interest.** O original usa 6 sinais; dois deles
   (volume, OI) precisam de dados que esta branch não guarda. O sinal de OI
   já tinha fallback nativo para momentum de preço — usamos esse fallback.
   O de volume foi REMOVIDO e os pesos renormalizados sobre os 4 restantes
   (ema 0.35, funding 0.20, momentum 0.20, hurst 0.15 → /0.90). Inventar um
   sinal substituto seria escolher um resultado.

2. **4h → diário.** O original roda em candles de 4h. Aqui só há close
   diário, então as janelas foram convertidas preservando o HORIZONTE em
   tempo de relógio, não a contagem de barras: 6 barras de 4h = 1 dia, logo
   EMA 20/50/200 (de 4h) ≈ EMA 3/8/33 (diária); cooldown de 12h = 3 ciclos
   de avaliação → 3 ciclos diários. É uma conversão mecânica, sem ajuste
   fino. A variante "mesma contagem de barras" (EMA 20/50/200 diários) está
   disponível em `PARAM_VARIANTS` e é testada via PBO — não escolhida a dedo.

3. **Sem stop-loss, volatility watchdog e circuit breaker.** São camadas
   operacionais de execução ao vivo (dependem de preço intradiário e de
   estado de conta), não da tese de regime. Ficam de fora do backtest;
   incluí-las sem os dados intradiários daria uma falsa sensação de proteção.

NADA aqui foi calibrado para maximizar retorno no histórico: os thresholds
(0.5/0.2 de score, 0.70 de confiança, cooldown de 3 ciclos) são os valores
que já estavam no arquivo original.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Optional

import numpy as np

from core.simulator.hurst import calculate_hurst


class HedgeState(str, Enum):
    FULL_SHORT = "FULL_SHORT"
    HALF_SHORT = "HALF_SHORT"
    NO_HEDGE = "NO_HEDGE"
    HALF_LONG = "HALF_LONG"
    FULL_LONG = "FULL_LONG"


# delta do original: −1 = short cheio. hedge_ratio do motor = −delta.
STATE_DELTA: dict[HedgeState, float] = {
    HedgeState.FULL_SHORT: -1.0,
    HedgeState.HALF_SHORT: -0.5,
    HedgeState.NO_HEDGE: 0.0,
    HedgeState.HALF_LONG: 0.5,
    HedgeState.FULL_LONG: 1.0,
}


def state_to_hedge_ratio(state: HedgeState) -> float:
    """hedge_ratio do motor (+1 = short cheio / delta-neutro)."""
    return -STATE_DELTA[state]


@dataclass
class DynamicHedgeConfig:
    """Parâmetros do original, convertidos 4h→diário. Não tunados."""
    ema_fast: int = 3          # EMA 20 de 4h ≈ 3.3 dias
    ema_mid: int = 8           # EMA 50 de 4h ≈ 8.3 dias
    ema_slow: int = 33         # EMA 200 de 4h ≈ 33.3 dias
    momentum_days: tuple = (1, 2, 4)   # roc 24h/48h/4d do original
    hurst_lookback: int = 90           # o original lê 90d de candles
    check_interval_days: int = 1       # original: 4h (menor grão disponível)
    cooldown_cycles: int = 3           # original: 12h = 3 ciclos de 4h
    confidence_threshold: float = 0.70
    score_full: float = 0.5            # |score| > 0.5 → estado cheio
    score_half: float = 0.2            # |score| > 0.2 → estado meio
    w_ema: float = 0.35
    w_funding: float = 0.20
    w_momentum: float = 0.20
    w_hurst: float = 0.15
    initial_state: HedgeState = HedgeState.FULL_SHORT  # default do original

    def to_dict(self) -> dict:
        d = asdict(self)
        d["initial_state"] = self.initial_state.value
        d["momentum_days"] = list(self.momentum_days)
        return d


# Variantes testadas via PBO — a primeira é o default (porte mecânico).
# Existem para MEDIR se o resultado depende de tuning, não para escolher o melhor.
PARAM_VARIANTS: dict[str, dict] = {
    "porte_4h_para_diario": {},
    "mesma_contagem_de_barras": {"ema_fast": 20, "ema_mid": 50, "ema_slow": 200},
    "sem_cooldown": {"cooldown_cycles": 0},
    "confianca_baixa": {"confidence_threshold": 0.40},
    "confianca_alta": {"confidence_threshold": 0.85},
    "reavalia_semanal": {"check_interval_days": 7},
}


@dataclass
class RegimeReading:
    index: int
    date: str
    score: float
    confidence: float
    recommended: HedgeState
    state: HedgeState
    hedge_ratio: float
    changed: bool
    reason: str
    signals: dict = field(default_factory=dict)


def _ema(values: np.ndarray, period: int) -> Optional[float]:
    """EMA do original: warmup de 3×period, semente no primeiro ponto."""
    if values.size < period:
        return None
    arr = values[-period * 3:]
    mult = 2.0 / (period + 1)
    ema = float(arr[0])
    for v in arr[1:]:
        ema = (v - ema) * mult + ema
    return ema


def signal_ema_cross(closes: np.ndarray, cfg: DynamicHedgeConfig) -> float:
    """Sinal 1 — estrutura de EMAs (mesma pontuação do original)."""
    f = _ema(closes, cfg.ema_fast)
    m = _ema(closes, cfg.ema_mid)
    s = _ema(closes, cfg.ema_slow)
    if f is None or m is None or s is None:
        return 0.0
    score = 0.4 if f > m else -0.4
    score += 0.4 if m > s else -0.4
    price = float(closes[-1])
    spread = (f - s) / price if price > 0 else 0.0
    score += float(np.clip(spread / 0.05, -0.2, 0.2))
    return float(np.clip(score, -1.0, 1.0))


def signal_funding_trend(fundings: np.ndarray) -> float:
    """Sinal 2 — nível e tendência do funding.

    Os cortes do original são por 8h; aqui o funding é diário (soma das
    horas), então os limiares são multiplicados por 3.
    """
    if fundings.size == 0:
        return 0.0
    current = float(fundings[-1])
    if fundings.size >= 12:
        trend = float(np.mean(fundings[-6:]) - np.mean(fundings[-12:-6]))
    else:
        trend = 0.0

    if current > 0.0009:        # 0.03%/8h × 3
        score = -0.3            # contrarian: superaquecido
    elif current > 0.0003:
        score = 0.3
    elif current > 0:
        score = 0.1
    elif current > -0.0003:
        score = -0.1
    else:
        score = -0.4

    if trend > 0.0003:
        score += 0.2
    elif trend < -0.0003:
        score -= 0.2
    return float(np.clip(score, -1.0, 1.0))


def signal_momentum(closes: np.ndarray, cfg: DynamicHedgeConfig) -> float:
    """Sinal 3 — momentum multi-horizonte (o fallback nativo do sinal de OI)."""
    d1, d2, d3 = cfg.momentum_days
    if closes.size < d3 + 1:
        return 0.0

    def roc(d: int) -> float:
        prev = float(closes[-(d + 1)])
        return (float(closes[-1]) - prev) / prev if prev > 0 else 0.0

    avg = roc(d1) * 0.5 + roc(d2) * 0.3 + roc(d3) * 0.2
    score = float(np.clip(avg / 0.10, -1.0, 1.0))
    if avg > 0.15:
        score = 0.5      # esticado demais: limita (contrarian do original)
    elif avg < -0.15:
        score = -0.5
    return score


def signal_hurst(closes: np.ndarray, cfg: DynamicHedgeConfig) -> float:
    """Sinal 4 — Hurst: tendência amplifica a direção, reversão contraria."""
    window = closes[-cfg.hurst_lookback:]
    if window.size < 30:
        return 0.0
    h = calculate_hurst(window, max_lag=min(20, window.size // 4))
    ref = window[-6] if window.size >= 6 else window[0]
    recent = (float(window[-1]) - float(ref)) / float(ref) if ref > 0 else 0.0

    if h > 0.6:
        score = (0.3 + (h - 0.6) * 2) if recent > 0 else (-0.3 - (h - 0.6) * 2)
    elif h < 0.4:
        score = -recent * 0.5
    else:
        score = recent * 0.3
    return float(np.clip(score, -1.0, 1.0))


def classify_regime(score: float, cfg: DynamicHedgeConfig) -> HedgeState:
    if score > cfg.score_full:
        return HedgeState.FULL_LONG
    if score > cfg.score_half:
        return HedgeState.HALF_LONG
    if score > -cfg.score_half:
        return HedgeState.NO_HEDGE
    if score > -cfg.score_full:
        return HedgeState.HALF_SHORT
    return HedgeState.FULL_SHORT


def detect_regime(closes: np.ndarray, fundings: np.ndarray,
                  cfg: DynamicHedgeConfig) -> tuple[HedgeState, float, float, dict]:
    """Agrega os 4 sinais → (estado, score, confiança, sinais).

    Confiança = concordância entre sinais (1 − desvio) × 0.6 + força × 0.4,
    exatamente como no original.
    """
    sigs = {
        "ema_cross": (signal_ema_cross(closes, cfg), cfg.w_ema),
        "funding_trend": (signal_funding_trend(fundings), cfg.w_funding),
        "momentum": (signal_momentum(closes, cfg), cfg.w_momentum),
        "hurst": (signal_hurst(closes, cfg), cfg.w_hurst),
    }
    total_w = sum(w for _, w in sigs.values())
    score = (sum(s * w for s, w in sigs.values()) / total_w) if total_w > 0 else 0.0

    scores = [s for s, _ in sigs.values()]
    agreement = max(0.0, 1.0 - float(np.std(scores)))
    confidence = min(1.0, agreement * 0.6 + abs(score) * 0.4)

    return (classify_regime(score, cfg), float(score), float(confidence),
            {k: round(v[0], 4) for k, v in sigs.items()})


def build_hedge_schedule(
    series: list[dict],
    cfg: Optional[DynamicHedgeConfig] = None,
    start_idx: int = 0,
) -> tuple[list[float], list[RegimeReading]]:
    """Fração de hedge dia a dia, com a máquina de estados do original.

    Cada dia t só enxerga `series[:t+1]` — sem look-ahead. `start_idx` marca
    onde o backtest começa: os dias anteriores servem de aquecimento dos
    sinais (EMA/Hurst precisam de histórico) e não entram no resultado.

    Devolve (schedule alinhado a series[start_idx:], leituras de regime).
    """
    c = cfg or DynamicHedgeConfig()
    closes_all = np.asarray([r["close"] for r in series], dtype=float)
    fund_all = np.asarray([r["funding"] for r in series], dtype=float)

    state = c.initial_state
    cycles_since_change = c.cooldown_cycles  # começa livre para trocar
    schedule: list[float] = []
    readings: list[RegimeReading] = []

    for i in range(start_idx, len(series)):
        is_check = ((i - start_idx) % max(1, c.check_interval_days)) == 0
        changed = False
        reason = "sem reavaliação neste dia"
        score = conf = 0.0
        recommended = state
        sigs: dict = {}

        if is_check:
            closes = closes_all[:i + 1]
            fundings = fund_all[:i + 1]
            recommended, score, conf, sigs = detect_regime(closes, fundings, c)

            if recommended == state:
                reason = f"mantém {state.value} (score={score:.3f})"
            elif cycles_since_change < c.cooldown_cycles:
                reason = (f"cooldown: {c.cooldown_cycles - cycles_since_change} ciclo(s) "
                          f"restante(s); recomendado {recommended.value}")
            elif conf < c.confidence_threshold:
                reason = (f"confiança baixa ({conf:.0%} < {c.confidence_threshold:.0%}); "
                          f"recomendado {recommended.value}")
            else:
                reason = f"{state.value} → {recommended.value} (score={score:.3f})"
                state = recommended
                changed = True
                cycles_since_change = 0
            if not changed:
                cycles_since_change += 1

        ratio = state_to_hedge_ratio(state)
        schedule.append(ratio)
        readings.append(RegimeReading(
            index=i, date=series[i]["date"], score=round(score, 4),
            confidence=round(conf, 4), recommended=recommended, state=state,
            hedge_ratio=ratio, changed=changed, reason=reason, signals=sigs,
        ))

    return schedule, readings


def schedule_summary(schedule: list[float], readings: list[RegimeReading]) -> dict:
    """Quanto a estratégia realmente se mexeu — e onde ficou parada."""
    if not schedule:
        return {}
    arr = np.asarray(schedule, dtype=float)
    dwell: dict[str, int] = {}
    for r in readings:
        dwell[r.state.value] = dwell.get(r.state.value, 0) + 1
    n = len(readings)
    return {
        "n_days": n,
        "n_state_changes": sum(1 for r in readings if r.changed),
        "mean_hedge_ratio": round(float(arr.mean()), 3),
        "pct_days_short": round(float((arr > 0).mean() * 100), 1),
        "pct_days_long": round(float((arr < 0).mean() * 100), 1),
        "pct_days_flat": round(float((arr == 0).mean() * 100), 1),
        "dwell_pct": {k: round(v / n * 100, 1) for k, v in sorted(dwell.items())},
        "blocked_by_cooldown": sum(1 for r in readings if "cooldown" in r.reason),
        "blocked_by_confidence": sum(1 for r in readings if "confiança" in r.reason),
    }
