"""
PBO — Probability of Backtest Overfitting (Bailey, Borwein, López de Prado & Zhu, 2014).

Mede exatamente o modo de falha que derrubou a leva v2: o ranking in-sample não
se preserva out-of-sample. Nos 15 genomas v2 o genoma top-1 por fitness IS
falhou walk-forward em BTC (7,77 -> -5,48), ETH (7,04 -> -2,16), SOL e ADA — o
fitness in-sample tinha poder preditivo NEGATIVO. Nenhuma métrica do pipeline
capturava isso; o PBO captura por construção.

Método (CSCV — Combinatorially Symmetric Cross-Validation):

  1. Monta a matriz M (T observações x N configurações candidatas) de retornos.
  2. Parte as T observações em S blocos contíguos de tamanho igual.
  3. Para cada combinação de S/2 blocos como IS (as outras S/2 como OOS):
       a. escolhe n* = argmax do desempenho IS;
       b. mede o rank RELATIVO de n* entre as N configurações no OOS;
       c. converte o rank em logit: w = rank/(N+1), lambda = ln(w/(1-w)).
  4. PBO = fração das combinações em que lambda <= 0, isto é, em que a
     configuração escolhida IS ficou na metade INFERIOR do ranking OOS.

Leitura: PBO = 0,5 significa que escolher pelo backtest é o mesmo que sortear.
PBO > 0,5 significa que o backtest é pior que sortear. Gate usual: PBO < 0,30.

Calibração medida nesta implementação (T=1000, N=20, S=10, 12 seeds):

    H0 (nenhuma config com edge)     PBO médio 0,502  (teoria: 0,50)  ✓
    H0 com edge negativo comum       PBO médio 0,507
    1 de 20 com edge genuíno         PBO médio 0,018, máx 0,067

LIMITAÇÃO IMPORTANTE: a estimativa de UM trial tem variância alta — sob H0 o
PBO observado vai de 0,12 a 0,85, e ~8-17% das vezes cai abaixo de 0,30 por
sorte. O gate PBO<0,30 portanto tem falso-positivo de ~10%, não ~0%. Não é um
teste definitivo sozinho; é uma das condições.

NOTA sobre `degradation_slope`: em CSCV o IS e o OOS PARTICIONAM o mesmo
dataset fixo, então se uma config vai melhor na metade IS ela vai pior na
metade OOS por construção. O slope tende a -1 mesmo com edge real (medido:
-0,998 no caso B). É diagnóstico da mecânica do CSCV, não da estratégia —
não use como sinal.
"""
from __future__ import annotations

import itertools
import logging
import math
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

import numpy as np

logger = logging.getLogger(__name__)

DEFAULT_N_SPLITS = 10  # S; C(10,5) = 252 combinações
DEFAULT_PBO_THRESHOLD = 0.30


@dataclass
class PBOResult:
    pbo: float
    n_combinations: int
    n_configs: int
    n_observations: int
    n_splits: int
    logits: List[float] = field(default_factory=list)
    is_sharpes: List[float] = field(default_factory=list)
    oos_sharpes: List[float] = field(default_factory=list)
    threshold: float = DEFAULT_PBO_THRESHOLD
    passes: bool = False
    degradation_slope: Optional[float] = None
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "pbo": round(self.pbo, 4),
            "n_combinations": self.n_combinations,
            "n_configs": self.n_configs,
            "n_observations": self.n_observations,
            "n_splits": self.n_splits,
            "threshold": self.threshold,
            "passes": self.passes,
            "mean_is_sharpe": round(float(np.mean(self.is_sharpes)), 4) if self.is_sharpes else None,
            "mean_oos_sharpe": round(float(np.mean(self.oos_sharpes)), 4) if self.oos_sharpes else None,
            "degradation_slope": (
                round(self.degradation_slope, 4) if self.degradation_slope is not None else None
            ),
            "error": self.error,
        }


def _sharpe(x: np.ndarray) -> float:
    """Sharpe por observação (não anualizado — PBO só usa o ranking)."""
    if x.size < 2:
        return 0.0
    sd = float(np.std(x, ddof=1))
    if sd < 1e-12:
        return 0.0
    return float(np.mean(x) / sd)


def compute_pbo(
    returns_matrix: Sequence[Sequence[float]],
    n_splits: int = DEFAULT_N_SPLITS,
    threshold: float = DEFAULT_PBO_THRESHOLD,
    max_combinations: int = 1000,
) -> PBOResult:
    """
    `returns_matrix`: lista de N séries de retornos, uma por configuração
    candidata, TODAS alinhadas no mesmo eixo temporal de comprimento T.
    """
    M = np.asarray(returns_matrix, dtype=float)
    if M.ndim != 2:
        return PBOResult(1.0, 0, 0, 0, n_splits, error="returns_matrix precisa ser 2-D (N x T)")
    M = M.T  # -> (T observações, N configurações)
    T, N = M.shape

    if N < 2:
        return PBOResult(
            1.0, 0, N, T, n_splits,
            error="PBO exige >= 2 configuracoes candidatas (o PBO mede SELECAO entre alternativas)",
        )
    # S precisa ser par e cada bloco precisa ter observações suficientes.
    n_splits = max(4, min(int(n_splits), T // 2))
    if n_splits % 2 == 1:
        n_splits -= 1
    if n_splits < 4:
        return PBOResult(1.0, 0, N, T, n_splits, error=f"amostra curta demais para CSCV (T={T})")

    M = np.nan_to_num(M, nan=0.0, posinf=0.0, neginf=0.0)

    bounds = np.linspace(0, T, n_splits + 1).astype(int)
    blocks = [np.arange(bounds[i], bounds[i + 1]) for i in range(n_splits)]

    half = n_splits // 2
    combos = list(itertools.combinations(range(n_splits), half))
    if len(combos) > max_combinations:
        rng = np.random.default_rng(42)
        idx = rng.choice(len(combos), size=max_combinations, replace=False)
        combos = [combos[i] for i in sorted(idx)]

    logits: List[float] = []
    is_sh: List[float] = []
    oos_sh: List[float] = []

    for is_blocks in combos:
        oos_blocks = [b for b in range(n_splits) if b not in is_blocks]
        is_rows = np.concatenate([blocks[b] for b in is_blocks])
        oos_rows = np.concatenate([blocks[b] for b in oos_blocks])

        r_is = np.array([_sharpe(M[is_rows, n]) for n in range(N)])
        r_oos = np.array([_sharpe(M[oos_rows, n]) for n in range(N)])

        n_star = int(np.argmax(r_is))
        is_sh.append(float(r_is[n_star]))
        oos_sh.append(float(r_oos[n_star]))

        # Rank relativo de n* no OOS: 1 = pior, N = melhor.
        order = np.argsort(np.argsort(r_oos))  # 0..N-1, maior = melhor
        rank = int(order[n_star]) + 1
        w = rank / (N + 1.0)
        w = min(max(w, 1e-9), 1 - 1e-9)
        logits.append(math.log(w / (1.0 - w)))

    logits_arr = np.array(logits)
    pbo = float(np.mean(logits_arr <= 0.0))

    slope = None
    if len(is_sh) > 2 and float(np.std(is_sh)) > 1e-12:
        slope = float(np.polyfit(is_sh, oos_sh, 1)[0])

    res = PBOResult(
        pbo=pbo,
        n_combinations=len(combos),
        n_configs=N,
        n_observations=T,
        n_splits=n_splits,
        logits=[round(x, 4) for x in logits],
        is_sharpes=is_sh,
        oos_sharpes=oos_sh,
        threshold=threshold,
        passes=bool(pbo < threshold),
        degradation_slope=slope,
    )
    logger.info(
        f"PBO: {pbo:.4f} ({len(combos)} combinacoes, N={N}, T={T}, S={n_splits}) "
        f"passa={res.passes} (threshold {threshold}) slope_IS->OOS={slope}"
    )
    return res


def align_equity_returns(
    equity_curves: Sequence[Sequence[float]],
) -> Optional[np.ndarray]:
    """
    Converte equity curves por-barra em retornos alinhados num eixo comum.

    Trunca no comprimento mínimo — as curvas vêm de backtests na MESMA janela,
    então divergências de comprimento são de borda (último trade aberto).
    """
    curves = [np.asarray(c, dtype=float) for c in equity_curves if c is not None and len(c) > 2]
    if len(curves) < 2:
        return None
    L = min(len(c) for c in curves)
    if L < 4:
        return None
    rets = []
    for c in curves:
        c = c[:L]
        prev = np.maximum(c[:-1], 1e-12)
        rets.append(np.diff(c) / prev)
    return np.asarray(rets, dtype=float)
