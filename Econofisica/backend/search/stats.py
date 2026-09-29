"""
Correção de multiple testing para a busca larga (Semana 2, requisito 3).

O princípio: **a barra sobe conforme testamos mais**. Se a busca avalia 50.000
configurações, o melhor Sharpe encontrado por puro acaso é muito maior do que se
avaliasse 100 — e o critério de aprovação tem que refletir isso.

Histórico do problema neste projeto:
  * a leva v2 rodava ~3.520 avaliações acreditando serem 600;
  * o DSR lia `n_trials` de um thread-local que não existia nos workers, então
    usava n_trials=1 — nenhuma correção;
  * o DSR também comparava Sharpe ANUALIZADO com um E[max SR] por-observação,
    escalas diferentes por ~16x.
Resultado: DSR=1,0 em praticamente todo genoma, inclusive nos que perdiam
dinheiro out-of-sample.

Aqui o contador é explícito, global ao run inteiro (todas as famílias, todos os
timeframes, todos os instrumentos), e viaja com o resultado. Multiprocessing
resolve o resto: cada worker devolve quantas avaliações fez, e o agregador soma.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, Optional

import numpy as np

_EULER = 0.5772156649015329


def expected_max_sharpe_h0(n_trials: int, n_obs: int) -> float:
    """
    E[max Sharpe | H0] — o Sharpe POR OBSERVAÇÃO que a melhor de `n_trials`
    estratégias sem edge nenhum alcança por acaso.

    Bailey & López de Prado (2014): o máximo esperado de N variáveis normais
    padrão é ~sqrt(2 ln N) · (1 - γ/(2 ln N)) + γ/(2 sqrt(2 ln N)), e o Sharpe
    por observação de uma série sem edge tem desvio-padrão ~1/sqrt(n_obs).
    """
    if n_trials < 2 or n_obs < 2:
        return 0.0
    ln_k = math.log(n_trials)
    z = (
        math.sqrt(2.0 * ln_k) * (1.0 - _EULER / (2.0 * ln_k))
        + _EULER / (2.0 * math.sqrt(2.0 * ln_k))
    )
    return z / math.sqrt(n_obs)


def expected_max_sharpe_annualized(
    n_trials: int, n_obs: int, bars_per_year: float
) -> float:
    """O mesmo envelope, anualizado — para comparar com um Sharpe reportado."""
    return expected_max_sharpe_h0(n_trials, n_obs) * math.sqrt(max(bars_per_year, 1e-9))


def deflated_sharpe(
    sharpe_per_obs: float,
    n_obs: int,
    n_trials: int,
    skew: float = 0.0,
    excess_kurtosis: float = 0.0,
) -> float:
    """
    Deflated Sharpe Ratio. `sharpe_per_obs` DEVE ser por observação — a mesma
    escala do benchmark `expected_max_sharpe_h0`.
    """
    from scipy.stats import norm

    if n_obs < 4 or n_trials < 1:
        return 0.0
    e_max = expected_max_sharpe_h0(max(n_trials, 1), n_obs)
    sr = float(sharpe_per_obs)
    var = (
        1.0
        + 0.5 * sr**2
        - float(skew) * sr
        + (float(excess_kurtosis) / 4.0) * sr**2
    ) / max(n_obs - 1, 1)
    se = math.sqrt(max(var, 1e-18))
    if se < 1e-12:
        return 1.0 if sr > e_max else 0.0
    return float(np.clip(norm.cdf((sr - e_max) / se), 0.0, 1.0))


def min_sharpe_to_pass(
    n_obs: int, n_trials: int, bars_per_year: float, alpha: float = 0.95
) -> float:
    """
    Sharpe ANUALIZADO mínimo para o DSR atingir `alpha`, dado o tamanho da
    busca. É a "barra" em unidades legíveis — sobe com n_trials.
    """
    from scipy.stats import norm

    if n_obs < 4:
        return float("inf")
    e_max = expected_max_sharpe_h0(max(n_trials, 1), n_obs)
    z = norm.ppf(alpha)
    # resolve sr - z*se(sr) = e_max iterativamente (se depende de sr)
    sr = e_max
    for _ in range(64):
        se = math.sqrt(max((1.0 + 0.5 * sr**2) / max(n_obs - 1, 1), 1e-18))
        nxt = e_max + z * se
        if abs(nxt - sr) < 1e-12:
            break
        sr = nxt
    return sr * math.sqrt(max(bars_per_year, 1e-9))


@dataclass
class TrialCounter:
    """
    Contador do tamanho TOTAL da busca. Um por run.

    `by_family` existe para o relatório; o que alimenta DSR e PBO é o `total`,
    porque a seleção final escolhe entre TODAS as hipóteses testadas — não
    apenas dentro de uma família.
    """

    total: int = 0
    by_family: Dict[str, int] = field(default_factory=dict)
    by_symbol: Dict[str, int] = field(default_factory=dict)

    def add(self, n: int, family: str = "", symbol: str = "") -> None:
        n = int(n)
        if n <= 0:
            return
        self.total += n
        if family:
            self.by_family[family] = self.by_family.get(family, 0) + n
        if symbol:
            self.by_symbol[symbol] = self.by_symbol.get(symbol, 0) + n

    def merge(self, other: "TrialCounter") -> None:
        self.total += other.total
        for k, v in other.by_family.items():
            self.by_family[k] = self.by_family.get(k, 0) + v
        for k, v in other.by_symbol.items():
            self.by_symbol[k] = self.by_symbol.get(k, 0) + v

    def envelope(self, n_obs: int, bars_per_year: float) -> dict:
        """O envelope de ruído do run, em unidades reportáveis."""
        return {
            "n_trials_total": self.total,
            "n_obs": int(n_obs),
            "e_max_sharpe_per_obs_h0": round(
                expected_max_sharpe_h0(self.total, n_obs), 6
            ),
            "e_max_sharpe_annualized_h0": round(
                expected_max_sharpe_annualized(self.total, n_obs, bars_per_year), 4
            ),
            "min_sharpe_ann_to_pass_dsr95": round(
                min_sharpe_to_pass(n_obs, self.total, bars_per_year, 0.95), 4
            ),
        }

    def to_dict(self) -> dict:
        return {
            "total": self.total,
            "by_family": dict(sorted(self.by_family.items())),
            "by_symbol": dict(sorted(self.by_symbol.items())),
        }
