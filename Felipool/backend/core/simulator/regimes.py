"""Classificação de regime das janelas — bull / bear / range.

O corte NÃO é um % arbitrário: é a razão entre DRIFT e DIFUSÃO.
Para um segmento de n dias, sob passeio aleatório sem drift o retorno log
acumulado tem desvio σ_diário·√n. Então

    t = retorno_log_total / (σ_diário · √n)

é quantos desvios-padrão de "movimento esperado por acaso" o segmento
andou. |t| >= 1 → tendência (bull/bear pelo sinal); |t| < 1 → lateral.

Isso importa para LP+hedge porque as duas pernas reagem a coisas
diferentes: a LP sofre com variância realizada (difusão) e o hedge só paga
quando existe drift. Um regime lateral com vol alta é o melhor caso do
short-vol; um bull com vol baixa é o pior caso do hedge.
"""
from __future__ import annotations

import math
from typing import Optional

import numpy as np

DEFAULT_SEGMENT_DAYS = 90
TREND_T_THRESHOLD = 1.0
MIN_SEGMENT_DAYS = 45

LABELS = {"bull": "Alta", "bear": "Baixa", "range": "Lateral"}


def _segment_stats(rows: list[dict]) -> Optional[dict]:
    closes = np.asarray([r["close"] for r in rows], dtype=float)
    if closes.size < 10 or np.any(closes <= 0):
        return None
    logret = np.diff(np.log(closes))
    sd = float(np.std(logret, ddof=1))
    n = logret.size
    total_log = float(np.log(closes[-1] / closes[0]))
    if sd > 1e-12:
        t_stat = total_log / (sd * math.sqrt(n))
    else:
        # difusão nula: a tendência é pura drift (limite t → ±∞). Sem este
        # caso, uma rampa perfeitamente lisa cairia em "lateral".
        # (clampado em ±99 para continuar serializável em JSON)
        t_stat = math.copysign(99.0, total_log) if abs(total_log) > 1e-12 else 0.0

    if t_stat >= TREND_T_THRESHOLD:
        regime = "bull"
    elif t_stat <= -TREND_T_THRESHOLD:
        regime = "bear"
    else:
        regime = "range"

    return {
        "regime": regime,
        "regime_label": LABELS[regime],
        "start": rows[0]["date"],
        "end": rows[-1]["date"],
        "days": len(rows),
        "move_pct": round((closes[-1] / closes[0] - 1) * 100, 1),
        "vol_ann_pct": round(sd * math.sqrt(365) * 100, 1),
        "drift_t_stat": round(t_stat, 2),
        "fee_apr_mean_pct": round(float(np.mean([r["fee_apr"] for r in rows])), 1),
        "funding_ann_pct": round(float(np.mean([r["funding"] for r in rows])) * 365 * 100, 2),
    }


def segment_series(series: list[dict],
                   segment_days: int = DEFAULT_SEGMENT_DAYS) -> list[dict]:
    """Corta a série em segmentos contíguos e classifica cada um.

    Segmentos não se sobrepõem: cada um é uma amostra independente do
    comportamento da estratégia naquele regime. A sobra final entra no
    último segmento se for curta demais para ficar sozinha.
    """
    out: list[dict] = []
    n = len(series)
    if n < MIN_SEGMENT_DAYS:
        return out
    n_segs = max(1, n // segment_days)
    edges = np.linspace(0, n, n_segs + 1).astype(int)
    for i in range(n_segs):
        rows = series[edges[i]:edges[i + 1]]
        if len(rows) < MIN_SEGMENT_DAYS:
            continue
        st = _segment_stats(rows)
        if st:
            st["rows"] = rows
            st["key"] = f"seg{i + 1}"
            out.append(st)
    return out


def regime_groups(segments: list[dict]) -> dict[str, list[dict]]:
    """Agrupa segmentos por regime (sem concatenar preço — cada segmento
    é rodado separadamente e só as MÉTRICAS são agregadas)."""
    groups: dict[str, list[dict]] = {"bull": [], "bear": [], "range": []}
    for s in segments:
        groups[s["regime"]].append(s)
    return groups
