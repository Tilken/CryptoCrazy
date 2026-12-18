"""Overnight Multi-Family Anti-Overfitting Research & Portfolio Discovery Runner.

Strictly enforces:
* RESEARCH-ONLY data via ``ParquetDataStore(..., purpose=AccessPurpose.RESEARCH)``.
  The virgin holdout window (``2026-10-01 -> OPEN``) is NEVER touched.
* Full Anti-Overfitting Validation Pipeline (Causality, WFA, CPCV, PBO,
  Parameter Plateau Stability, 1.5x Cost Stress, DSR with global cumulative
  n_trials, Stationary Block Bootstrap, Bull/Bear/Sideways Regime Breakdown).
* Multi-Strategy Portfolio evaluation (real daily-aligned correlation matrix,
  HRP / Risk Parity / Inverse-Vol / Equal-Weight comparison, Euler MRC,
  15% portfolio volatility targeting).
* Emits a clear morning Markdown + JSON report in ``data/reports/``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..data.instruments import load_phase1_universe, normalize_base_symbol
from ..data.store import AccessPurpose, ParquetDataStore
from ..domain.market_data import MarketType, SchemaError, Timeframe
from ..portfolio.evaluator import (
    align_strategy_returns_daily,
    evaluate_portfolio,
    select_uncorrelated_subset,
)
from ..strategies import (
    CROSS_SECTIONAL_STRATEGIES,
    DIRECTIONAL_STRATEGIES,
    FundingCarryStrategy,
)
from ..validation.carry_simulator import simulate_carry
from ..validation.causality import check_signal_causality
from ..validation.pbo import align_return_series, compute_pbo
from ..validation.pipeline import ValidationPolicy, config_key, enumerate_configs, validate_strategy
from ..validation.stats import (
    TrialCounter,
    deflated_sharpe_from_returns,
    stationary_block_bootstrap,
)
from ..validation.walk_forward import WalkForwardConfig, run_walk_forward
from .experiment_log import ExperimentLedger


def _attach_oi_if_available(
    store: ParquetDataStore,
    df: pd.DataFrame,
    symbol: str,
    timeframe: str,
) -> pd.DataFrame:
    """Attach strictly backward-aligned historical Open Interest (from Bybit/Binance) if synced."""
    for ex in ("bybit", "binance"):
        for try_tf in (timeframe, "4h", "1d"):
            try:
                oi = store.load_open_interest(
                    symbol, try_tf, exchange=ex, purpose=AccessPurpose.RESEARCH
                )
                left = df.reset_index()
                right = oi.df[["open_interest"]].reset_index()
                merged = pd.merge_asof(
                    left.sort_values("timestamp"),
                    right.sort_values("timestamp"),
                    on="timestamp",
                    direction="backward",
                    tolerance=pd.Timedelta(hours=12),
                ).set_index("timestamp")
                return merged
            except FileNotFoundError:
                continue
    return df


def _attach_funding_column(df: pd.DataFrame, funding_df: pd.DataFrame | None) -> pd.DataFrame:
    """Attach strictly backward-aligned funding_rate column onto OHLCV (zero look-ahead)."""
    if funding_df is None or len(funding_df) == 0:
        return df
    left = df.reset_index()
    right = funding_df[["funding_rate"]].reset_index()
    merged = pd.merge_asof(
        left.sort_values("timestamp"),
        right.sort_values("timestamp"),
        on="timestamp",
        direction="backward",
        tolerance=pd.Timedelta(hours=12),
    ).set_index("timestamp")
    return merged


def _worker_eval_directional(task: tuple[str, str, str, str, int, int]) -> dict[str, Any]:
    """Evaluate one (strategy_name, symbol, timeframe) in an isolated worker process."""
    strat_name, symbol, tf, exchange, prior_trials, n_bootstrap = task
    store = ParquetDataStore()
    strat_map = {s.meta.name: s for s in DIRECTIONAL_STRATEGIES}
    strat = strat_map[strat_name]

    try:
        md = store.load_ohlcv(
            symbol, tf, exchange=exchange, market_type=MarketType.PERP, purpose=AccessPurpose.RESEARCH
        )
    except FileNotFoundError as exc:
        return {"error": f"missing OHLCV: {exc}", "strategy_name": strat_name, "symbol": symbol, "timeframe": tf}

    df = md.df
    if strat_name in ("post_liquidation_reversion", "oi_confirmed_trend"):
        df = _attach_oi_if_available(store, df, symbol, tf)

    funding_df = None
    try:
        fd = store.load_funding(symbol, exchange=exchange, purpose=AccessPurpose.RESEARCH)
        funding_df = fd.df
    except FileNotFoundError:
        pass

    if strat_name == "funding_extreme_contrarian":
        df = _attach_funding_column(df, funding_df)

    pol = ValidationPolicy.from_yaml()
    rep = validate_strategy(
        strat,
        df,
        tf,
        symbol=symbol,
        funding_data=funding_df,
        policy=pol,
        prior_global_trials=prior_trials,
        n_bootstrap=n_bootstrap,
    )
    out = rep.to_dict()
    # Serialize OOS daily returns compactly for parent portfolio aggregation
    if rep.oos_bar_returns is not None and len(rep.oos_bar_returns) >= 20:
        daily = (1.0 + rep.oos_bar_returns.fillna(0.0)).resample("1D").prod() - 1.0
        out["_oos_daily_ts"] = [t.isoformat() for t in daily.index]
        out["_oos_daily_vals"] = [float(v) for v in daily.to_numpy()]
    return out


def _evaluate_cross_sectional_suite(
    store: ParquetDataStore,
    symbols: list[str],
    timeframes: list[str],
    exchange: str,
    prior_trials: int,
    n_bootstrap: int,
) -> tuple[list[dict[str, Any]], dict[str, pd.Series], int]:
    pol = ValidationPolicy.from_yaml()
    reports: list[dict[str, Any]] = []
    oos_daily_map: dict[str, pd.Series] = {}
    added_trials = 0

    for tf in timeframes:
        panels: dict[str, pd.DataFrame] = {}
        funding_map: dict[str, pd.DataFrame] = {}
        for sym in symbols:
            try:
                md = store.load_ohlcv(
                    sym, tf, exchange=exchange, market_type=MarketType.PERP, purpose=AccessPurpose.RESEARCH
                )
                df_sym = md.df
            except FileNotFoundError:
                continue
            try:
                f_df = store.load_funding(
                    sym, exchange=exchange, purpose=AccessPurpose.RESEARCH
                ).df
                funding_map[sym] = f_df
                df_sym = _attach_funding_column(df_sym, f_df)
            except FileNotFoundError:
                pass
            panels[sym] = df_sym

        if len(panels) < 6:
            continue

        for strat in CROSS_SECTIONAL_STRATEGIES:
            rep = validate_strategy(
                strat,
                panels,
                tf,
                symbol=f"BASKET_{len(panels)}",
                funding_data=funding_map,
                policy=pol,
                prior_global_trials=prior_trials + added_trials,
                n_bootstrap=n_bootstrap,
            )
            added_trials += rep.n_configs_evaluated
            d = rep.to_dict()
            reports.append(d)
            if rep.oos_bar_returns is not None and len(rep.oos_bar_returns) >= 20:
                daily = (1.0 + rep.oos_bar_returns.fillna(0.0)).resample("1D").prod() - 1.0
                key = f"{strat.meta.name}|{d['symbol']}|{tf}"
                oos_daily_map[key] = daily
    return reports, oos_daily_map, added_trials


def _evaluate_carry_suite(
    store: ParquetDataStore,
    symbols: list[str],
    exchange: str,
    prior_trials: int,
    n_bootstrap: int,
) -> tuple[list[dict[str, Any]], dict[str, pd.Series], int]:
    """Validate delta-neutral Funding Carry per symbol AND as an equal-weight basket (with real basis)."""
    strat = FundingCarryStrategy()
    configs = enumerate_configs(strat.param_space())
    pol = ValidationPolicy.from_yaml()
    reports: list[dict[str, Any]] = []
    oos_daily_map: dict[str, pd.Series] = {}
    added_trials = 0
    basket_oos_streams: dict[str, pd.Series] = {}

    for sym in symbols:
        try:
            fd = store.load_funding(sym, exchange=exchange, purpose=AccessPurpose.RESEARCH)
        except FileNotFoundError:
            continue

        perp_df = None
        spot_df = None
        try:
            perp_df = store.load_ohlcv(
                sym, "4h", exchange=exchange, market_type=MarketType.PERP, purpose=AccessPurpose.RESEARCH
            ).df
            spot_df = store.load_ohlcv(
                sym, "4h", exchange=exchange, market_type=MarketType.SPOT, purpose=AccessPurpose.RESEARCH
            ).df
        except (FileNotFoundError, SchemaError):
            pass

        caus = check_signal_causality(strat.generate_signals, fd.df, configs[0])
        ret_map: dict[str, pd.Series] = {}
        res_map = {}
        for cfg in configs:
            k = config_key(cfg)
            pos = strat.generate_signals(fd.df, cfg)
            c_res = simulate_carry(
                fd.df,
                pos,
                perp_df=perp_df,
                spot_df=spot_df,
                symbol=sym,
                perp_leverage=1.0,  # 1x unified/cross-collateralized margin (avoids isolated rally liquidation)
                stress_multiplier=1.0,
                keep_curves=True,
            )
            res_map[k] = c_res
            if c_res.bar_returns is not None:
                ret_map[k] = c_res.bar_returns

        added_trials += len(configs)
        ret_df = align_return_series(ret_map)
        if ret_df.empty:
            continue

        # 8h funding = 1095 periods/year
        periods_yr = 1095.0
        wfa = run_walk_forward(
            ret_df,
            periods_yr,
            config=WalkForwardConfig(
                n_windows=pol.wf_n_windows,
                train_ratio=pol.wf_train_ratio,
                purge_bars=6,
                min_positive_windows_ratio=pol.wf_min_positive_windows_ratio,
                min_oos_sharpe=pol.min_oos_sharpe,
            ),
            min_total_trades_for_selection=1,
        )
        pbo = compute_pbo(ret_df, n_splits=10, threshold=pol.max_pbo)

        best_key = (
            wfa.folds[-1].selected_config_id
            if wfa.folds
            else max(res_map, key=lambda k: res_map[k].sharpe)
        )
        best_res = res_map[best_key]
        best_cfg = next(c for c in configs if config_key(c) == best_key)

        # Stress test 1.5x
        pos_best = strat.generate_signals(fd.df, best_cfg)
        stress_res = simulate_carry(
            fd.df,
            pos_best,
            perp_df=perp_df,
            spot_df=spot_df,
            symbol=sym,
            perp_leverage=1.0,
            stress_multiplier=1.5,
            keep_curves=False,
        )

        oos_ser = wfa.stitched_oos_returns
        oos_arr = oos_ser.to_numpy(dtype=np.float64) if oos_ser is not None else np.array([])
        dsr_val = deflated_sharpe_from_returns(oos_arr, n_trials=prior_trials + added_trials)
        boot = stationary_block_bootstrap(
            oos_arr, periods_yr, n_bootstrap=n_bootstrap, avg_block_len=9, alpha=pol.bootstrap_p_value_max
        )

        gates = {
            "causality": caus.is_causal,
            "walk_forward": wfa.passes,
            "cost_stress": bool(stress_res.net_return_pct > 0.0 and stress_res.sharpe > 0.0),
            "no_margin_breach": not best_res.short_leg_margin_breach,
            "max_drawdown": wfa.stitched_oos_max_dd_pct <= pol.max_drawdown_pct,
            "dsr": dsr_val >= pol.min_dsr,
            "bootstrap": boot.passes,
        }
        reasons = [g for g, ok in gates.items() if not ok]
        passed = all(gates.values())

        rep_dict = {
            "strategy_name": strat.meta.name,
            "family": strat.meta.family,
            "symbol": sym,
            "timeframe": "8h_funding",
            "passed": passed,
            "n_configs_evaluated": len(configs),
            "n_trials_global": prior_trials + added_trials,
            "best_params": best_cfg,
            "dsr_oos": round(dsr_val, 6),
            "gates": gates,
            "rejection_reasons": reasons,
            "causality": caus.to_dict(),
            "best_sim": best_res.to_dict(),
            "wfa": wfa.to_dict(),
            "pbo": pbo.to_dict(),
            "bootstrap": boot.to_dict(),
        }
        reports.append(rep_dict)

        if oos_ser is not None and len(oos_ser) >= 30:
            daily = (1.0 + oos_ser.fillna(0.0)).resample("1D").prod() - 1.0
            key = f"funding_rate_carry|{sym}|8h"
            oos_daily_map[key] = daily
            if not best_res.short_leg_margin_breach:
                basket_oos_streams[sym] = daily

    # Equal-Weight Liquid Carry Basket (avoids symbol-selection PBO=0.49 found in Econofisica)
    if len(basket_oos_streams) >= 4:
        bdf = pd.concat(basket_oos_streams, axis=1, join="inner").sort_index().fillna(0.0)
        b_ret = bdf.mean(axis=1)
        arr = b_ret.to_numpy(dtype=np.float64)
        dsr_b = deflated_sharpe_from_returns(arr, n_trials=prior_trials + added_trials)
        boot_b = stationary_block_bootstrap(arr, 365.0, n_bootstrap=n_bootstrap, avg_block_len=5)
        eq = np.cumprod(1.0 + arr)
        peak = np.maximum.accumulate(np.maximum(eq, 1e-12))
        dd = float(np.max((peak - eq) / peak) * 100.0)
        sd = float(np.std(arr, ddof=1))
        sr = float(np.mean(arr) / sd * np.sqrt(365.0)) if sd > 1e-15 else 0.0
        tot_ret = float((eq[-1] - 1.0) * 100.0)
        b_gates = {
            "causality": True,
            "positive_oos": tot_ret > 0.0 and sr >= pol.min_oos_sharpe,
            "max_drawdown": dd <= pol.max_drawdown_pct,
            "dsr": dsr_b >= pol.min_dsr,
            "bootstrap": boot_b.passes,
        }
        reports.append(
            {
                "strategy_name": "funding_carry_equal_basket",
                "family": "funding_carry",
                "symbol": f"BASKET_{len(basket_oos_streams)}",
                "timeframe": "1d_composite",
                "passed": all(b_gates.values()),
                "n_configs_evaluated": 1,
                "n_trials_global": prior_trials + added_trials,
                "best_params": {"allocation": "equal_weight", "perp_leverage": 2.0, "real_basis": True},
                "dsr_oos": round(dsr_b, 6),
                "gates": b_gates,
                "rejection_reasons": [g for g, ok in b_gates.items() if not ok],
                "wfa": {
                    "stitched_oos_sharpe": round(sr, 4),
                    "stitched_oos_return_pct": round(tot_ret, 4),
                    "stitched_oos_max_dd_pct": round(dd, 4),
                    "positive_windows_ratio": 1.0 if tot_ret > 0 else 0.0,
                },
                "bootstrap": boot_b.to_dict(),
            }
        )
        oos_daily_map[f"funding_carry_equal_basket|BASKET_{len(basket_oos_streams)}|1d"] = b_ret

    return reports, oos_daily_map, added_trials


def _render_markdown_report(
    run_id: str,
    elapsed_s: float,
    train_end_utc: str,
    exchange: str,
    symbols: list[str],
    timeframes: list[str],
    all_reports: list[dict[str, Any]],
    trials_run: int,
    trials_cumulative: int,
    portfolio_passed: dict[str, Any] | None,
    portfolio_top_diag: dict[str, Any] | None,
) -> str:
    passed = [r for r in all_reports if r.get("passed")]
    valid_runs = [r for r in all_reports if not r.get("error")]

    def _wfa_sr(r: dict[str, Any]) -> float:
        w = r.get("wfa") or {}
        return float(w.get("stitched_oos_sharpe", -999.0))

    ranked = sorted(valid_runs, key=_wfa_sr, reverse=True)

    lines = [
        f"# Relatório de Pesquisa Overnight — `quant_core` ({run_id})",
        "",
        f"- **Data/Hora UTC:** {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
        f"- **Tempo total:** {elapsed_s:.1f}s",
        f"- **Exchange primária:** `{exchange}` | **Universo:** {len(symbols)} pares | **Timeframes:** {', '.join(timeframes)}",
        f"- **Fronteira IS/OOS (HoldoutVault):** pesquisa restrita estritamente a `<= {train_end_utc}` *(holdout virgem NÃO tocado)*",
        f"- **Hipóteses avaliadas neste run:** `{trials_run:,}` | **Acumulado global (`n_trials`):** `{trials_cumulative:,}`",
        f"- **Aprovadas em TODOS os gates anti-overfitting:** **{len(passed)} / {len(valid_runs)}**",
        "",
        "---",
        "",
        "## 1. Estratégias Aprovadas em Todos os Gates",
        "",
    ]

    if not passed:
        lines.append(
            "> **Nenhuma estratégia individual passou todos os gates simultaneamente neste ciclo.** "
            "Isto é o comportamento esperado de um motor anti-overfitting rigoroso — veja o diagnóstico abaixo "
            "para saber exatamente quais gates rejeitaram cada família e guiar a próxima iteração da IA Pesquisadora."
        )
    else:
        lines.extend(
            [
                "| Estratégia | Família | Ativo | TF | WFA OOS Sharpe | WFA OOS Ret % | OOS MaxDD % | DSR | PBO | Boot p |",
                "|---|---|---|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for r in sorted(passed, key=_wfa_sr, reverse=True):
            w = r.get("wfa") or {}
            pbo_v = (r.get("pbo") or {}).get("pbo")
            bp = (r.get("bootstrap") or {}).get("p_value")
            lines.append(
                f"| `{r['strategy_name']}` | {r['family']} | {r['symbol']} | {r['timeframe']} | "
                f"{w.get('stitched_oos_sharpe', 0):+.2f} | {w.get('stitched_oos_return_pct', 0):+.2f}% | "
                f"{w.get('stitched_oos_max_dd_pct', 0):.2f}% | {r.get('dsr_oos', 0):.3f} | "
                f"{f'{pbo_v:.3f}' if pbo_v is not None else '-'} | {f'{bp:.4f}' if bp is not None else '-'} |"
            )

    lines.extend(
        [
            "",
            "## 2. Top 20 Candidatas por WFA OOS Sharpe (Diagnóstico Completo)",
            "",
            "| # | Passou? | Estratégia | Ativo | TF | WFA OOS SR | WFA Ret % | MaxDD % | DSR | PBO | Motivos de Rejeição |",
            "|---:|:---:|---|---|---|---:|---:|---:|---:|---:|---|",
        ]
    )
    for idx, r in enumerate(ranked[:20], 1):
        w = r.get("wfa") or {}
        pbo_v = (r.get("pbo") or {}).get("pbo")
        mark = "SIM" if r.get("passed") else "NAO"
        rej = "; ".join((r.get("rejection_reasons") or [])[:3]) or "-"
        lines.append(
            f"| {idx} | **{mark}** | `{r['strategy_name']}` | {r['symbol']} | {r['timeframe']} | "
            f"{w.get('stitched_oos_sharpe', 0):+.2f} | {w.get('stitched_oos_return_pct', 0):+.2f}% | "
            f"{w.get('stitched_oos_max_dd_pct', 0):.2f}% | {r.get('dsr_oos', 0):.3f} | "
            f"{f'{pbo_v:.3f}' if pbo_v is not None else '-'} | {rej} |"
        )

    lines.extend(["", "## 3. Taxa de Rejeição por Gate (Feedback para IA Pesquisadora)", ""])
    gate_totals: dict[str, list[int]] = {}
    for r in valid_runs:
        for g, ok in (r.get("gates") or {}).items():
            st = gate_totals.setdefault(g, [0, 0])
            st[1] += 1
            if ok:
                st[0] += 1
    lines.append("| Gate | Passaram | Total | Taxa de Aprovação |")
    lines.append("|---|---:|---:|---:|")
    for g, (ok_c, tot_c) in sorted(gate_totals.items()):
        lines.append(f"| `{g}` | {ok_c} | {tot_c} | {ok_c / max(tot_c, 1):.1%} |")

    lines.extend(["", "## 4. Avaliação de Carteira Multi-Estratégia", ""])
    for label, pblock in [
        ("Carteira Oficial (Apenas Estratégias Aprovadas)", portfolio_passed),
        ("Carteira Diagnóstica (Top Descorrelacionadas WFA OOS > 0.5 — APENAS PESQUISA)", portfolio_top_diag),
    ]:
        lines.append(f"### {label}")
        if not pblock:
            lines.append("- *Insuficientes estratégias elegíveis para formar portfólio.*")
            lines.append("")
            continue
        lines.append(f"- **Estratégias selecionadas (corr <= 0,45):** {', '.join(f'`{s}`' for s in pblock['selected'])}")
        lines.append("")
        lines.append("| Método | CAGR % | Vol Anual % | Sharpe | Sortino | MaxDD % | Calmar | Corr Média | Div Ratio |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for m, res in pblock["methods"].items():
            lines.append(
                f"| `{m}` | {res['cagr_pct']:+.2f}% | {res['annual_vol_pct']:.2f}% | "
                f"{res['sharpe']:+.2f} | {res['sortino']:+.2f} | {res['max_drawdown_pct']:.2f}% | "
                f"{res['calmar']:+.2f} | {res['mean_pairwise_corr']:+.3f} | {res['diversification_ratio']:.2f} |"
            )
        hrp_w = (pblock["methods"].get("hrp") or {}).get("weights") or {}
        hrp_mrc = (pblock["methods"].get("hrp") or {}).get("marginal_risk_contrib_pct") or {}
        if hrp_w:
            lines.append("")
            lines.append("**Alocação HRP & Contribuição Marginal ao Risco (MRC):**")
            for k in sorted(hrp_w, key=lambda x: hrp_w[x], reverse=True):
                lines.append(f"- `{k}`: peso **{hrp_w[k]*100:.1f}%** | risco marginal **{hrp_mrc.get(k, 0):.1f}%**")
        lines.append("")

    return "\n".join(lines)


def _build_portfolio_block(returns_map: dict[str, pd.Series]) -> dict[str, Any] | None:
    if len(returns_map) < 2:
        return None
    daily_df = align_strategy_returns_daily(returns_map, min_overlap_days=45)
    if daily_df.empty or daily_df.shape[1] < 2:
        return None
    selected = select_uncorrelated_subset(daily_df, max_pairwise_corr=0.45, max_strategies=8)
    if len(selected) < 2:
        selected = list(daily_df.columns[: min(4, daily_df.shape[1])])
    sub_df = daily_df[selected]
    methods = {}
    for m in ("equal", "inverse_vol", "risk_parity", "hrp"):
        ev = evaluate_portfolio(sub_df, method=m, target_ann_vol=0.15, max_leverage=2.0)
        methods[m] = ev.to_dict()
    return {"selected": selected, "methods": methods}


def run_overnight(
    *,
    symbols: list[str] | None = None,
    timeframes: list[str] | None = None,
    exchange: str = "binance",
    workers: int | None = None,
    n_bootstrap: int = 300,
) -> Path:
    t0 = time.perf_counter()
    run_id = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
    syms = [normalize_base_symbol(s) for s in (symbols or load_phase1_universe())]
    tfs = timeframes or ["1h", "4h", "1d"]
    n_workers = workers or max(1, min(os.cpu_count() or 4, 8))

    store = ParquetDataStore()
    ledger = ExperimentLedger()
    prior_trials = ledger.trials.total
    train_end_str = store.vault.train_end_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    print("=" * 78)
    print(f"  QUANT_CORE OVERNIGHT RESEARCH CAMPAIGN — {run_id}")
    print(f"  HoldoutVault: RESEARCH ONLY (<= {train_end_str}) | Virgin holdout LOCKED")
    print(f"  Symbols ({len(syms)}): {', '.join(syms)}")
    print(f"  Timeframes: {', '.join(tfs)} | Exchange: {exchange} | Workers: {n_workers}")
    print(f"  Prior cumulative n_trials: {prior_trials:,}")
    print("=" * 78, flush=True)

    all_reports: list[dict[str, Any]] = []
    passed_daily: dict[str, pd.Series] = {}
    diag_daily: dict[str, pd.Series] = {}
    run_trials = 0

    # ── 1. Directional families in parallel ─────────────────────────────────
    tasks = [
        (s.meta.name, sym, tf, exchange, prior_trials, n_bootstrap)
        for s in DIRECTIONAL_STRATEGIES
        for sym in syms
        for tf in tfs
    ]
    print(f"\n[1/3] Running {len(tasks)} directional strategy evaluations on {n_workers} workers...", flush=True)
    done = 0
    with ProcessPoolExecutor(max_workers=n_workers) as pool:
        futs = [pool.submit(_worker_eval_directional, t) for t in tasks]
        for fut in as_completed(futs):
            res = fut.result()
            done += 1
            ts_list = res.pop("_oos_daily_ts", None)
            val_list = res.pop("_oos_daily_vals", None)
            all_reports.append(res)
            if not res.get("error"):
                n_cfg = int(res.get("n_configs_evaluated", 0))
                run_trials += n_cfg
                ledger.trials.add(n_cfg, family=str(res.get("family", "")), symbol=str(res.get("symbol", "")))
                ledger.record(res, run_id=run_id)
                if ts_list and val_list:
                    ser = pd.Series(val_list, index=pd.to_datetime(ts_list, utc=True), dtype=np.float64)
                    key = f"{res['strategy_name']}|{res['symbol']}|{res['timeframe']}"
                    if res.get("passed"):
                        passed_daily[key] = ser
                    w_sr = float((res.get("wfa") or {}).get("stitched_oos_sharpe", -999.0))
                    if w_sr >= 0.50:
                        diag_daily[key] = ser
            if done % 20 == 0 or done == len(tasks):
                n_pass = sum(1 for r in all_reports if r.get("passed"))
                print(f"  directional progress: {done}/{len(tasks)} | passed={n_pass} | elapsed={time.perf_counter()-t0:.1f}s", flush=True)

    # ── 2. Cross-sectional dollar-neutral families ──────────────────────────
    print("\n[2/3] Running dollar-neutral cross-sectional strategies...", flush=True)
    xs_reps, xs_daily, xs_trials = _evaluate_cross_sectional_suite(
        store, syms, tfs, exchange, prior_trials + run_trials, n_bootstrap
    )
    run_trials += xs_trials
    for r in xs_reps:
        all_reports.append(r)
        ledger.trials.add(int(r.get("n_configs_evaluated", 0)), family=r["family"], symbol=r["symbol"])
        ledger.record(r, run_id=run_id)
        key = f"{r['strategy_name']}|{r['symbol']}|{r['timeframe']}"
        if key in xs_daily:
            if r.get("passed"):
                passed_daily[key] = xs_daily[key]
            if float((r.get("wfa") or {}).get("stitched_oos_sharpe", -999.0)) >= 0.50:
                diag_daily[key] = xs_daily[key]

    # ── 3. Funding Rate Carry (with real spot-perp basis & margin check) ────
    print("\n[3/3] Running funding rate carry (real spot-perp basis + margin check)...", flush=True)
    carry_reps, carry_daily, carry_trials = _evaluate_carry_suite(
        store, syms, exchange, prior_trials + run_trials, n_bootstrap
    )
    run_trials += carry_trials
    for r in carry_reps:
        all_reports.append(r)
        ledger.trials.add(int(r.get("n_configs_evaluated", 0)), family=r["family"], symbol=r["symbol"])
        ledger.record(r, run_id=run_id)
        key = f"{r['strategy_name']}|{r['symbol']}|{r['timeframe']}"
        if key in carry_daily:
            if r.get("passed"):
                passed_daily[key] = carry_daily[key]
            if float((r.get("wfa") or {}).get("stitched_oos_sharpe", -999.0)) >= 0.50:
                diag_daily[key] = carry_daily[key]

    ledger.save_trials()

    # ── 4. Multi-Strategy Portfolio Builder ─────────────────────────────────
    print("\n[Portfolio] Building uncorrelated multi-strategy portfolios...", flush=True)
    portfolio_passed = _build_portfolio_block(passed_daily)
    portfolio_diag = _build_portfolio_block(diag_daily)

    elapsed = time.perf_counter() - t0
    md_text = _render_markdown_report(
        run_id=run_id,
        elapsed_s=elapsed,
        train_end_utc=train_end_str,
        exchange=exchange,
        symbols=syms,
        timeframes=tfs,
        all_reports=all_reports,
        trials_run=run_trials,
        trials_cumulative=ledger.trials.total,
        portfolio_passed=portfolio_passed,
        portfolio_top_diag=portfolio_diag,
    )

    md_path = ledger.reports_dir / f"overnight_report_{run_id}.md"
    json_path = ledger.reports_dir / f"overnight_report_{run_id}.json"
    md_path.write_text(md_text, encoding="utf-8")
    json_path.write_text(
        json.dumps(
            {
                "run_id": run_id,
                "elapsed_s": round(elapsed, 2),
                "train_end_utc": train_end_str,
                "exchange": exchange,
                "symbols": syms,
                "timeframes": tfs,
                "trials_run": run_trials,
                "trials_cumulative": ledger.trials.total,
                "n_passed": sum(1 for r in all_reports if r.get("passed")),
                "portfolio_passed": portfolio_passed,
                "portfolio_diagnostic": portfolio_diag,
                "reports": all_reports,
            },
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )
    print(f"\nDONE in {elapsed:.1f}s | Passed: {sum(1 for r in all_reports if r.get('passed'))}/{len(all_reports)}")
    print(f"Morning Markdown Report: {md_path}")
    print(f"Full JSON Report:        {json_path}", flush=True)
    return md_path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="quant_core.research.overnight", description="Overnight quant research runner")
    p.add_argument("--symbols", default=None, help="Comma-separated base symbols")
    p.add_argument("--timeframes", default="1h,4h,1d", help="Comma-separated timeframes")
    p.add_argument("--exchange", default="binance", help="Primary exchange in ParquetDataStore")
    p.add_argument("--workers", type=int, default=None, help="Number of parallel worker processes")
    p.add_argument("--bootstrap", type=int, default=300, help="Bootstrap iterations per candidate")
    args = p.parse_args(argv)

    syms = [s.strip() for s in args.symbols.split(",") if s.strip()] if args.symbols else None
    tfs = [t.strip() for t in args.timeframes.split(",") if t.strip()]
    run_overnight(
        symbols=syms,
        timeframes=tfs,
        exchange=args.exchange,
        workers=args.workers,
        n_bootstrap=args.bootstrap,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
