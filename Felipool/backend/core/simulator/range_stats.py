"""Estatística de range — block bootstrap sobre dados históricos reais.

NÃO é ML nem otimizador: é estatística descritiva. Reamostramos BLOCOS de
dias reais (retorno log, fee APR e funding juntos — preserva autocorrelação
e a correlação vol↔fees), reconstruímos caminhos de preço do tamanho do
horizonte e re-simulamos cada caminho com a MESMA engine validada (custos,
ordem mínima, margem). Percentis saem da distribuição empírica — nenhuma
hipótese gaussiana/lognormal.

Validação da matemática estatística (tests/test_range_stats.py):
- bootstrap de retornos gaussianos iid reproduz o MC gaussiano direto
  (prob. de saída do range dentro de ~3 p.p.)
- média/variância dos caminhos reamostrados ≈ amostra original
- percentis contra numpy.percentile em arrays conhecidos
- vol zero → 100% do tempo em range, 0% de prob. de saída
"""
from __future__ import annotations

import math
import random
from typing import Any, Optional

import numpy as np

from core.simulator.engine import CostParams, SimResult, run_lp_hedge

DEFAULT_BLOCK_LEN = 10
DEFAULT_HORIZON = 90
DEFAULT_N_PATHS = 200
MAX_N_PATHS = 500
DEFAULT_WIDTHS = (2.5, 5.0, 7.5, 10.0, 15.0, 20.0, 30.0)
LOW_SAMPLE_DAYS = 180


def _to_rows(series: list[dict]) -> list[tuple[float, float, float]]:
    """(log_return, fee_apr, funding) por dia — o retorno usa o dia anterior."""
    rows = []
    for prev, cur in zip(series, series[1:]):
        if prev["close"] > 0 and cur["close"] > 0:
            rows.append((math.log(cur["close"] / prev["close"]),
                         cur["fee_apr"], cur["funding"]))
    return rows


def block_bootstrap_paths(
    series: list[dict],
    horizon_days: int,
    n_paths: int,
    block_len: int = DEFAULT_BLOCK_LEN,
    seed: int = 42,
) -> list[list[dict]]:
    """Caminhos sintéticos por reamostragem de blocos contíguos dos dados reais.

    Cada bloco carrega (retorno, fee_apr, funding) do MESMO dia — dias de
    vol alta vêm com as fees de vol alta. P0 = último close da janela.
    """
    rows = _to_rows(series)
    if len(rows) < max(block_len * 2, 20):
        raise ValueError(f"amostra insuficiente p/ bootstrap ({len(rows)} retornos)")
    rng = random.Random(seed)
    p0 = series[-1]["close"]
    n_starts = len(rows) - block_len + 1

    paths = []
    for _ in range(n_paths):
        picked: list[tuple[float, float, float]] = []
        while len(picked) < horizon_days:
            start = rng.randrange(n_starts)
            picked.extend(rows[start:start + block_len])
        picked = picked[:horizon_days]
        path = []
        price = p0
        for i, (r, fee, fund) in enumerate(picked):
            price *= math.exp(r)
            path.append({"date": f"d{i:04d}", "close": price,
                         "fee_apr": fee, "funding": fund})
        paths.append(path)
    return paths


def _pct(values: list[float], digits: int = 2) -> dict:
    arr = np.asarray(values, dtype=float)
    p10, p50, p90 = np.percentile(arr, [10, 50, 90])
    return {"p10": round(float(p10), digits), "p50": round(float(p50), digits),
            "p90": round(float(p90), digits)}


def _simulate_paths(
    paths: list[list[dict]],
    capital: float,
    width: float,
    costs: CostParams,
    hedge_ratio: float,
    fee_haircut: float,
    model: str,
    model_params: Optional[dict],
) -> list[SimResult]:
    out = []
    for p in paths:
        out.append(run_lp_hedge(capital, width, p, costs, hedge_ratio, fee_haircut,
                                model=model, model_params=model_params))
    return out


def _stats_from_results(results: list[SimResult], capital: float,
                        horizon_days: int, width_pct: float) -> dict:
    """Distribuições agregadas de um conjunto de simulações bootstrap."""
    net_ann = [r.annualized_pct for r in results]
    tir = [r.days_in_range / max(r.days, 1) * 100 for r in results]
    fee_ann = [r.lp_fees_usd / capital * (365 / max(r.days, 1)) * 100 for r in results]
    il_ann = [r.il_gamma_usd / capital * (365 / max(r.days, 1)) * 100 for r in results]
    rebal = [float(r.n_rebalances) for r in results]
    rebal_cost = [r.rebalance_costs_usd + r.gas_usd for r in results]
    skipped = [float(r.n_skipped_min_order) for r in results]
    exited = sum(1 for r in results if r.n_rebalances > 0)

    return {
        "width_pct": width_pct,
        "time_in_range_pct": _pct(tir, 1),
        "prob_exit_horizon_pct": round(exited / len(results) * 100, 1),
        "net_return_ann_pct": _pct(net_ann),
        "fee_apr_captured_pct": _pct(fee_ann),
        "il_ann_pct": _pct(il_ann),
        "rebalances": {"mean": round(float(np.mean(rebal)), 2),
                       "p90": round(float(np.percentile(rebal, 90)), 1)},
        "rebalance_cost_usd": {"mean": round(float(np.mean(rebal_cost)), 2),
                               "p90": round(float(np.percentile(rebal_cost, 90)), 2)},
        "skipped_min_order_mean": round(float(np.mean(skipped)), 2),
    }


def compute_range_stats(
    series: list[dict],
    capital: float,
    range_width: float,           # fração do range selecionado
    costs: CostParams,
    hedge_ratio: float,
    fee_haircut: float = 1.0,
    model: str = "univ3",
    model_params: Optional[dict] = None,
    horizon_days: int = DEFAULT_HORIZON,
    n_paths: int = DEFAULT_N_PATHS,
    widths_pct: tuple = DEFAULT_WIDTHS,
    block_len: int = DEFAULT_BLOCK_LEN,
    seed: int = 42,
) -> dict:
    """Estatísticas do range selecionado + curva de trade-off por largura.

    Os MESMOS caminhos bootstrap são usados em todas as larguras (variância
    comum — a comparação entre larguras não é poluída por ruído amostral).
    """
    paths = block_bootstrap_paths(series, horizon_days, n_paths, block_len, seed)

    selected = _stats_from_results(
        _simulate_paths(paths, capital, range_width, costs, hedge_ratio,
                        fee_haircut, model, model_params),
        capital, horizon_days, round(range_width * 100, 2))

    tradeoff = []
    for w_pct in widths_pct:
        st = _stats_from_results(
            _simulate_paths(paths, capital, w_pct / 100.0, costs, hedge_ratio,
                            fee_haircut, model, model_params),
            capital, horizon_days, w_pct)
        tradeoff.append({
            "width_pct": w_pct,
            "net_return_ann_pct": st["net_return_ann_pct"],
            "fee_apr_captured_p50_pct": st["fee_apr_captured_pct"]["p50"],
            "il_ann_p50_pct": st["il_ann_pct"]["p50"],
            "rebalance_cost_p50_usd": st["rebalance_cost_usd"]["mean"],
            "time_in_range_p50_pct": st["time_in_range_pct"]["p50"],
            "rebalances_mean": st["rebalances"]["mean"],
        })

    return {
        "selected": selected,
        "tradeoff": tradeoff,
        "method": {
            "kind": "block_bootstrap",
            "block_len_days": block_len,
            "n_paths": n_paths,
            "horizon_days": horizon_days,
            "seed": seed,
            "note": ("Reamostragem em blocos dos retornos/fees/funding diários "
                     "REAIS da janela (sem hipótese gaussiana). Cada caminho "
                     "re-simulado pela engine completa com custos, ordem mínima "
                     "e margem. Percentis da distribuição empírica."),
        },
    }


def regime_summary(
    series: list[dict],
    capital: float,
    range_width: float,
    costs: CostParams,
    hedge_ratio: float,
    fee_haircut: float,
    model: str,
    model_params: Optional[dict],
    horizon_days: int,
    seed: int = 42,
    n_paths: int = 100,
) -> Optional[dict]:
    """Números-chave (p50) de uma janela — versão barata pra tabela de regimes."""
    try:
        paths = block_bootstrap_paths(series, horizon_days, n_paths, seed=seed)
    except ValueError:
        return None
    st = _stats_from_results(
        _simulate_paths(paths, capital, range_width, costs, hedge_ratio,
                        fee_haircut, model, model_params),
        capital, horizon_days, round(range_width * 100, 2))
    return {
        "net_return_ann_p50_pct": st["net_return_ann_pct"]["p50"],
        "time_in_range_p50_pct": st["time_in_range_pct"]["p50"],
        "prob_exit_horizon_pct": st["prob_exit_horizon_pct"],
    }
