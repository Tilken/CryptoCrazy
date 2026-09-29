"""
Famílias direcionais: breakout/momentum e reversão por banda.

São teses ESTRUTURALMENTE diferentes entre si e diferentes da tese do Kalman que
a leva v3 testou (e reprovou). A review de 2026-09-28 mostrou que os 15 genomas
v2 eram o MESMO robô — 6 dos 15 pesos com consenso de sinal unânime. Escalar em
largura de hipóteses significa testar lógicas que discordam, não
re-parametrizar uma.

  * breakout  : compra rompimento de canal, segue tendência (pró-momentum)
  * momentum  : compra o que subiu (time-series momentum)
  * meanrev_z : vende o que subiu demais contra a própria média (anti-momentum)
  * ma_cross  : cruzamento de médias, o baseline mais banal possível

`meanrev_z` e `breakout` tomam decisões opostas no mesmo dado — é essa
discordância que dá diversificação real, ao contrário de 15 variações da mesma
lógica.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .base import Family, _col, finalize, vol_target_scale

TARGET_ANN_VOL = 0.20  # 20% de vol anualizada como alvo de sizing


def _scale(df: pd.DataFrame, vol_w: int, bar_minutes: float) -> np.ndarray:
    return vol_target_scale(df, f"vol_{vol_w}", TARGET_ANN_VOL, bar_minutes)


# ─── breakout de canal (Donchian) ───────────────────────────────────────────
def breakout_signal(df: pd.DataFrame, p: dict) -> np.ndarray:
    n = len(df)
    w = int(p["channel"])
    close = _col(df, "close")
    hh = _col(df, f"hh_{w}")
    ll = _col(df, f"ll_{w}")
    # rompimento medido contra o canal ANTERIOR (hh/ll incluem a barra atual)
    hh_prev = np.concatenate(([np.nan], hh[:-1]))
    ll_prev = np.concatenate(([np.nan], ll[:-1]))

    raw = np.zeros(n)
    long_bo = close > hh_prev
    short_bo = close < ll_prev
    raw[long_bo] = 1.0
    if p["allow_short"]:
        raw[short_bo] = -1.0

    # mantem a posicao ate rompimento contrario (state machine vetorizada)
    state = np.zeros(n)
    cur = 0.0
    for i in range(n):
        if long_bo[i]:
            cur = 1.0
        elif short_bo[i]:
            cur = -1.0 if p["allow_short"] else 0.0
        state[i] = cur

    if p["trend_filter"]:
        sma = _col(df, f"sma_{int(p['trend_ma'])}")
        state = np.where(
            (state > 0) & (close < sma), 0.0, np.where((state < 0) & (close > sma), 0.0, state)
        )

    return finalize(state * _scale(df, int(p["vol_window"]), float(p["_bar_minutes"])), n)


BREAKOUT = Family(
    name="breakout",
    kind="directional",
    description="Rompimento de canal de Donchian, mantido ate rompimento contrario",
    param_space={
        "channel": (20, 55, 100),
        "allow_short": (True, False),
        "trend_filter": (True, False),
        "trend_ma": (100, 200),
        "vol_window": (20, 50),
    },
    signal_fn=breakout_signal,
)


# ─── momentum de série temporal ─────────────────────────────────────────────
def momentum_signal(df: pd.DataFrame, p: dict) -> np.ndarray:
    n = len(df)
    mom = _col(df, f"mom_{int(p['lookback'])}")
    thr = float(p["threshold"])
    raw = np.where(mom > thr, 1.0, np.where(mom < -thr, -1.0 if p["allow_short"] else 0.0, 0.0))
    return finalize(raw * _scale(df, int(p["vol_window"]), float(p["_bar_minutes"])), n)


MOMENTUM = Family(
    name="momentum",
    kind="directional",
    description="Time-series momentum: posicao no sinal do retorno de N barras",
    param_space={
        "lookback": (10, 20, 50, 100),
        "threshold": (0.0, 0.02, 0.05),
        "allow_short": (True, False),
        "vol_window": (20, 50),
    },
    signal_fn=momentum_signal,
)


# ─── reversão por z-score (anti-momentum) ───────────────────────────────────
def meanrev_z_signal(df: pd.DataFrame, p: dict) -> np.ndarray:
    n = len(df)
    z = _col(df, f"z_{int(p['z_window'])}")
    entry = float(p["entry_z"])
    exit_z = float(p["exit_z"])

    state = np.zeros(n)
    cur = 0.0
    for i in range(n):
        zi = z[i]
        if not np.isfinite(zi):
            state[i] = cur
            continue
        if cur == 0.0:
            if zi <= -entry:
                cur = 1.0          # barato contra a media -> compra
            elif zi >= entry and p["allow_short"]:
                cur = -1.0
        elif cur > 0.0 and zi >= -exit_z:
            cur = 0.0
        elif cur < 0.0 and zi <= exit_z:
            cur = 0.0
        state[i] = cur

    if p["regime_filter"]:
        # so opera reversao quando o preco esta PERTO da media longa (regime de
        # range); em tendencia forte reversao e o lado errado da aposta
        close = _col(df, "close")
        sma = _col(df, "sma_200")
        dev = np.abs(close / np.where(sma > 0, sma, np.nan) - 1.0)
        state = np.where(dev > float(p["regime_max_dev"]), 0.0, state)

    return finalize(state * _scale(df, int(p["vol_window"]), float(p["_bar_minutes"])), n)


MEANREV_Z = Family(
    name="meanrev_z",
    kind="directional",
    description="Reversao por z-score do preco contra a propria media (anti-momentum)",
    param_space={
        "z_window": (20, 50, 100),
        "entry_z": (1.5, 2.0, 2.5),
        "exit_z": (0.0, 0.5),
        "allow_short": (True, False),
        "regime_filter": (True, False),
        "regime_max_dev": (0.10, 0.25),
        "vol_window": (20, 50),
    },
    signal_fn=meanrev_z_signal,
)


# ─── cruzamento de médias (baseline banal, de propósito) ────────────────────
def ma_cross_signal(df: pd.DataFrame, p: dict) -> np.ndarray:
    n = len(df)
    fast = _col(df, f"ema_{int(p['fast'])}")
    slow = _col(df, f"ema_{int(p['slow'])}")
    raw = np.where(fast > slow, 1.0, -1.0 if p["allow_short"] else 0.0)
    raw = np.where(np.isfinite(fast) & np.isfinite(slow), raw, 0.0)
    return finalize(raw * _scale(df, int(p["vol_window"]), float(p["_bar_minutes"])), n)


MA_CROSS = Family(
    name="ma_cross",
    kind="directional",
    description="Cruzamento de EMAs — baseline deliberadamente banal, serve de controle",
    param_space={
        "fast": (10, 20, 50),
        "slow": (50, 100, 200),
        "allow_short": (True, False),
        "vol_window": (20, 50),
    },
    signal_fn=ma_cross_signal,
)


DIRECTIONAL_FAMILIES = [BREAKOUT, MOMENTUM, MEANREV_Z, MA_CROSS]
