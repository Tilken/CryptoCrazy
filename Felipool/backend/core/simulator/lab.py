"""Strategy Lab — bateria de testes de LP+hedge sobre a engine validada.

Responde empiricamente: EXISTE hedge ratio / range onde LP+hedge tem edge,
e esse edge sobrevive a regime diferente e a correção por multiple testing?

Eixos varridos:
- range simétrico (±2,5% a ±50%)
- range assimétrico: grade independente (down × up) + heurístico de estrutura
- hedge ratio 0%..100% (o eixo novo — antes só se testava 0 ou 100)

Camadas de honestidade (nesta ordem, porque cada uma pode matar a anterior):
1. Matriz na janela real → qual config ganhou.
2. Bootstrap em blocos → o ganho sobrevive a outros caminhos plausíveis?
   (banda de incerteza no ótimo, não um número único)
3. Segmentos de regime → o ótimo muda entre alta/baixa/lateral?
4. DSR + PBO → o "melhor de N" é informação ou sorte de amostragem?

Nada aqui recomenda nada. A saída inclui os casos em que o resultado é
frágil, e o motivo.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Any, Optional

import numpy as np

from core.simulator.asym_range import AsymRange, asym_grid, compute_asym_range
from core.simulator.dynamic_hedge import (
    PARAM_VARIANTS, DynamicHedgeConfig, build_hedge_schedule, schedule_summary,
)
from core.simulator.engine import (
    CostParams, SimResult, fee_concentration_multiplier, run_carry, run_lp_hedge,
)
from core.simulator.metrics import (
    curve_returns, deflated_sharpe, max_drawdown_pct, moments, pbo_cscv,
    sharpe, summarize_curve,
)
from core.simulator.lvr import fees_vs_lvr
from core.simulator.range_stats import block_bootstrap_paths
from core.simulator.regimes import segment_series

DEFAULT_WIDTHS_PCT = (2.5, 5.0, 7.5, 10.0, 15.0, 20.0, 30.0, 50.0)
DEFAULT_HEDGE_RATIOS = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)
DEFAULT_ASYM_SIDES = (0.05, 0.10, 0.20, 0.35)
MIN_DAYS_FOR_LAB = 120
LOW_SAMPLE_DAYS = 240


@dataclass
class LabConfig:
    capital_usd: float = 1000.0
    costs: CostParams = field(default_factory=CostParams)
    fee_haircut: float = 1.0
    model: str = "univ3"
    model_params: Optional[dict] = None
    widths_pct: tuple = DEFAULT_WIDTHS_PCT
    hedge_ratios: tuple = DEFAULT_HEDGE_RATIOS
    asym_sides: tuple = DEFAULT_ASYM_SIDES
    include_asym: bool = True
    n_paths: int = 150
    horizon_days: int = 180
    block_len: int = 10
    seed: int = 42
    segment_days: int = 90
    # Meia-largura presumida do LP médio do pool (o apyBase do DeFiLlama é o
    # rendimento DESSE LP). None desliga o ajuste e todo range captura o
    # apyBase cheio — o que enviesa toda varredura de range para o mais largo.
    concentration_ref: Optional[float] = 0.175
    # Hedge dinâmico: dias de aquecimento dos sinais (EMA/Hurst) antes do
    # backtest começar. Só entram como histórico — não viram resultado.
    dynamic_warmup_days: int = 120
    include_dynamic: bool = True


@dataclass
class RangeSpec:
    key: str
    kind: str            # "sym" | "asym_grid" | "asym_heuristic"
    down: float
    up: float
    label: str

    @property
    def width_pct(self) -> float:
        return (self.down + self.up) * 100.0

    @property
    def skew(self) -> float:
        return self.up / self.down if self.down > 0 else 1.0

    def to_dict(self) -> dict:
        return {"key": self.key, "kind": self.kind,
                "down_pct": round(self.down * 100, 2), "up_pct": round(self.up * 100, 2),
                "width_pct": round(self.width_pct, 2), "skew": round(self.skew, 3),
                "label": self.label}


def build_range_specs(series: list[dict], cfg: LabConfig) -> tuple[list[RangeSpec], Optional[AsymRange]]:
    specs = [RangeSpec(key=f"sym_{w:g}", kind="sym", down=w / 100.0, up=w / 100.0,
                       label=f"±{w:g}%") for w in cfg.widths_pct]
    heuristic: Optional[AsymRange] = None
    if cfg.include_asym:
        for d, u in asym_grid(cfg.asym_sides):
            if abs(d - u) < 1e-9:
                continue  # já coberto pela varredura simétrica
            specs.append(RangeSpec(key=f"asym_{d:g}_{u:g}", kind="asym_grid",
                                   down=d, up=u,
                                   label=f"−{d*100:g}% / +{u*100:g}%"))
        heuristic = compute_asym_range(series)
        specs.append(RangeSpec(key="asym_heuristic", kind="asym_heuristic",
                               down=heuristic.down, up=heuristic.up,
                               label=(f"estrutura: −{heuristic.down*100:.1f}% / "
                                      f"+{heuristic.up*100:.1f}%")))
    return specs, heuristic


def _cell_metrics(r: SimResult, capital: float) -> dict:
    s = summarize_curve(r.equity_curve)
    days = max(r.days, 1)
    return {
        "net_return_pct": r.net_return_pct,
        "annualized_pct": r.annualized_pct,
        "sharpe": s["sharpe"],
        "sortino": s["sortino"],
        "max_dd_pct": s["max_dd_pct"],
        "vol_ann_pct": s["vol_ann_pct"],
        "time_in_range_pct": round(r.days_in_range / days * 100, 1),
        "lp_fees_ann_pct": round(r.lp_fees_usd / capital * (365 / days) * 100, 2),
        "funding_ann_pct": round(r.funding_usd / capital * (365 / days) * 100, 2),
        "il_gamma_ann_pct": round(r.il_gamma_usd / capital * (365 / days) * 100, 2),
        "costs_ann_pct": round(
            (r.perp_fees_usd + r.rebalance_costs_usd + r.gas_usd + r.entry_costs_usd)
            / capital * (365 / days) * 100, 2),
        "n_rebalances": r.n_rebalances,
        "n_skipped_min_order": r.n_skipped_min_order,
        "liquidated": r.liquidated,
    }


def run_matrix(series: list[dict], specs: list[RangeSpec],
               cfg: LabConfig) -> tuple[list[dict], np.ndarray]:
    """Roda (range × hedge_ratio) na janela real.

    Devolve as células e a matriz de retornos diários (T × N) alinhada nas
    MESMAS datas — é ela que alimenta o PBO.
    """
    cells, curves = [], []
    for spec in specs:
        for h in cfg.hedge_ratios:
            r = run_lp_hedge(cfg.capital_usd, spec.down, series, cfg.costs, h,
                             cfg.fee_haircut, model=cfg.model,
                             model_params=cfg.model_params,
                             bounds=(spec.down, spec.up),
                             concentration_ref=cfg.concentration_ref)
            cells.append({"range": spec.to_dict(), "range_key": spec.key,
                          "hedge_ratio": round(h, 2), **_cell_metrics(r, cfg.capital_usd)})
            curves.append(curve_returns(r.equity_curve))

    if curves:
        min_len = min(c.size for c in curves)
        returns_matrix = np.column_stack([c[-min_len:] for c in curves]) if min_len > 0 \
            else np.zeros((0, len(curves)))
    else:
        returns_matrix = np.zeros((0, 0))
    return cells, returns_matrix


def hedge_curve_on_window(series: list[dict], spec: RangeSpec, cfg: LabConfig) -> list[dict]:
    """Curva hedge_ratio × (retorno, Sharpe) na janela real, para UM range."""
    out = []
    for h in cfg.hedge_ratios:
        r = run_lp_hedge(cfg.capital_usd, spec.down, series, cfg.costs, h,
                         cfg.fee_haircut, model=cfg.model, model_params=cfg.model_params,
                         bounds=(spec.down, spec.up),
                         concentration_ref=cfg.concentration_ref)
        out.append({"hedge_ratio": round(h, 2), **_cell_metrics(r, cfg.capital_usd)})
    return out


def hedge_curve_bootstrap(series: list[dict], spec: RangeSpec, cfg: LabConfig) -> dict:
    """Banda de incerteza da curva de hedge via block bootstrap.

    Os MESMOS caminhos são usados em todos os hedge ratios (common random
    numbers) — a comparação entre ratios não é poluída por ruído amostral.
    Também devolve a DISTRIBUIÇÃO do ratio ótimo por caminho: é ela que diz
    se "o ótimo é 40%" tem significado ou é ruído.
    """
    try:
        paths = block_bootstrap_paths(series, cfg.horizon_days, cfg.n_paths,
                                      cfg.block_len, cfg.seed)
    except ValueError as e:
        return {"available": False, "reason": str(e), "points": []}

    n_h = len(cfg.hedge_ratios)
    ret = np.zeros((len(paths), n_h))
    shp = np.zeros((len(paths), n_h))
    for i, path in enumerate(paths):
        for j, h in enumerate(cfg.hedge_ratios):
            r = run_lp_hedge(cfg.capital_usd, spec.down, path, cfg.costs, h,
                             cfg.fee_haircut, model=cfg.model,
                             model_params=cfg.model_params,
                             bounds=(spec.down, spec.up),
                             concentration_ref=cfg.concentration_ref)
            ret[i, j] = r.annualized_pct
            shp[i, j] = sharpe(curve_returns(r.equity_curve))

    points = []
    for j, h in enumerate(cfg.hedge_ratios):
        rp = np.percentile(ret[:, j], [10, 50, 90])
        sp = np.percentile(shp[:, j], [10, 50, 90])
        points.append({
            "hedge_ratio": round(h, 2),
            "return_ann_pct": {"p10": round(float(rp[0]), 2), "p50": round(float(rp[1]), 2),
                               "p90": round(float(rp[2]), 2)},
            "sharpe": {"p10": round(float(sp[0]), 3), "p50": round(float(sp[1]), 3),
                       "p90": round(float(sp[2]), 3)},
            "prob_positive_pct": round(float((ret[:, j] > 0).mean() * 100), 1),
        })

    best_by_sharpe = np.asarray(cfg.hedge_ratios)[np.argmax(shp, axis=1)]
    best_by_return = np.asarray(cfg.hedge_ratios)[np.argmax(ret, axis=1)]
    bs = np.percentile(best_by_sharpe, [10, 50, 90])

    # Quanto o "ótimo" ganha da mediana dos outros ratios? Se for ~0, escolher
    # ratio é irrelevante — informação mais útil que o argmax sozinho.
    med_sharpe = np.median(shp, axis=0)
    j_best = int(np.argmax(med_sharpe))
    spread = float(med_sharpe.max() - med_sharpe.min())

    return {
        "available": True,
        "points": points,
        "optimal_hedge_ratio": {
            "by_sharpe_p50": round(float(bs[1]), 2),
            "by_sharpe_band_p10_p90": [round(float(bs[0]), 2), round(float(bs[2]), 2)],
            "by_return_p50": round(float(np.percentile(best_by_return, 50)), 2),
            "argmax_of_median_sharpe": round(float(cfg.hedge_ratios[j_best]), 2),
            "sharpe_spread_across_ratios": round(spread, 3),
            "stability_note": (
                "banda p10–p90 do ótimo cobre quase todo o eixo — a escolha do "
                "ratio é ruído neste range/janela"
                if (bs[2] - bs[0]) >= 0.6 else
                "banda p10–p90 do ótimo é estreita — a escolha do ratio tem sinal"),
        },
        "n_paths": len(paths),
        "horizon_days": cfg.horizon_days,
    }


def scenario_percentiles(series: list[dict], spec: RangeSpec, hedge_ratio: float,
                         cfg: LabConfig) -> dict:
    """Cenários pessimista/realista/otimista = percentis dos caminhos reamostrados.

    Não são hipóteses arbitrárias de preço: cada cenário é um caminho REAL
    reamostrado, e reportamos o movimento do ativo que o acompanha.
    """
    try:
        paths = block_bootstrap_paths(series, cfg.horizon_days, cfg.n_paths,
                                      cfg.block_len, cfg.seed)
    except ValueError as e:
        return {"available": False, "reason": str(e)}

    rows = []
    for path in paths:
        r = run_lp_hedge(cfg.capital_usd, spec.down, path, cfg.costs, hedge_ratio,
                         cfg.fee_haircut, model=cfg.model, model_params=cfg.model_params,
                         bounds=(spec.down, spec.up),
                         concentration_ref=cfg.concentration_ref)
        move = (path[-1]["close"] / path[0]["close"] - 1) * 100
        rows.append({"result": r, "asset_move_pct": move})

    rows.sort(key=lambda x: x["result"].annualized_pct)
    n = len(rows)
    picks = {"pessimista": rows[int(0.10 * (n - 1))],
             "realista": rows[int(0.50 * (n - 1))],
             "otimista": rows[int(0.90 * (n - 1))]}

    out = {}
    for name, item in picks.items():
        r, cap = item["result"], cfg.capital_usd
        days = max(r.days, 1)
        out[name] = {
            "asset_move_pct": round(item["asset_move_pct"], 1),
            "annualized_pct": r.annualized_pct,
            "net_return_pct": r.net_return_pct,
            "max_dd_pct": round(max_drawdown_pct(r.equity_curve), 2),
            "time_in_range_pct": round(r.days_in_range / days * 100, 1),
            "lp_fees_usd": r.lp_fees_usd, "funding_usd": r.funding_usd,
            "il_gamma_usd": r.il_gamma_usd,
            "costs_usd": round(r.perp_fees_usd + r.rebalance_costs_usd
                               + r.gas_usd + r.entry_costs_usd, 2),
            "n_rebalances": r.n_rebalances, "liquidated": r.liquidated,
        }
    all_ann = [x["result"].annualized_pct for x in rows]
    out["available"] = True
    out["prob_positive_pct"] = round(float(np.mean(np.asarray(all_ann) > 0) * 100), 1)
    out["method"] = (f"{n} caminhos de {cfg.horizon_days}d por block bootstrap "
                     f"(blocos de {cfg.block_len}d) dos retornos/fees/funding reais; "
                     f"cenário = percentil 10/50/90 do RESULTADO da estratégia.")
    return out


def regime_analysis(series: list[dict], spec: RangeSpec, cfg: LabConfig) -> dict:
    """Mesmo teste em cada segmento de regime — o ótimo muda de regime?"""
    segments = segment_series(series, cfg.segment_days)
    if not segments:
        return {"available": False, "reason": "série curta demais para segmentar",
                "segments": [], "by_regime": {}}

    seg_out = []
    for seg in segments:
        curve = hedge_curve_on_window(seg["rows"], spec, cfg)
        best_sh = max(curve, key=lambda c: c["sharpe"])
        best_ret = max(curve, key=lambda c: c["annualized_pct"])
        naked = next(c for c in curve if c["hedge_ratio"] == 0.0)
        full = next(c for c in curve if c["hedge_ratio"] == 1.0)
        seg_out.append({
            **{k: v for k, v in seg.items() if k != "rows"},
            "best_hedge_ratio_by_sharpe": best_sh["hedge_ratio"],
            "best_sharpe": best_sh["sharpe"],
            "best_hedge_ratio_by_return": best_ret["hedge_ratio"],
            "best_return_ann_pct": best_ret["annualized_pct"],
            "naked_ann_pct": naked["annualized_pct"], "naked_sharpe": naked["sharpe"],
            "full_hedge_ann_pct": full["annualized_pct"], "full_hedge_sharpe": full["sharpe"],
            "partial_beats_both": bool(
                best_ret["annualized_pct"] > naked["annualized_pct"]
                and best_ret["annualized_pct"] > full["annualized_pct"]
                and 0.0 < best_ret["hedge_ratio"] < 1.0),
            "curve": curve,
        })

    by_regime: dict[str, Any] = {}
    for label in ("bull", "bear", "range"):
        rows = [s for s in seg_out if s["regime"] == label]
        if not rows:
            continue
        by_regime[label] = {
            "n_segments": len(rows),
            "median_best_hedge_ratio": round(float(np.median(
                [r["best_hedge_ratio_by_sharpe"] for r in rows])), 2),
            "best_hedge_ratios": [r["best_hedge_ratio_by_sharpe"] for r in rows],
            "median_naked_ann_pct": round(float(np.median(
                [r["naked_ann_pct"] for r in rows])), 2),
            "median_full_hedge_ann_pct": round(float(np.median(
                [r["full_hedge_ann_pct"] for r in rows])), 2),
            "median_best_ann_pct": round(float(np.median(
                [r["best_return_ann_pct"] for r in rows])), 2),
            "n_partial_beats_both": sum(1 for r in rows if r["partial_beats_both"]),
        }

    ratios = [s["best_hedge_ratio_by_sharpe"] for s in seg_out]
    consistent = len(set(ratios)) <= max(2, len(ratios) // 3)
    return {
        "available": True,
        "segments": seg_out,
        "by_regime": by_regime,
        "optimum_is_regime_stable": consistent,
        "note": ("O ratio ótimo é parecido entre os segmentos."
                 if consistent else
                 "O ratio ótimo MUDA por segmento — o 'ótimo' da janela cheia é "
                 "um artefato da mistura de regimes, não um parâmetro estável."),
    }


def run_dynamic(series: list[dict], spec: RangeSpec, cfg: LabConfig,
                dyn_cfg: Optional[DynamicHedgeConfig] = None,
                warmup: Optional[list[dict]] = None) -> tuple[SimResult, list[float], list]:
    """LP + hedge dinâmico. `warmup` = dias ANTES da janela, só para os sinais.

    Sem warmup, as EMAs/Hurst ficam indefinidas no começo e a estratégia
    passaria os primeiros meses travada no estado inicial — o que não é a
    estratégia, é falta de dado.
    """
    warm = warmup or []
    schedule, readings = build_hedge_schedule(warm + series, dyn_cfg, start_idx=len(warm))
    r = run_lp_hedge(cfg.capital_usd, spec.down, series, cfg.costs, 0.0,
                     cfg.fee_haircut, model=cfg.model, model_params=cfg.model_params,
                     bounds=(spec.down, spec.up),
                     concentration_ref=cfg.concentration_ref,
                     hedge_schedule=schedule)
    return r, schedule, readings


def dynamic_bootstrap(series: list[dict], spec: RangeSpec, cfg: LabConfig,
                      dyn_cfg: Optional[DynamicHedgeConfig] = None) -> dict:
    """Bootstrap do dinâmico vs estáticos nos MESMOS caminhos.

    Cada caminho é gerado com warmup + horizonte: o warmup alimenta os
    sinais e é descartado do resultado, então dinâmico e estáticos são
    medidos exatamente no mesmo trecho de preço.
    """
    warm = cfg.dynamic_warmup_days
    try:
        paths = block_bootstrap_paths(series, warm + cfg.horizon_days, cfg.n_paths,
                                      cfg.block_len, cfg.seed)
    except ValueError as e:
        return {"available": False, "reason": str(e)}

    dyn_ret, dyn_sh = [], []
    static_ret = {h: [] for h in (0.0, 0.5, 1.0)}
    for path in paths:
        warm_rows, test_rows = path[:warm], path[warm:]
        r, _, _ = run_dynamic(test_rows, spec, cfg, dyn_cfg, warmup=warm_rows)
        dyn_ret.append(r.annualized_pct)
        dyn_sh.append(sharpe(curve_returns(r.equity_curve)))
        for h in static_ret:
            rs = run_lp_hedge(cfg.capital_usd, spec.down, test_rows, cfg.costs, h,
                              cfg.fee_haircut, model=cfg.model,
                              model_params=cfg.model_params,
                              bounds=(spec.down, spec.up),
                              concentration_ref=cfg.concentration_ref)
            static_ret[h].append(rs.annualized_pct)

    def _band(v: list[float]) -> dict:
        a = np.asarray(v, dtype=float)
        p = np.percentile(a, [10, 50, 90])
        return {"p10": round(float(p[0]), 2), "p50": round(float(p[1]), 2),
                "p90": round(float(p[2]), 2),
                "prob_positive_pct": round(float((a > 0).mean() * 100), 1)}

    d = np.asarray(dyn_ret, dtype=float)
    return {
        "available": True,
        "n_paths": len(paths),
        "horizon_days": cfg.horizon_days,
        "warmup_days": warm,
        "dynamic": {**_band(dyn_ret),
                    "sharpe_p50": round(float(np.median(dyn_sh)), 3)},
        "static": {f"{int(h*100)}%": _band(v) for h, v in static_ret.items()},
        "beats_naked_pct": round(
            float((d > np.asarray(static_ret[0.0])).mean() * 100), 1),
        "beats_full_pct": round(
            float((d > np.asarray(static_ret[1.0])).mean() * 100), 1),
    }


def dynamic_by_regime(series: list[dict], spec: RangeSpec, cfg: LabConfig,
                      dyn_cfg: Optional[DynamicHedgeConfig] = None) -> dict:
    """Dinâmico vs estáticos em cada segmento de regime.

    O warmup de cada segmento vem dos dias imediatamente anteriores da
    própria série — nada de futuro entra.
    """
    segments = segment_series(series, cfg.segment_days)
    if not segments:
        return {"available": False, "reason": "série curta demais para segmentar",
                "segments": []}

    out = []
    pos = 0
    for seg in segments:
        n = len(seg["rows"])
        start = pos
        pos += n
        warm_start = max(0, start - cfg.dynamic_warmup_days)
        warmup = series[warm_start:start]
        r, schedule, readings = run_dynamic(seg["rows"], spec, cfg, dyn_cfg, warmup)
        naked = run_lp_hedge(cfg.capital_usd, spec.down, seg["rows"], cfg.costs, 0.0,
                             cfg.fee_haircut, model=cfg.model,
                             model_params=cfg.model_params, bounds=(spec.down, spec.up),
                             concentration_ref=cfg.concentration_ref)
        full = run_lp_hedge(cfg.capital_usd, spec.down, seg["rows"], cfg.costs, 1.0,
                            cfg.fee_haircut, model=cfg.model,
                            model_params=cfg.model_params, bounds=(spec.down, spec.up),
                            concentration_ref=cfg.concentration_ref)
        m = _cell_metrics(r, cfg.capital_usd)
        out.append({
            **{k: v for k, v in seg.items() if k != "rows"},
            "dynamic": m,
            "naked_ann_pct": naked.annualized_pct,
            "full_hedge_ann_pct": full.annualized_pct,
            "dynamic_beats_naked": r.annualized_pct > naked.annualized_pct,
            "dynamic_beats_full": r.annualized_pct > full.annualized_pct,
            "dynamic_beats_both": (r.annualized_pct > naked.annualized_pct
                                   and r.annualized_pct > full.annualized_pct),
            "schedule": schedule_summary(schedule, readings),
        })

    by_regime: dict[str, Any] = {}
    for label in ("bull", "bear", "range"):
        rows = [s for s in out if s["regime"] == label]
        if not rows:
            continue
        by_regime[label] = {
            "n_segments": len(rows),
            "median_dynamic_ann_pct": round(float(np.median(
                [r["dynamic"]["annualized_pct"] for r in rows])), 2),
            "median_naked_ann_pct": round(float(np.median(
                [r["naked_ann_pct"] for r in rows])), 2),
            "median_full_ann_pct": round(float(np.median(
                [r["full_hedge_ann_pct"] for r in rows])), 2),
            "n_positive": sum(1 for r in rows if r["dynamic"]["annualized_pct"] > 0),
            "n_beats_both": sum(1 for r in rows if r["dynamic_beats_both"]),
        }

    n_pos = sum(1 for s in out if s["dynamic"]["annualized_pct"] > 0)
    regimes_positive = sum(1 for v in by_regime.values()
                           if v["median_dynamic_ann_pct"] > 0)
    return {
        "available": True,
        "segments": out,
        "by_regime": by_regime,
        "n_segments_positive": n_pos,
        "n_segments": len(out),
        "n_regimes_positive": regimes_positive,
        "n_regimes": len(by_regime),
        "positive_in_multiple_regimes": regimes_positive >= 2,
    }


def dynamic_variant_sweep(series: list[dict], spec: RangeSpec, cfg: LabConfig,
                          warmup: Optional[list[dict]] = None) -> dict:
    """Roda as variantes de parâmetro e mede overfitting DA PRÓPRIA escolha.

    As variantes NÃO existem para escolher a melhor — existem para medir,
    via PBO e via dispersão, se o resultado do dinâmico depende de acertar
    o parâmetro. O default é sempre o porte mecânico, nunca o vencedor.
    """
    rows, curves = [], []
    for name, patch in PARAM_VARIANTS.items():
        dyn_cfg = DynamicHedgeConfig(**patch)
        r, schedule, readings = run_dynamic(series, spec, cfg, dyn_cfg, warmup)
        rows.append({
            "variant": name,
            "is_default": name == next(iter(PARAM_VARIANTS)),
            "params": patch or "porte mecânico (sem alteração)",
            **_cell_metrics(r, cfg.capital_usd),
            "schedule": schedule_summary(schedule, readings),
        })
        curves.append(curve_returns(r.equity_curve))

    min_len = min((c.size for c in curves), default=0)
    matrix = (np.column_stack([c[-min_len:] for c in curves])
              if min_len > 0 else np.zeros((0, 0)))
    pbo = pbo_cscv(matrix) if matrix.size else {"pbo": None, "note": "sem matriz"}

    rets = [r["annualized_pct"] for r in rows]
    default_row = next(r for r in rows if r["is_default"])
    best_row = max(rows, key=lambda r: r["annualized_pct"])
    return {
        "variants": rows,
        "pbo_across_variants": pbo,
        "default_ann_pct": default_row["annualized_pct"],
        "best_variant": best_row["variant"],
        "best_ann_pct": best_row["annualized_pct"],
        "spread_pp": round(max(rets) - min(rets), 2),
        "default_is_best": default_row["variant"] == best_row["variant"],
        "n_variants_positive": sum(1 for v in rets if v > 0),
        "n_variants": len(rets),
        "tuning_sensitivity_note": (
            f"Entre a pior e a melhor variante há {max(rets) - min(rets):.1f} p.p. "
            f"de retorno anual. O default (porte mecânico) rende "
            f"{default_row['annualized_pct']:.2f}% e a melhor variante "
            f"({best_row['variant']}) rende {best_row['annualized_pct']:.2f}% — "
            "se a diferença for grande, o resultado do dinâmico é uma escolha "
            "de parâmetro, não uma propriedade da estratégia."),
    }


def dynamic_analysis(series: list[dict], spec: RangeSpec, cfg: LabConfig,
                     warmup: Optional[list[dict]] = None,
                     static_curve: Optional[list[dict]] = None) -> dict:
    """Bateria completa do hedge dinâmico, pela mesma régua dos estáticos."""
    dyn_cfg = DynamicHedgeConfig()
    r, schedule, readings = run_dynamic(series, spec, cfg, dyn_cfg, warmup)
    metrics = _cell_metrics(r, cfg.capital_usd)

    naked = run_lp_hedge(cfg.capital_usd, spec.down, series, cfg.costs, 0.0,
                         cfg.fee_haircut, model=cfg.model,
                         model_params=cfg.model_params, bounds=(spec.down, spec.up),
                         concentration_ref=cfg.concentration_ref)
    full = run_lp_hedge(cfg.capital_usd, spec.down, series, cfg.costs, 1.0,
                        cfg.fee_haircut, model=cfg.model,
                        model_params=cfg.model_params, bounds=(spec.down, spec.up),
                        concentration_ref=cfg.concentration_ref)
    best_static = max(static_curve, key=lambda c: c["annualized_pct"]) \
        if static_curve else None

    boot = dynamic_bootstrap(series, spec, cfg, dyn_cfg)
    regimes = dynamic_by_regime(series, spec, cfg, dyn_cfg)
    variants = dynamic_variant_sweep(series, spec, cfg, warmup)

    # DSR do dinâmico: n_trials = variantes testadas (a busca que realmente fiz).
    rets = curve_returns(r.equity_curve)
    sr_daily = metrics["sharpe"] / math.sqrt(365.0)
    var_sr = [v["sharpe"] / math.sqrt(365.0) for v in variants["variants"]]
    sr_std = float(np.std(var_sr, ddof=1)) if len(var_sr) > 1 else 0.0
    skew, kurt = moments(rets)
    dsr = deflated_sharpe(sr_daily, int(rets.size), skew, kurt,
                          len(variants["variants"]), sr_std)

    warnings: list[str] = []
    if not regimes.get("positive_in_multiple_regimes", False):
        warnings.append(
            "O dinâmico NÃO é positivo na mediana de pelo menos 2 regimes — "
            "não há evidência de que a leitura de regime funcione fora de um caso.")
    if dsr.get("dsr") is not None and dsr["dsr"] < 0.95:
        warnings.append(
            f"DSR do dinâmico {dsr['dsr']:.3f} < 0.95: não se distingue do melhor "
            f"de {len(variants['variants'])} variantes por sorte.")
    pbo_v = variants["pbo_across_variants"].get("pbo")
    if pbo_v is not None and pbo_v > 0.5:
        warnings.append(
            f"PBO entre variantes {pbo_v:.2f} > 0.5: escolher os parâmetros do "
            "dinâmico in-sample não generaliza.")
    if variants["spread_pp"] > abs(metrics["annualized_pct"]):
        warnings.append(
            f"A dispersão entre variantes ({variants['spread_pp']:.1f} p.p.) é maior "
            f"que o próprio retorno ({metrics['annualized_pct']:.2f}%) — o resultado "
            "é dominado pela escolha de parâmetro.")
    if boot.get("available") and boot["dynamic"]["prob_positive_pct"] < 55:
        warnings.append(
            f"No bootstrap o dinâmico é positivo em apenas "
            f"{boot['dynamic']['prob_positive_pct']:.0f}% dos caminhos.")

    return {
        "available": True,
        "config": dyn_cfg.to_dict(),
        "window": metrics,
        "schedule": schedule_summary(schedule, readings),
        "readings_sample": [
            {"date": x.date, "state": x.state.value, "score": x.score,
             "confidence": x.confidence, "hedge_ratio": x.hedge_ratio,
             "changed": x.changed, "reason": x.reason}
            for x in readings if x.changed
        ][:40],
        "comparison": {
            "dynamic_ann_pct": metrics["annualized_pct"],
            "naked_ann_pct": naked.annualized_pct,
            "full_hedge_ann_pct": full.annualized_pct,
            "best_static_ann_pct": best_static["annualized_pct"] if best_static else None,
            "best_static_hedge_ratio": best_static["hedge_ratio"] if best_static else None,
            "beats_naked": metrics["annualized_pct"] > naked.annualized_pct,
            "beats_full": metrics["annualized_pct"] > full.annualized_pct,
            "beats_best_static": (best_static is not None
                                  and metrics["annualized_pct"] > best_static["annualized_pct"]),
        },
        "bootstrap": boot,
        "regimes": regimes,
        "variants": variants,
        "dsr": dsr,
        "warnings": warnings,
    }


def robustness(cells: list[dict], returns_matrix: np.ndarray,
               best_cell: dict, series_len: int) -> dict:
    """DSR do vencedor + PBO da matriz inteira."""
    sr_daily_all = np.asarray([c["sharpe"] for c in cells], dtype=float) / math.sqrt(365.0)
    sr_std = float(np.std(sr_daily_all, ddof=1)) if sr_daily_all.size > 1 else 0.0
    best_sr_daily = best_cell["sharpe"] / math.sqrt(365.0)

    col = next((i for i, c in enumerate(cells)
                if c["range_key"] == best_cell["range_key"]
                and c["hedge_ratio"] == best_cell["hedge_ratio"]), 0)
    if returns_matrix.size and col < returns_matrix.shape[1]:
        best_returns = returns_matrix[:, col]
        skew, kurt = moments(best_returns)
        n_obs = int(best_returns.size)
    else:
        skew = kurt = 0.0
        n_obs = series_len

    dsr = deflated_sharpe(best_sr_daily, n_obs, skew, kurt, len(cells), sr_std)
    pbo = pbo_cscv(returns_matrix) if returns_matrix.size else {
        "pbo": None, "note": "sem matriz de retornos"}

    verdict_bits = []
    if dsr.get("dsr") is not None:
        verdict_bits.append(
            f"DSR {dsr['dsr']:.3f} — {'sobrevive' if dsr['dsr'] > 0.95 else 'NÃO sobrevive'} "
            f"à correção por {len(cells)} configs testadas")
    if pbo.get("pbo") is not None:
        verdict_bits.append(
            f"PBO {pbo['pbo']:.2f} — {'seleção sem informação OOS' if pbo['pbo'] > 0.5 else 'seleção com sinal OOS'}")

    return {
        "dsr": dsr, "pbo": pbo,
        "n_trials": len(cells),
        "sharpe_std_across_trials_ann": round(sr_std * math.sqrt(365.0), 3),
        "verdict": " · ".join(verdict_bits) if verdict_bits else "inconclusivo",
    }


def _pick_best(cells: list[dict], by: str = "sharpe") -> dict:
    valid = [c for c in cells if not c["liquidated"]] or cells
    return max(valid, key=lambda c: c[by])


def run_lab(series: list[dict], cfg: LabConfig,
            selected_range_key: Optional[str] = None,
            warmup: Optional[list[dict]] = None) -> dict:
    """Bateria completa para uma janela. Ver docstring do módulo.

    `warmup`: dias imediatamente anteriores à janela, usados só para
    alimentar os sinais do hedge dinâmico (EMA/Hurst precisam de histórico).
    """
    if len(series) < MIN_DAYS_FOR_LAB:
        raise ValueError(f"janela curta demais para o lab ({len(series)}d, "
                         f"mínimo {MIN_DAYS_FOR_LAB}d)")

    specs, heuristic = build_range_specs(series, cfg)
    cells, returns_matrix = run_matrix(series, specs, cfg)

    best_sharpe_cell = _pick_best(cells, "sharpe")
    best_return_cell = _pick_best(cells, "annualized_pct")

    focus_key = selected_range_key or best_sharpe_cell["range_key"]
    focus = next((s for s in specs if s.key == focus_key), specs[0])

    window_curve = hedge_curve_on_window(series, focus, cfg)
    naked = next(c for c in window_curve if c["hedge_ratio"] == 0.0)
    full = next(c for c in window_curve if c["hedge_ratio"] == 1.0)
    partial_pool = [c for c in window_curve if 0.0 < c["hedge_ratio"] < 1.0]
    best_partial = max(partial_pool, key=lambda c: c["sharpe"]) if partial_pool else full

    carry = run_carry(cfg.capital_usd, series, cfg.costs)
    carry_metrics = {"annualized_pct": carry.annualized_pct,
                     **summarize_curve(carry.equity_curve)}

    boot = hedge_curve_bootstrap(series, focus, cfg)
    scen = scenario_percentiles(series, focus, best_partial["hedge_ratio"], cfg)
    reg = regime_analysis(series, focus, cfg)
    rob = robustness(cells, returns_matrix, best_sharpe_cell, len(series))

    dynamic = None
    if cfg.include_dynamic:
        try:
            dynamic = dynamic_analysis(series, focus, cfg, warmup, window_curve)
        except Exception as e:  # o dinâmico nunca deve derrubar o resto do lab
            dynamic = {"available": False, "reason": f"{type(e).__name__}: {e}"}

    # Sensibilidade à premissa de concentração: o mesmo ranking SEM o ajuste.
    # Se o range vencedor muda, a conclusão depende de um parâmetro que o
    # apyBase não observa — e isso precisa aparecer, não ficar no rodapé.
    fee_model = {
        "concentration_ref_half_width": cfg.concentration_ref,
        "multipliers": [
            {"range": s.to_dict(),
             "fee_multiplier": round(
                 fee_concentration_multiplier(s.down, s.up, cfg.concentration_ref), 3)
             if cfg.concentration_ref else 1.0}
            for s in specs
        ],
        "note": (
            "O apyBase do DeFiLlama é o rendimento do LP MÉDIO do pool, que já "
            f"está concentrado. Assumimos esse LP médio em ±{(cfg.concentration_ref or 0)*100:.1f}% "
            "e escalamos as fees pela concentração relativa de cada range. "
            "Sem esse ajuste a varredura premiaria sempre o range mais largo."
            if cfg.concentration_ref else
            "SEM ajuste de concentração: todo range captura o apyBase cheio — "
            "a varredura de range fica enviesada para o mais largo."),
    }
    if cfg.concentration_ref:
        cfg_off = replace(cfg, concentration_ref=None)
        cells_off, _ = run_matrix(series, specs, cfg_off)
        best_off = _pick_best(cells_off, "sharpe")
        fee_model["without_adjustment"] = {
            "best_range": best_off["range"]["label"],
            "best_hedge_ratio": best_off["hedge_ratio"],
            "annualized_pct": best_off["annualized_pct"],
        }
        fee_model["ranking_is_assumption_sensitive"] = (
            best_off["range_key"] != best_sharpe_cell["range_key"])

    # Fees vs LVR: o custo ESTRUTURAL que o hedge não remove. τ por largura
    # sai do próprio motor (tempo em range não depende do hedge ratio).
    tau_by_width = {}
    for c in cells:
        if c["range"]["kind"] == "sym":
            tau_by_width.setdefault(c["range"]["width_pct"] / 2.0,
                                    c["time_in_range_pct"] / 100.0)
    lvr = fees_vs_lvr(series,
                      concentration_ref=cfg.concentration_ref or 0.175,
                      widths_pct=tuple(cfg.widths_pct),
                      time_in_range=tau_by_width)

    # superfície só com os simétricos (eixo legível no heatmap)
    surface = [c for c in cells if c["range"]["kind"] == "sym"]
    asym_cells = [c for c in cells if c["range"]["kind"] != "sym"]
    best_asym = _pick_best(asym_cells, "sharpe") if asym_cells else None
    best_sym = _pick_best(surface, "sharpe") if surface else None

    warnings = []
    if len(series) < LOW_SAMPLE_DAYS:
        warnings.append(
            f"Amostra curta ({len(series)}d): bandas largas e regime pouco "
            f"diversificado — trate os números como indicativos.")
    if rob["dsr"].get("dsr") is not None and rob["dsr"]["dsr"] < 0.95:
        warnings.append(
            "DSR < 0.95: o melhor config NÃO se distingue do que se esperaria "
            "do melhor de N tentativas aleatórias.")
    if rob["pbo"].get("pbo") is not None and rob["pbo"]["pbo"] > 0.5:
        warnings.append(
            "PBO > 0.5: o config vencedor in-sample cai abaixo da mediana "
            "out-of-sample na maioria das partições — seleção sem informação.")
    if not reg.get("optimum_is_regime_stable", True):
        warnings.append("O hedge ratio ótimo muda entre regimes.")
    if best_partial["annualized_pct"] <= max(naked["annualized_pct"],
                                             full["annualized_pct"]):
        warnings.append("Nenhum hedge parcial bate LP nua E full hedge nesta janela.")
    if best_sharpe_cell["sharpe"] > 4.0:
        warnings.append(
            f"Sharpe de {best_sharpe_cell['sharpe']:.1f} é artefato do MODELO, não "
            "edge: as fees entram como pingo diário determinístico e o IL é medido "
            "em closes diários, então a perna hedgeada fica quase sem variância. "
            "Use as bandas do bootstrap (p10/p90) como medida de risco, não o Sharpe.")
    if fee_model.get("ranking_is_assumption_sensitive"):
        warnings.append(
            "O range vencedor MUDA se a premissa de concentração do pool mudar — "
            "a escolha de range depende de um parâmetro não observável no apyBase.")
    if dynamic and dynamic.get("available"):
        warnings.extend(dynamic["warnings"])
    if not lvr["profitable_by_construction"]:
        warnings.append(
            f"LVR > fees: neste pool o LP médio ganha {lvr['fee_apr_pct']:.1f}% de fee "
            f"e sangra {lvr['lvr_at_ref_pct']:.1f}% de LVR (net "
            f"{lvr['net_at_ref_pct']:+.1f}%). É perda ESTRUTURAL — hedge não remove, "
            "porque não é exposição direcional.")

    return {
        "window_days": len(series),
        "n_configs_tested": len(cells),
        "range_specs": [s.to_dict() for s in specs],
        "asym_heuristic": heuristic.to_dict() if heuristic else None,
        "focus_range": focus.to_dict(),
        "matrix": cells,
        "surface_symmetric": surface,
        "best": {
            "by_sharpe": best_sharpe_cell,
            "by_return": best_return_cell,
            "best_symmetric": best_sym,
            "best_asymmetric": best_asym,
            "asymmetric_beats_symmetric": bool(
                best_asym and best_sym and best_asym["sharpe"] > best_sym["sharpe"]),
        },
        "hedge_curve": {"window": window_curve, "bootstrap": boot},
        "comparison": {
            "lp_naked": naked,
            "lp_partial_hedge": best_partial,
            "lp_full_hedge": full,
            "cash_and_carry": carry_metrics,
            "lp_dynamic_hedge": (dynamic.get("window")
                                 if dynamic and dynamic.get("available") else None),
            "partial_beats_naked": best_partial["annualized_pct"] > naked["annualized_pct"],
            "partial_beats_full": best_partial["annualized_pct"] > full["annualized_pct"],
            "partial_beats_carry": best_partial["annualized_pct"] > carry.annualized_pct,
        },
        "dynamic_hedge": dynamic,
        "scenarios": scen,
        "regimes": reg,
        "robustness": rob,
        "fee_model": fee_model,
        "lvr": lvr,
        "warnings": warnings,
    }
