"""Range assimétrico por estrutura de preço — porte do otimizador da v2.

O otimizador original (`asymmetric_range_optimizer.py`, branch felipool-v2)
usava Volume Profile + S/R + funding bias sobre candles OHLCV. A série desta
branch guarda só o CLOSE diário, então as duas primeiras pernas foram
adaptadas — e a adaptação está declarada na saída (`method`), não escondida:

1. **Value area por TEMPO no preço** (não por volume): histograma dos closes
   da janela; POC = bin mais visitado; expande dos dois lados até cobrir
   `value_area_pct` dos dias → VAL/VAH. É o mesmo conceito (onde o preço
   aceitou negociar), com tempo no lugar de volume.
2. **S/R por pivôs fractais** nos closes (máx/mín local numa janela ±k),
   com clustering de níveis próximos.
3. **Funding bias** igual ao original: funding muito positivo (longs pagando)
   encolhe o lado de cima; muito negativo expande o lado de baixo.

O resultado é UM candidato. O lab também roda uma GRADE independente de
bounds — se a assimetria só aparecer no heurístico e não na grade, é sinal
de que ela veio da heurística, não dos dados.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from typing import Optional

import numpy as np

MIN_SIDE = 0.02           # nenhum lado abaixo de 2%
MAX_SIDE = 0.60           # nenhum lado acima de 60%
PIVOT_K = 5               # janela do pivô fractal (dias de cada lado)
VALUE_AREA_PCT = 0.70
FUNDING_LONG_DAILY = 0.0015    # ≈ 0.05%/8h — longs pagando forte
FUNDING_SHORT_DAILY = -0.0009  # ≈ -0.03%/8h — shorts pagando
FUNDING_BIAS_FRACTION = 0.20


@dataclass
class AsymRange:
    down: float           # fração abaixo do preço atual
    up: float             # fração acima
    down_source: str
    up_source: str
    width_pct: float      # (up + down) × 100
    skew: float           # up/down — 1.0 = simétrico
    method: str

    def to_dict(self) -> dict:
        d = asdict(self)
        return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in d.items()}


def time_value_area(closes: np.ndarray, n_bins: int = 40,
                    value_area_pct: float = VALUE_AREA_PCT) -> Optional[tuple[float, float, float]]:
    """(VAL, POC, VAH) por tempo-no-preço. None se a amostra for degenerada."""
    if closes.size < 30 or float(np.min(closes)) <= 0:
        return None
    lo, hi = float(np.min(closes)), float(np.max(closes))
    if hi <= lo * 1.0001:
        return None
    counts, edges = np.histogram(closes, bins=n_bins, range=(lo, hi))
    centers = (edges[:-1] + edges[1:]) / 2.0
    poc_i = int(np.argmax(counts))
    total = counts.sum()
    target = total * value_area_pct
    lo_i = hi_i = poc_i
    acc = counts[poc_i]
    while acc < target and (lo_i > 0 or hi_i < n_bins - 1):
        below = counts[lo_i - 1] if lo_i > 0 else -1
        above = counts[hi_i + 1] if hi_i < n_bins - 1 else -1
        if above >= below:
            hi_i += 1
            acc += counts[hi_i]
        else:
            lo_i -= 1
            acc += counts[lo_i]
    return float(centers[lo_i]), float(centers[poc_i]), float(centers[hi_i])


def fractal_pivots(closes: np.ndarray, k: int = PIVOT_K) -> tuple[list[float], list[float]]:
    """(suportes, resistências) = mínimos/máximos locais numa janela ±k."""
    sup, res = [], []
    n = closes.size
    for i in range(k, n - k):
        window = closes[i - k:i + k + 1]
        if closes[i] == window.min():
            sup.append(float(closes[i]))
        elif closes[i] == window.max():
            res.append(float(closes[i]))
    return sup, res


def _cluster(levels: list[float], tol: float = 0.015) -> list[float]:
    """Funde níveis a menos de `tol` (relativo) um do outro."""
    if not levels:
        return []
    levels = sorted(levels)
    out, group = [], [levels[0]]
    for lv in levels[1:]:
        if abs(lv - group[-1]) / max(group[-1], 1e-9) <= tol:
            group.append(lv)
        else:
            out.append(sum(group) / len(group))
            group = [lv]
    out.append(sum(group) / len(group))
    return out


def compute_asym_range(
    series: list[dict],
    fallback_half_width: float = 0.10,
    use_value_area: bool = True,
    use_sr: bool = True,
    use_funding_bias: bool = True,
) -> AsymRange:
    """Bounds assimétricos a partir da estrutura da janela (preço atual = último close)."""
    closes = np.asarray([r["close"] for r in series], dtype=float)
    price = float(closes[-1])
    if price <= 0 or closes.size < 30:
        return AsymRange(fallback_half_width, fallback_half_width, "fallback",
                         "fallback", fallback_half_width * 200, 1.0,
                         "amostra insuficiente — simétrico")

    down = up = fallback_half_width
    down_src = up_src = "fallback_pct"

    if use_value_area:
        va = time_value_area(closes)
        if va:
            val, _poc, vah = va
            if val < price:
                down, down_src = (price - val) / price, "value_area_low"
            if vah > price:
                up, up_src = (vah - price) / price, "value_area_high"

    if use_sr:
        sup, res = fractal_pivots(closes)
        sup_below = [s for s in _cluster(sup) if s < price]
        res_above = [r for r in _cluster(res) if r > price]
        # o nível relevante é o MAIS PRÓXIMO do preço em cada lado
        if sup_below:
            cand = (price - max(sup_below)) / price
            if cand >= MIN_SIDE:
                down, down_src = cand, "support"
        if res_above:
            cand = (min(res_above) - price) / price
            if cand >= MIN_SIDE:
                up, up_src = cand, "resistance"

    if use_funding_bias and series:
        recent = series[-30:] if len(series) >= 30 else series
        f = float(np.mean([r["funding"] for r in recent]))
        if f > FUNDING_LONG_DAILY:
            up *= (1.0 - FUNDING_BIAS_FRACTION)
            up_src += "+funding_bias"
        elif f < FUNDING_SHORT_DAILY:
            down *= (1.0 + FUNDING_BIAS_FRACTION)
            down_src += "+funding_bias"

    down = float(min(max(down, MIN_SIDE), MAX_SIDE))
    up = float(min(max(up, MIN_SIDE), MAX_SIDE))
    return AsymRange(
        down=down, up=up, down_source=down_src, up_source=up_src,
        width_pct=(down + up) * 100, skew=up / down if down > 0 else 1.0,
        method=("value area por tempo-no-preço + pivôs fractais (closes diários) "
                "+ funding bias — porte do otimizador da v2 sem dados de volume"),
    )


def asym_grid(sides: tuple[float, ...] = (0.05, 0.10, 0.20, 0.35)) -> list[tuple[float, float]]:
    """Grade independente de bounds (down, up) — inclui os simétricos.

    Serve de controle para o heurístico: se a assimetria só ganhar no
    heurístico e não aparecer na grade, ela veio da heurística.
    """
    return [(d, u) for d in sides for u in sides]
