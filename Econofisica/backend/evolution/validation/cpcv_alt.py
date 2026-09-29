"""CPCV-alt: Cross-validation por blocos com purga, 2 modos.

v2 2026-05-25 — Substitui WFM como gate primário.

Conceito:
  - Divide a janela total (default 730d) em K blocos contíguos de tamanho igual.
  - Cada FOLD escolhe um subconjunto de blocos como OOS; restante = treino.
  - Aplica PURGE GAP de N dias entre blocos consecutivos pra evitar leakage
    (features lagged podem vazar info do bloco vizinho).
  - Modos:
      "alternating": blocos pares = treino, ímpares = OOS (Fold 0). Inverter no Fold 1.
      "random": amostragem aleatória 50/50 com seed reproduzível por fold.
  - Critério de promoção: survival_rate ≥ gate em N folds (default 70%).

API principal:
  generate_cpcv_alt_folds(n_blocks, n_folds, mode, purge_days, block_days, seed)
  → lista de Fold(train_idx, oos_idx)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Tuple, Literal
import math
import random


@dataclass
class CpcvAltFold:
    """Um fold = blocos de treino + blocos OOS + ranges (start_idx, end_idx) em bars."""
    fold_id: int
    train_block_ids: List[int]
    oos_block_ids: List[int]
    purged_block_ids: List[int]                 # blocos descartados por purge
    train_ranges: List[Tuple[int, int]]         # (start_bar, end_bar) por bloco de treino
    oos_ranges: List[Tuple[int, int]]


@dataclass
class CpcvAltConfig:
    n_blocks: int = 24
    n_folds: int = 8
    mode: Literal["alternating", "random"] = "random"
    purge_blocks: int = 1     # blocos adjacentes aos OOS são purgados do treino
    seed: int = 42            # determinismo


def _block_ranges(total_bars: int, n_blocks: int) -> List[Tuple[int, int]]:
    """Divide [0, total_bars) em n_blocks contíguos (último absorve sobras)."""
    bs = total_bars // n_blocks
    ranges = []
    for i in range(n_blocks):
        start = i * bs
        end = (i + 1) * bs if i < n_blocks - 1 else total_bars
        ranges.append((start, end))
    return ranges


def _purge(train_blocks: List[int], oos_blocks: List[int], n_blocks: int,
           purge_blocks: int) -> Tuple[List[int], List[int]]:
    """Remove de train_blocks qualquer bloco a ≤ purge_blocks de distância de algum OOS."""
    if purge_blocks <= 0:
        return train_blocks, []
    oos_set = set(oos_blocks)
    purged = set()
    for b in train_blocks:
        for o in oos_set:
            if abs(b - o) <= purge_blocks:
                purged.add(b)
                break
    return [b for b in train_blocks if b not in purged], sorted(purged)


def generate_cpcv_alt_folds(total_bars: int, cfg: CpcvAltConfig) -> List[CpcvAltFold]:
    """Gera lista de folds segundo a config.

    - alternating: 2 folds (Fold0=ímpares OOS, Fold1=pares OOS). n_folds ignorado se > 2.
    - random: cfg.n_folds folds com amostragem 50/50 reproduzível.
    """
    if total_bars < cfg.n_blocks * 10:
        raise ValueError(f"total_bars={total_bars} insuficiente para {cfg.n_blocks} blocos")

    ranges = _block_ranges(total_bars, cfg.n_blocks)
    all_blocks = list(range(cfg.n_blocks))
    folds: List[CpcvAltFold] = []

    if cfg.mode == "alternating":
        for fid in range(min(cfg.n_folds, 2)):
            if fid == 0:
                oos = [b for b in all_blocks if b % 2 == 1]
            else:
                oos = [b for b in all_blocks if b % 2 == 0]
            train = [b for b in all_blocks if b not in oos]
            train, purged = _purge(train, oos, cfg.n_blocks, cfg.purge_blocks)
            folds.append(CpcvAltFold(
                fold_id=fid, train_block_ids=train, oos_block_ids=oos,
                purged_block_ids=purged,
                train_ranges=[ranges[b] for b in train],
                oos_ranges=[ranges[b] for b in oos],
            ))
    elif cfg.mode == "random":
        rng = random.Random(cfg.seed)
        for fid in range(cfg.n_folds):
            shuffled = list(all_blocks)
            rng.shuffle(shuffled)
            half = cfg.n_blocks // 2
            oos = sorted(shuffled[:half])
            train = [b for b in all_blocks if b not in oos]
            train, purged = _purge(train, oos, cfg.n_blocks, cfg.purge_blocks)
            folds.append(CpcvAltFold(
                fold_id=fid, train_block_ids=train, oos_block_ids=oos,
                purged_block_ids=purged,
                train_ranges=[ranges[b] for b in train],
                oos_ranges=[ranges[b] for b in oos],
            ))
    else:
        raise ValueError(f"mode inválido: {cfg.mode}")
    return folds


def purge_blocks_for(purge_days: float, total_days: float, n_blocks: int) -> int:
    """
    Converte purge em DIAS para purge em BLOCOS, usando o tamanho real do bloco.

    Fase 0 (2026-09-28) — bug corrigido. Antes era
        max(1, round(purge_days / 30 * 1.0))
    que devolvia 1 para QUALQUER purge_days entre 1 e 44: o setting
    ECONO_VALIDATION_PURGE_DAYS era inerte. Pior, o divisor 30 era um tamanho
    de bloco hardcoded que nao correspondia ao real (730d/24 = 30,4d na v2;
    950d/24 = 39,6d agora).

    A purga tem granularidade de bloco, entao qualquer purge_days menor que o
    tamanho do bloco ainda da 1 bloco — mas agora isso e uma consequencia
    explicita da aritmetica, e purge_days maiores escalam de verdade.
    """
    if n_blocks <= 0 or total_days <= 0:
        return 1
    block_days = total_days / n_blocks
    if block_days <= 0:
        return 1
    return max(1, int(math.ceil(float(purge_days) / block_days)))


def cfg_from_settings(total_days: float | None = None, n_blocks: int = 24):
    """Constrói CpcvAltConfig a partir de backend.config.settings."""
    from backend.config.settings import settings
    if total_days is None:
        total_days = float(settings.evolution_days_default)
    return CpcvAltConfig(
        n_blocks=n_blocks,
        n_folds=int(settings.validation_folds),
        mode=settings.validation_mode,
        purge_blocks=purge_blocks_for(
            settings.validation_purge_days, total_days, n_blocks
        ),
        seed=42,
    )


def evaluate_genome_cpcv(
    genome_dict: dict,
    df_main,                    # pd.DataFrame com index temporal (timeframe principal)
    fitness_fn,                 # callable(df_subset, genome_dict) -> dict com pnl_pct, sharpe, etc.
    cfg: CpcvAltConfig | None = None,
) -> dict:
    """Avalia um genoma em todos os folds. Retorna agregado por fold + decisão de gate.

    fitness_fn deve receber (df_subset, genome) e retornar dict com pelo menos:
      {"pnl_pct": float, "sharpe": float, "sortino": float, "max_dd_pct": float,
       "n_trades": int}
    """
    if cfg is None:
        cfg = cfg_from_settings()
    folds = generate_cpcv_alt_folds(len(df_main), cfg)
    results = []
    for fold in folds:
        oos_pnl_per_block = []
        oos_dd_max = 0.0
        oos_trades = 0
        oos_sharpe_vals = []
        for (s, e) in fold.oos_ranges:
            sub = df_main.iloc[s:e]
            if len(sub) < 50:
                continue
            try:
                r = fitness_fn(sub, genome_dict)
            except Exception as ex:
                r = {"error": str(ex), "pnl_pct": 0.0, "sharpe": 0.0,
                     "sortino": 0.0, "max_dd_pct": 0.0, "n_trades": 0}
            oos_pnl_per_block.append(r.get("pnl_pct", 0.0))
            oos_dd_max = max(oos_dd_max, r.get("max_dd_pct", 0.0))
            oos_trades += r.get("n_trades", 0)
            if r.get("sharpe") is not None:
                oos_sharpe_vals.append(r["sharpe"])
        results.append({
            "fold_id": fold.fold_id,
            "n_oos_blocks": len(fold.oos_ranges),
            "n_train_blocks": len(fold.train_ranges),
            "n_purged": len(fold.purged_block_ids),
            "oos_pnl_per_block": oos_pnl_per_block,
            "oos_pnl_mean": sum(oos_pnl_per_block) / max(1, len(oos_pnl_per_block)),
            "oos_pnl_min": min(oos_pnl_per_block) if oos_pnl_per_block else 0.0,
            "oos_dd_max": oos_dd_max,
            "oos_trades": oos_trades,
            "oos_sharpe_mean": sum(oos_sharpe_vals) / max(1, len(oos_sharpe_vals)),
        })
    # Gate (Fase 0, 2026-09-28): exige PnL OOS POSITIVO no fold.
    #
    # O critério original era `oos_pnl_mean > -2.0`, isto é "nao perde mais que
    # 2% por bloco". Uma estrategia perdendo 1,9% por bloco passava em 8/8
    # folds. Foi exatamente assim que os 5 robos v1 "sobreviveram 8/8" ao gate
    # de walk-forward recente enquanto TODOS tinham PnL medio negativo
    # (-0,42% a -1,19% por janela de 7 dias). Um gate que aprova perdedores
    # nao e um gate.
    survived = sum(1 for r in results
                   if r["oos_pnl_mean"] > 0.0 and r["oos_dd_max"] < 25.0)
    survival_rate = survived / max(1, len(results))
    return {
        "config": {
            "mode": cfg.mode, "n_blocks": cfg.n_blocks, "n_folds": cfg.n_folds,
            "purge_blocks": cfg.purge_blocks, "seed": cfg.seed,
        },
        "folds": results,
        "survived": survived,
        "total_folds": len(results),
        "survival_rate": round(survival_rate, 4),
        "gate_criterion": "oos_pnl_mean > 0 AND oos_dd_max < 25%",
        "pass_gate": survival_rate >= 0.70,
    }
