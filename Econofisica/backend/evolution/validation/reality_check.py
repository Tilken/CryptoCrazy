"""
White's Reality Check — Permutation Test para estratégias evoluídas.

Testa se o Sortino observado é estatisticamente significativo vs. dados aleatórios.
Se a estratégia funciona em dados permutados, é definitivamente overfitting.

Referência: White, H. (2000). "A Reality Check for Data Snooping", Econometrica.
Inspirado por: Ernie Chan (insight 4 — perigo de modelos complexos / viés de snooping).
"""
import logging
import numpy as np
import pandas as pd
from typing import Optional

from backend.evolution.core.genome import StrategyGenome
from backend.evolution.fitness import _evaluate_single_window_fast, _evaluate_single_window

logger = logging.getLogger(__name__)


def _permute_ohlcv(df: pd.DataFrame, seed: int) -> pd.DataFrame:
    """
    Permuta retornos do DataFrame OHLCV preservando estrutura intrabar.

    1. Calcula retornos close-to-close
    2. Permuta aleatoriamente a sequência de retornos
    3. Reconstrói preços a partir dos retornos permutados
    4. Ajusta OHLV proporcionalmente ao close
    """
    rng = np.random.RandomState(seed)
    df_perm = df.copy()

    closes = df["close"].values.astype(float)
    returns = np.diff(closes) / closes[:-1]
    returns[~np.isfinite(returns)] = 0.0

    # Permuta retornos (destroi qualquer padrão temporal)
    shuffled = rng.permutation(returns)

    # Reconstrói preços
    new_closes = np.empty(len(closes))
    new_closes[0] = closes[0]
    for i in range(len(shuffled)):
        new_closes[i + 1] = new_closes[i] * (1.0 + shuffled[i])

    # Ajusta OHLV proporcionalmente
    ratio = new_closes / np.maximum(closes, 1e-10)
    df_perm["close"] = new_closes
    df_perm["open"] = df["open"].values * ratio
    df_perm["high"] = df["high"].values * ratio
    df_perm["low"] = df["low"].values * ratio
    # Volume inalterado (permutação de preços, não de volume)

    return df_perm


def permutation_test(
    genome: StrategyGenome,
    df: pd.DataFrame,
    n_permutations: int = 100,
    capital: float = 1000.0,
    position_size: float = 100.0,
    significance: float = 0.05,
    macro_df: Optional[pd.DataFrame] = None,
) -> dict:
    """
    White's Reality Check: testa genoma contra dados permutados.

    Args:
        genome: Genoma a testar
        df: DataFrame OHLCV (15m operacional)
        n_permutations: Número de permutações (100 = resolução p-value até 0.01)
        capital: Capital inicial
        position_size: Tamanho da posição
        significance: Nível de significância (0.05 = 5%)
        macro_df: DataFrame macro (4h) para MTF — None para permutação

    Returns:
        {
            "observed_sortino": float,
            "null_distribution": list[float],
            "p_value": float,
            "passes": bool,
            "percentile": float,
            "n_permutations": int,
            "significance": float,
        }
    """
    n = len(df)
    split_idx = int(n * 0.70)

    # 1. Avaliar no dado real (OOS = últimos 30%)
    try:
        real_result = _evaluate_single_window_fast(
            genome, df,
            start_idx=split_idx, end_idx=n,
            capital=capital, position_size=position_size,
            macro_df=macro_df,
        )
    except Exception:
        real_result = _evaluate_single_window(
            genome, df,
            start_idx=split_idx, end_idx=n,
            capital=capital, position_size=position_size,
            macro_df=macro_df,
        )

    observed_sortino = real_result.sortino
    logger.info(f"Reality Check: Sortino observado = {observed_sortino:.4f}")

    # 2. Avaliar em dados permutados
    null_sortinos = []
    for i in range(n_permutations):
        df_perm = _permute_ohlcv(df, seed=42 + i)
        try:
            perm_result = _evaluate_single_window_fast(
                genome, df_perm,
                start_idx=split_idx, end_idx=n,
                capital=capital, position_size=position_size,
                macro_df=None,  # Macro não faz sentido em dados permutados
            )
        except Exception:
            perm_result = _evaluate_single_window(
                genome, df_perm,
                start_idx=split_idx, end_idx=n,
                capital=capital, position_size=position_size,
            )
        null_sortinos.append(perm_result.sortino)

        if (i + 1) % 25 == 0:
            logger.info(f"Reality Check: {i+1}/{n_permutations} permutacoes completas")

    # 3. Calcular p-value
    null_arr = np.array(null_sortinos)
    p_value = float(np.mean(null_arr >= observed_sortino))
    percentile = float(np.mean(null_arr < observed_sortino) * 100)

    # Fase 0 (2026-09-28): o gate exige p<alpha E Sortino observado POSITIVO.
    #
    # O RC de 2026-05-25 "aprovou" 3 de 5 genomas com Sortino NEGATIVO:
    #   BTC_top1 sortino=-4.83 p=0.012 -> passes=True
    #   BTC_top2 sortino=-4.25 p=0.002 -> passes=True
    #   ETH_top1 sortino=-2.80 p=0.048 -> passes=True
    # O p-valor só dizia "perde significativamente MENOS que o aleatório" —
    # habilidade negativa não-aleatória, não edge. Esses 3 genomas foram para
    # paper com 68% de US$45k e perderam 7,77% em 11 horas.
    significant = p_value < significance
    profitable = observed_sortino > 0.0
    passes = bool(significant and profitable)
    if significant and not profitable:
        reject_reason = (
            f"p={p_value:.4f} significativo MAS sortino observado {observed_sortino:.4f} <= 0: "
            f"a estrategia perde menos que o aleatorio, o que nao e edge"
        )
        logger.warning(f"Reality Check REJEITADO: {reject_reason}")
    elif not significant:
        reject_reason = f"p={p_value:.4f} >= alpha={significance}"
    else:
        reject_reason = None

    logger.info(
        f"Reality Check: p-value={p_value:.4f}, sortino={observed_sortino:.4f}, "
        f"percentil={percentile:.1f}%, passa={passes} (threshold={significance})"
    )

    return {
        "observed_sortino": round(observed_sortino, 4),
        "null_distribution": [round(s, 4) for s in null_sortinos],
        "null_mean": round(float(null_arr.mean()), 4),
        "null_std": round(float(null_arr.std()), 4),
        "p_value": round(p_value, 4),
        "passes": passes,
        "significant": significant,
        "profitable": profitable,
        "reject_reason": reject_reason,
        "percentile": round(percentile, 1),
        "n_permutations": n_permutations,
        "significance": significance,
    }
