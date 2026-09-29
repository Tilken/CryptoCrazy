"""
Rolling Walk-Forward Validation + Combinatorial Purged Cross-Validation (CPCV).

Walk-Forward:
  Gera janelas deslizantes de treino/teste para validacao robusta.
  As janelas se sobrepom no treino mas NAO no teste.

CPCV (Bailey & Lopez de Prado):
  Gera C(k,p) paths combinatoriais. Cada path usa p folds como teste e k-p como treino.
  Purge e embargo removem data leakage entre train/test boundaries.
  Fitness = percentil 10 do Sortino (penaliza regime-dependency).

HIGH-09 fix (2026-04-16):
  Previously `generate_cpcv_paths` returned windows with `train_start=0`,
  which — for any path where multiple test folds are present — let the
  training region overlap with the *other* test folds of the same path.
  This is textbook data leakage under CPCV.

  Additionally, the declared embargo was never applied.

  Now each window carries an `excluded_ranges` list describing every test
  fold in the same path (with purge/embargo padding) that the training
  phase must exclude. The evaluator skips these indices when scoring.
"""
import logging
from itertools import combinations
from dataclasses import dataclass, field
from typing import List, Tuple

logger = logging.getLogger(__name__)


@dataclass
class WalkForwardConfig:
    """Configuracao para rolling walk-forward e CPCV."""

    n_windows: int = 3          # Numero de janelas de teste (walk-forward)
    train_ratio: float = 0.70   # % de treino por janela
    aggregation: str = "mean"   # "mean" | "min" | "median"

    # CPCV (Combinatorial Purged Cross-Validation)
    use_cpcv: bool = False       # Se True, usa CPCV em vez de walk-forward
    cpcv_n_splits: int = 10      # k: número de splits (folds)
    cpcv_n_test: int = 2         # p: folds usados como teste → C(k,p) paths
    cpcv_purge_bars: int = 12    # Barras de purge entre train/test (3h em 15m)
    cpcv_embargo_bars: int = 4   # Barras de embargo após test (1h em 15m)

    def __post_init__(self):
        self.n_windows = max(1, min(self.n_windows, 10))
        self.train_ratio = max(0.50, min(self.train_ratio, 0.90))
        if self.aggregation not in ("mean", "min", "median"):
            self.aggregation = "mean"
        self.cpcv_n_splits = max(3, min(self.cpcv_n_splits, 20))
        self.cpcv_n_test = max(1, min(self.cpcv_n_test, self.cpcv_n_splits - 1))


def _hurst_quick(prices) -> float:
    """Cheap Hurst proxy on a price slice — used only for regime reporting."""
    import numpy as np
    p = np.asarray(prices, dtype=float)
    if len(p) < 32:
        return 0.5
    r = np.diff(np.log(p + 1e-12))
    # Rescaled range over 4 lags
    lags = [2, 4, 8, 16]
    tau = []
    for lag in lags:
        if lag >= len(r):
            break
        diff = r[lag:] - r[:-lag]
        s = float(np.std(diff))
        tau.append(max(s, 1e-12))
    if len(tau) < 2:
        return 0.5
    poly = np.polyfit(np.log(lags[: len(tau)]), np.log(tau), 1)
    return float(np.clip(poly[0] / 2.0 + 0.5, 0.0, 1.0))


def generate_walk_forward_windows(
    n_total: int,
    config: WalkForwardConfig,
    prices=None,
) -> List[Tuple[int, int, int, int]]:
    """
    Gera janelas de walk-forward.

    As janelas de TESTE nao se sobrepom entre si.
    Cada janela de treino inclui dados anteriores ao teste.

    Args:
        n_total: Numero total de barras no dataset
        config: Configuracao walk-forward

    Returns:
        Lista de (train_start, train_end, test_start, test_end)
        onde train_end == test_start e os intervalos sao [start, end)
    """
    n_windows = config.n_windows
    train_ratio = config.train_ratio

    if n_windows <= 1:
        # Fallback: split unico
        split = int(n_total * train_ratio)
        return [(0, split, split, n_total)]

    # Divide o dataset em n_windows segmentos de teste iguais
    # Cada segmento de teste corresponde a uma fatia unica do final
    # O treino eh tudo antes do teste para cada janela

    # Tamanho total de teste = (1 - train_ratio) * n_total
    test_total = int(n_total * (1.0 - train_ratio))
    test_per_window = max(20, test_total // n_windows)

    windows = []
    for i in range(n_windows):
        # Teste: janelas sequenciais nao-sobrepostas do final do dataset
        test_end = n_total - (n_windows - 1 - i) * test_per_window
        test_start = test_end - test_per_window

        # Treino: tudo antes do teste
        train_start = 0
        train_end = test_start

        # Garante que treino tem tamanho minimo
        if train_end - train_start < 200:
            logger.warning(
                f"[WalkForward] Janela {i+1}/{n_windows} descartada: "
                f"treino muito curto ({train_end - train_start} < 200 barras). "
                f"Aumente n_total ou reduza n_windows."
            )
            continue

        windows.append((train_start, train_end, test_start, test_end))

    if not windows:
        # Fallback: todas as janelas descartadas por treino insuficiente
        logger.warning(
            f"[WalkForward] Todas as {n_windows} janelas descartadas. "
            f"Usando split unico {config.train_ratio:.0%}/{1-config.train_ratio:.0%}."
        )
        split = int(n_total * train_ratio)
        return [(0, split, split, n_total)]

    # Regime coverage check (2026-05-14, Fix 4e): if prices were passed,
    # log the Hurst of each test window so it is visible whether the WF
    # actually covers trending periods. If every window is mean-reverting,
    # warn loudly — that's how the prod incident happened (genomes optimized
    # only on ranging data, then failed in a real uptrend).
    if prices is not None:
        regimes = []
        for i, (_, _, ts, te) in enumerate(windows):
            h = _hurst_quick(prices[ts:te])
            r = "trending" if h > 0.6 else "meanrev" if h < 0.4 else "mixed"
            regimes.append((i + 1, h, r))
            logger.info(f"[WalkForward] Window {i+1}: bars [{ts}:{te}) Hurst={h:.3f} → {r}")
        if not any(r == "trending" for _, _, r in regimes):
            logger.warning(
                "[WalkForward] No trending test window in WF — evolved genomes "
                "may be biased toward mean-reversion. Consider longer history "
                "or higher n_windows."
            )

    return windows


@dataclass
class CpcvWindow:
    """One test fold within a CPCV path.

    HIGH-09: carries the `excluded_ranges` list so the training phase can
    skip every *other* test fold of the same path + its embargo region.
    Without this, train regions overlap with other test folds → leakage.
    """
    train_start: int
    train_end: int            # Right-edge of the train region (before purge of THIS fold).
    test_start: int
    test_end: int
    # Ranges (start, end) of other test folds in the SAME path, padded with
    # purge (left) and embargo (right). Train data is the complement of these
    # ranges in [train_start, train_end).
    excluded_ranges: List[Tuple[int, int]] = field(default_factory=list)

    # Back-compat iterator: `train_s, train_e, test_s, test_e = window` still works
    def __iter__(self):
        yield self.train_start
        yield self.train_end
        yield self.test_start
        yield self.test_end


def generate_cpcv_paths(
    n_total: int,
    config: WalkForwardConfig,
) -> List[List["CpcvWindow"]]:
    """
    Gera paths CPCV (Combinatorial Purged Cross-Validation).

    Divide dados em k folds iguais. Para cada combinação C(k,p) de test folds,
    gera um path com um :class:`CpcvWindow` por test fold. Cada window declara
    os ranges dos OUTROS test folds do mesmo path (com purge + embargo), para
    que o consumer possa remover esses índices da região de treino.

    Exemplo: k=10, p=2 → C(10,2)=45 paths independentes.
    Cada path tem 2 windows de test (os 2 folds selecionados).
    Train efetivo = [0, test_start - purge) MENOS os ranges excluídos.

    Args:
        n_total: Número total de barras
        config: WalkForwardConfig com campos cpcv_*

    Returns:
        Lista de paths. Cada path é lista de :class:`CpcvWindow`.
        Por retrocompatibilidade, CpcvWindow iterate como tupla de 4 (train_start,
        train_end, test_start, test_end) — consumers antigos continuam funcionando
        mas IGNORAM `excluded_ranges` (leakage possível se não atualizarem).
    """
    k = config.cpcv_n_splits
    p = config.cpcv_n_test
    purge = config.cpcv_purge_bars
    embargo = config.cpcv_embargo_bars

    # Divide em k folds iguais
    fold_size = n_total // k
    if fold_size < 50:
        logger.warning(
            f"[CPCV] Fold size muito pequeno ({fold_size} < 50 bars). "
            f"Reduzindo k de {k} para {max(3, n_total // 50)}."
        )
        k = max(3, n_total // 50)
        fold_size = n_total // k

    # Limites de cada fold
    fold_bounds: List[Tuple[int, int]] = []
    for i in range(k):
        start = i * fold_size
        end = (i + 1) * fold_size if i < k - 1 else n_total
        fold_bounds.append((start, end))

    def _padded_range(fold_idx: int) -> Tuple[int, int]:
        """Fold bounds padded by purge (left) + embargo (right), clipped to [0, n_total]."""
        s, e = fold_bounds[fold_idx]
        return (max(0, s - purge), min(n_total, e + embargo))

    all_paths: List[List[CpcvWindow]] = []
    for test_fold_indices in combinations(range(k), p):
        path_windows: List[CpcvWindow] = []
        # Pre-compute excluded ranges for this path once (indices of test folds != current)
        padded_by_idx = {fi: _padded_range(fi) for fi in test_fold_indices}

        for fi in test_fold_indices:
            test_start, test_end = fold_bounds[fi]
            train_end = max(0, test_start - purge)
            train_start = 0

            # Excluded ranges for THIS window = every OTHER test fold in the same path,
            # padded with purge+embargo, clipped to the train region.
            excluded: List[Tuple[int, int]] = []
            for other_fi, (os_, oe_) in padded_by_idx.items():
                if other_fi == fi:
                    continue
                lo = max(train_start, os_)
                hi = min(train_end, oe_)
                if hi > lo:
                    excluded.append((lo, hi))
            excluded.sort()

            # Effective train size = [train_start, train_end) minus excluded ranges
            effective_train = (train_end - train_start) - sum(hi - lo for lo, hi in excluded)
            if effective_train < 100:
                continue  # Skip — not enough clean data

            path_windows.append(CpcvWindow(
                train_start=train_start,
                train_end=train_end,
                test_start=test_start,
                test_end=test_end,
                excluded_ranges=excluded,
            ))

        if path_windows:
            all_paths.append(path_windows)

    n_paths = len(all_paths)
    logger.info(
        f"[CPCV] Gerados {n_paths} paths (k={k}, p={p}, "
        f"fold_size={fold_size}, purge={purge}, embargo={embargo})"
    )

    return all_paths
