"""Métricas de risco e testes anti-overfitting.

Sharpe/Sortino/drawdown saem da curva de equity da própria engine (mesmos
custos, mesma granularidade diária).

Os dois testes de honestidade estatística:

- **DSR** (Deflated Sharpe Ratio, Bailey & López de Prado 2014): corrige o
  Sharpe observado pelo número de configs testadas, pela DISPERSÃO dos
  Sharpes entre elas e pelos momentos 3/4 dos retornos. Responde: "esse
  Sharpe sobreviveria se eu não tivesse escolhido o melhor de N?".
  DSR é probabilidade — > 0.95 é o corte usual.

- **PBO** (Probability of Backtest Overfitting, Bailey et al. 2016) via
  CSCV: parte a série em S blocos, testa todas as combinações de S/2
  blocos como in-sample, escolhe o melhor config IS e vê em que percentil
  ele cai out-of-sample. PBO = fração das combinações em que o "melhor"
  IS ficou ABAIXO da mediana OOS. PBO > 0.5 = a seleção não tem
  informação (o vencedor IS é aleatório fora da amostra).

Ambos operam sobre a matriz de configs do lab — sem eles, "o melhor range
com o melhor hedge ratio" é só o vencedor de um sorteio.
"""
from __future__ import annotations

import math
from itertools import combinations
from typing import Optional, Sequence

import numpy as np
from scipy.stats import norm

DAYS_PER_YEAR = 365.0
EULER_MASCHERONI = 0.5772156649015329


def curve_returns(curve: Sequence[dict]) -> np.ndarray:
    """Retornos simples diários da curva de equity (descarta pontos <= 0)."""
    eq = np.asarray([p["equity"] for p in curve], dtype=float)
    if eq.size < 3:
        return np.zeros(0)
    prev, cur = eq[:-1], eq[1:]
    ok = prev > 0
    return (cur[ok] - prev[ok]) / prev[ok]


def sharpe(returns: np.ndarray, annualize: bool = True) -> float:
    """Sharpe sem taxa livre de risco (o benchmark relevante aqui é carry)."""
    if returns.size < 2:
        return 0.0
    sd = float(np.std(returns, ddof=1))
    if sd < 1e-12:
        return 0.0
    sr = float(np.mean(returns)) / sd
    return sr * math.sqrt(DAYS_PER_YEAR) if annualize else sr


def sortino(returns: np.ndarray) -> float:
    if returns.size < 2:
        return 0.0
    downside = returns[returns < 0]
    if downside.size < 2:
        return 0.0
    dd = float(np.std(downside, ddof=1))
    if dd < 1e-12:
        return 0.0
    return float(np.mean(returns)) / dd * math.sqrt(DAYS_PER_YEAR)


def max_drawdown_pct(curve: Sequence[dict]) -> float:
    """Maior queda pico-a-vale da equity, em % (positivo = perda)."""
    eq = [p["equity"] for p in curve]
    if not eq:
        return 0.0
    peak = eq[0]
    worst = 0.0
    for v in eq:
        peak = max(peak, v)
        if peak > 0:
            worst = max(worst, (peak - v) / peak * 100.0)
    return worst


def deflated_sharpe(
    sr_daily: float,
    n_obs: int,
    skew: float,
    kurtosis_excess: float,
    n_trials: int,
    sr_std_across_trials: float,
) -> dict:
    """DSR de Bailey & López de Prado (2014).

    `sr_daily` e `sr_std_across_trials` precisam estar na MESMA frequência
    de `n_obs` (diária) — anualizar aqui inflaria o z artificialmente.
    """
    if n_obs < 8 or n_trials < 1:
        return {"dsr": None, "expected_max_sharpe_daily": None,
                "note": "amostra/trials insuficientes para DSR"}

    if n_trials < 2 or sr_std_across_trials <= 1e-12:
        e_max = 0.0
    else:
        k = float(n_trials)
        z1 = norm.ppf(1.0 - 1.0 / k)
        z2 = norm.ppf(1.0 - 1.0 / (k * math.e))
        e_max = sr_std_across_trials * (
            (1.0 - EULER_MASCHERONI) * z1 + EULER_MASCHERONI * z2
        )

    var_term = 1.0 - skew * sr_daily + ((kurtosis_excess + 2.0) / 4.0) * sr_daily ** 2
    if var_term <= 0:
        return {"dsr": None, "expected_max_sharpe_daily": round(e_max, 5),
                "note": "variância do estimador não positiva (momentos extremos)"}
    se = math.sqrt(var_term / (n_obs - 1))
    if se < 1e-12:
        return {"dsr": 1.0 if sr_daily > e_max else 0.0,
                "expected_max_sharpe_daily": round(e_max, 5), "note": ""}

    z = (sr_daily - e_max) / se
    return {
        "dsr": float(np.clip(norm.cdf(z), 0.0, 1.0)),
        "expected_max_sharpe_daily": round(e_max, 5),
        "expected_max_sharpe_ann": round(e_max * math.sqrt(DAYS_PER_YEAR), 3),
        "n_trials": n_trials,
        "note": "",
    }


def pbo_cscv(returns_matrix: np.ndarray, n_blocks: int = 8) -> dict:
    """Probability of Backtest Overfitting via CSCV (Bailey et al. 2016).

    `returns_matrix`: (T dias × N configs), todos sobre as MESMAS datas.
    Retorna PBO, a distribuição dos ranks OOS e o degradation IS→OOS.
    """
    R = np.asarray(returns_matrix, dtype=float)
    if R.ndim != 2 or R.shape[1] < 4 or R.shape[0] < n_blocks * 4:
        return {"pbo": None, "n_combinations": 0,
                "note": "amostra/configs insuficientes para CSCV"}
    if n_blocks % 2 != 0:
        n_blocks -= 1

    T, N = R.shape
    edges = np.linspace(0, T, n_blocks + 1).astype(int)
    blocks = [np.arange(edges[i], edges[i + 1]) for i in range(n_blocks)]

    def _sr(sub: np.ndarray) -> np.ndarray:
        sd = np.std(sub, axis=0, ddof=1)
        sd = np.where(sd < 1e-12, np.nan, sd)
        return np.mean(sub, axis=0) / sd

    logits, oos_ranks, is_sr_best, oos_sr_best = [], [], [], []
    half = n_blocks // 2
    for combo in combinations(range(n_blocks), half):
        is_idx = np.concatenate([blocks[i] for i in combo])
        oos_idx = np.concatenate([blocks[i] for i in range(n_blocks) if i not in combo])
        sr_is, sr_oos = _sr(R[is_idx]), _sr(R[oos_idx])
        if np.all(np.isnan(sr_is)) or np.all(np.isnan(sr_oos)):
            continue
        best = int(np.nanargmax(sr_is))
        valid = ~np.isnan(sr_oos)
        if valid.sum() < 2 or np.isnan(sr_oos[best]):
            continue
        # rank relativo do melhor-IS dentro da distribuição OOS
        rank = float((sr_oos[valid] < sr_oos[best]).sum()) / (valid.sum() - 1)
        omega = min(max(rank, 1e-6), 1 - 1e-6)
        logits.append(math.log(omega / (1 - omega)))
        oos_ranks.append(rank)
        is_sr_best.append(float(sr_is[best]))
        oos_sr_best.append(float(sr_oos[best]))

    if not logits:
        return {"pbo": None, "n_combinations": 0,
                "note": "nenhuma combinação CSCV válida (variância nula)"}

    lg = np.asarray(logits)
    return {
        "pbo": round(float((lg <= 0).mean()), 4),
        "n_combinations": len(logits),
        "n_blocks": n_blocks,
        "median_oos_rank": round(float(np.median(oos_ranks)), 4),
        "is_sharpe_mean_daily": round(float(np.mean(is_sr_best)), 5),
        "oos_sharpe_mean_daily": round(float(np.mean(oos_sr_best)), 5),
        "degradation_ann": round(
            float(np.mean(oos_sr_best) - np.mean(is_sr_best)) * math.sqrt(DAYS_PER_YEAR), 3),
        "note": "",
    }


def summarize_curve(curve: Sequence[dict]) -> dict:
    """Sharpe/Sortino/DD/vol de uma curva de equity."""
    r = curve_returns(curve)
    if r.size < 2:
        return {"sharpe": 0.0, "sortino": 0.0, "max_dd_pct": 0.0,
                "vol_ann_pct": 0.0, "n_obs": int(r.size)}
    return {
        "sharpe": round(sharpe(r), 3),
        "sortino": round(sortino(r), 3),
        "max_dd_pct": round(max_drawdown_pct(curve), 2),
        "vol_ann_pct": round(float(np.std(r, ddof=1)) * math.sqrt(DAYS_PER_YEAR) * 100, 2),
        "n_obs": int(r.size),
    }


def moments(returns: np.ndarray) -> tuple[float, float]:
    """(skew, excess kurtosis) amostrais — entradas do DSR."""
    if returns.size < 4:
        return 0.0, 0.0
    sd = float(np.std(returns))
    if sd < 1e-12:
        return 0.0, 0.0
    z = (returns - float(np.mean(returns))) / sd
    return float(np.mean(z ** 3)), float(np.mean(z ** 4) - 3.0)
