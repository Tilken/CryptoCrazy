"""
Contrato das famílias de estratégia.

Uma família é: um nome, um espaço de parâmetros enumerável, e uma função que
transforma (painel de features, params) num vetor de POSIÇÃO por barra.

A regra que impede look-ahead está aqui, num lugar só: `finalize()` desloca o
sinal em uma barra. A família decide com informação até o fechamento da barra i
e a posição vale a partir de i+1. Nenhuma família deve deslocar por conta
própria — se todas chamarem `finalize`, o viés não pode entrar por descuido.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Callable, Dict, Iterator, List, Optional, Sequence

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Family:
    name: str
    kind: str  # "directional" | "cross_sectional" | "carry"
    param_space: Dict[str, Sequence]
    signal_fn: Callable[[pd.DataFrame, dict], np.ndarray]
    description: str = ""
    # Famílias cross-sectional recebem vários painéis e devolvem posição por ativo
    multi_asset: bool = False

    def configs(self) -> List[dict]:
        """Produto cartesiano do espaço de parâmetros, em ordem determinística."""
        keys = sorted(self.param_space)
        vals = [list(self.param_space[k]) for k in keys]
        return [dict(zip(keys, combo)) for combo in itertools.product(*vals)]

    def n_configs(self) -> int:
        n = 1
        for v in self.param_space.values():
            n *= max(1, len(list(v)))
        return n


def finalize(raw: np.ndarray, n: int) -> np.ndarray:
    """
    Desloca o sinal em 1 barra e limpa NaN.

    `raw[i]` é a decisão tomada com dados ATÉ o fechamento da barra i.
    A posição resultante vale DURANTE a barra i+1. É o único ponto do framework
    onde esse deslocamento acontece.
    """
    out = np.zeros(n, dtype=np.float64)
    r = np.nan_to_num(np.asarray(raw, dtype=np.float64), nan=0.0, posinf=0.0, neginf=0.0)
    m = min(n - 1, r.size)
    if m > 0:
        out[1 : m + 1] = np.clip(r[:m], -1.0, 1.0)
    return out


def _col(df: pd.DataFrame, name: str) -> np.ndarray:
    return df[name].to_numpy(dtype=np.float64) if name in df.columns else np.full(len(df), np.nan)


def vol_target_scale(
    df: pd.DataFrame, vol_col: str, target_ann_vol: float, bar_minutes: float
) -> np.ndarray:
    """
    Escala de posição por volatilidade-alvo, limitada a [0, 1].

    Sem isto, uma posição de tamanho 1 em BTC e em DOGE representam riscos
    completamente diferentes, e o Sharpe da busca mede mais a volatilidade do
    ativo que a qualidade do sinal.
    """
    bars_per_year = (365.0 * 24.0 * 60.0) / max(bar_minutes, 1e-9)
    v = _col(df, vol_col) * np.sqrt(bars_per_year)
    with np.errstate(divide="ignore", invalid="ignore"):
        s = target_ann_vol / v
    return np.clip(np.nan_to_num(s, nan=0.0, posinf=0.0, neginf=0.0), 0.0, 1.0)
