"""
Família cross-sectional: long os k mais fortes / short os k mais fracos.

É market-neutral por construção, e é a única das famílias direcionais cuja
fonte de retorno não é "prever se o mercado sobe". Isso importa para a tese do
portfólio: a review de 2026-09-28 mostrou que empilhar variações da mesma lógica
não diversifica nada. Cross-sectional discorda estruturalmente das outras — pode
ganhar num mercado lateral onde todas as direcionais perdem.

Contrato diferente das direcionais: recebe um DICIONÁRIO de painéis alinhados no
mesmo eixo de tempo e devolve um dicionário de posições. O backtester roda cada
perna e o resultado do portfólio é a média das pernas (equal-weight por perna,
que é o baseline que qualquer alocação sofisticada tem que bater).
"""
from __future__ import annotations

from typing import Dict, List

import numpy as np
import pandas as pd

from .base import finalize


def align_panels(panels: Dict[str, pd.DataFrame]) -> tuple:
    """
    Alinha vários painéis pelo timestamp comum (inner join).

    Retorna (symbols, timestamps, {feature: matriz (n_bars, n_symbols)}).
    Sem alinhamento explícito, um ativo com histórico mais curto desloca o
    ranking e cria look-ahead silencioso.
    """
    syms = sorted(panels)
    if len(syms) < 3:
        return syms, np.array([]), {}

    common = None
    for s in syms:
        ts = panels[s]["timestamp"].to_numpy(dtype=np.int64)
        common = ts if common is None else np.intersect1d(common, ts)
    if common is None or common.size < 300:
        return syms, np.array([]), {}

    mats: Dict[str, np.ndarray] = {}
    for col in ("close", "ret", "mom_10", "mom_20", "mom_50", "mom_100", "vol_20", "vol_50"):
        cols = []
        for s in syms:
            d = panels[s]
            idx = pd.Index(d["timestamp"].to_numpy(dtype=np.int64))
            pos = idx.get_indexer(common)
            v = d[col].to_numpy(dtype=np.float64) if col in d.columns else np.full(len(d), np.nan)
            cols.append(np.where(pos >= 0, v[np.clip(pos, 0, len(v) - 1)], np.nan))
        mats[col] = np.column_stack(cols)
    return syms, common, mats


def cross_sectional_positions(
    syms: List[str], mats: Dict[str, np.ndarray], p: dict
) -> Dict[str, np.ndarray]:
    """
    Ranqueia por momentum e devolve posição por ativo.

    k ativos no topo ficam long, k na base ficam short (se permitido). A soma das
    posições é ~0 por construção quando short está ligado.
    """
    score = mats.get(f"mom_{int(p['lookback'])}")
    if score is None or score.size == 0:
        return {s: np.zeros(0) for s in syms}

    n_bars, n_sym = score.shape
    k = max(1, min(int(p["k"]), n_sym // 2))
    raw = np.zeros((n_bars, n_sym), dtype=np.float64)

    for i in range(n_bars):
        row = score[i]
        valid = np.isfinite(row)
        if valid.sum() < 2 * k:
            continue
        idx = np.where(valid)[0]
        order = idx[np.argsort(row[idx])]
        shorts, longs = order[:k], order[-k:]
        raw[i, longs] = 1.0 / k
        if p["allow_short"]:
            raw[i, shorts] = -1.0 / k

    if p["vol_scale"]:
        vol = mats.get(f"vol_{int(p['vol_window'])}")
        if vol is not None:
            with np.errstate(divide="ignore", invalid="ignore"):
                inv = 1.0 / vol
            inv = np.nan_to_num(inv, nan=0.0, posinf=0.0, neginf=0.0)
            # normaliza para que a soma dos |pesos| por barra continue ~1
            s = np.sum(np.abs(raw) * inv, axis=1, keepdims=True)
            raw = np.where(s > 1e-12, raw * inv / s, raw)

    # `finalize` aplica o deslocamento de 1 barra, perna por perna
    return {s: finalize(raw[:, j], n_bars) for j, s in enumerate(syms)}


CROSS_SECTIONAL_PARAMS = {
    "lookback": (10, 20, 50, 100),
    "k": (1, 2, 3),
    "allow_short": (True, False),
    "vol_scale": (True, False),
    "vol_window": (20, 50),
}


def cross_sectional_configs() -> List[dict]:
    import itertools

    keys = sorted(CROSS_SECTIONAL_PARAMS)
    vals = [list(CROSS_SECTIONAL_PARAMS[k]) for k in keys]
    return [dict(zip(keys, c)) for c in itertools.product(*vals)]
