"""Rodada 5 Research Campaign: Ex-Ante Basket Vol-Targeting + 6-Year Daily PM Carry.

Strictly RESEARCH ONLY (<= 2026-09-30). Virgin holdout (2026-10-01 -> OPEN) remains LOCKED.
Ultra-lean trial budget (~28 total trials across 4 orthogonal hypotheses) to maximize
honest statistical power without relaxing any anti-overfitting gate.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd

from ..data.instruments import load_phase1_universe
from ..data.store import AccessPurpose, ParquetDataStore
from ..domain.costs import ExecutionLiquidity
from ..domain.market_data import MarketType, SchemaError
from ..reporting.dashboard import render_dashboard_html
from ..strategies.round5 import ROUND5_STRATEGIES
from ..validation.pipeline import ValidationPolicy, validate_strategy
from .experiment_log import ExperimentLedger
from .overnight import _attach_funding_column, _attach_oi_if_available
from .round2 import _build_portfolio_block_with_curves
from .round4 import _evaluate_carry_1d_pm_6y_basket


def run_round5(
    *,
    exchange: str = "binance",
    timeframes: list[str] | None = None,
    n_bootstrap: int = 500,
    min_history_days: int = 1900,
) -> tuple[Path, Path]:
    t0 = time.perf_counter()
    run_id = "round5_" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
    all_syms = load_phase1_universe()
    tfs = timeframes or ["1d"]

    store = ParquetDataStore()
    ledger = ExperimentLedger()
    pol = ValidationPolicy.from_yaml()
    train_end_str = store.vault.train_end_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    print("=" * 78)
    print("  QUANT_CORE RODADA 5 — EX-ANTE BASKET VOL-TARGETING + 6Y PM CARRY (1d MAKER)")
    print(f"  Run ID: {run_id} | Exchange: {exchange} | Timeframes: {', '.join(tfs)}")
    print(f"  HoldoutVault: RESEARCH ONLY (<= {train_end_str}) | Virgin holdout LOCKED")
    print("=" * 78, flush=True)

    funding_by_sym: dict[str, pd.DataFrame] = {}
    for sym in all_syms:
        try:
            funding_by_sym[sym] = store.load_funding(sym, exchange=exchange, purpose=AccessPurpose.RESEARCH).df
        except (FileNotFoundError, SchemaError):
            pass

    panels_by_tf: dict[str, dict[str, pd.DataFrame]] = {}
    selected_syms: list[str] = []
    for tf in tfs:
        pmap: dict[str, pd.DataFrame] = {}
        skipped: list[str] = []
        for sym in all_syms:
            try:
                df = store.load_ohlcv(sym, tf, exchange=exchange, market_type=MarketType.PERP, purpose=AccessPurpose.RESEARCH).df
                if tf == "1d" and len(df) < min_history_days:
                    skipped.append(f"{sym}({len(df)}d)")
                    continue
                df = _attach_oi_if_available(store, df, sym, tf)
                df = _attach_funding_column(df, funding_by_sym.get(sym))
                pmap[sym] = df
            except (FileNotFoundError, SchemaError):
                continue
        if pmap:
            common_idx = next(iter(pmap.values())).index
            for df_s in pmap.values():
                common_idx = common_idx.intersection(df_s.index)
            common_idx = common_idx.sort_values()
            pmap = {sym: df_s.loc[common_idx].copy() for sym, df_s in pmap.items()}
            print(
                f"  [Data] Loaded {len(pmap)} multi-cycle symbols for {tf} "
                f"({common_idx[0].strftime('%Y-%m-%d')} -> {common_idx[-1].strftime('%Y-%m-%d')}, "
                f"{len(common_idx)} bars); skipped newer: {', '.join(skipped) or 'none'}",
                flush=True,
            )
        panels_by_tf[tf] = pmap
        if tf == tfs[0]:
            selected_syms = sorted(pmap)

    reports: list[dict[str, Any]] = []
    passed_daily: dict[str, pd.Series] = {}
    diag_daily: dict[str, pd.Series] = {}
    round5_trials = 0

    for tf in tfs:
        panels = panels_by_tf[tf]
        for strat, liq_str in ROUND5_STRATEGIES:
            liq = ExecutionLiquidity.MAKER if liq_str == "maker" else ExecutionLiquidity.TAKER
            print(f"  [Eval] {strat.meta.name:28s} | {tf} ({liq_str})...", end=" ", flush=True)
            rep = validate_strategy(
                strat,
                panels,
                tf,
                symbol=f"BASKET_{len(panels)}",
                funding_data=funding_by_sym,
                liquidity=liq,
                policy=pol,
                prior_global_trials=round5_trials,
                n_bootstrap=n_bootstrap,
            )
            round5_trials += rep.n_configs_evaluated
            d = rep.to_dict()
            reports.append(d)
            ledger.trials.add(rep.n_configs_evaluated, family=strat.meta.family, symbol=d["symbol"])
            ledger.record(d, run_id=run_id)

            w = d.get("wfa") or {}
            mc = d.get("monte_carlo") or {}
            st = d.get("stability") or {}
            b = d.get("bootstrap") or {}
            tag = "PASS" if rep.passed else "FAIL"
            print(
                f"[{tag}] ({sum(d['gates'].values())}/{len(d['gates'])}) "
                f"WFA_SR={w.get('stitched_oos_sharpe', 0):+.2f} "
                f"Ret={w.get('stitched_oos_return_pct', 0):+.1f}% DD={w.get('stitched_oos_max_dd_pct', 0):.1f}% "
                f"PBO={(d.get('pbo') or {}).get('pbo', 1):.2f} DSR={d['dsr_oos']:.3f} "
                f"BootP={b.get('p_value', 1):.4f} Stab={st.get('retention_ratio', 0):.2f} "
                f"MC+={mc.get('prob_positive', 0):.0%}",
                flush=True,
            )

            if rep.oos_bar_returns is not None and len(rep.oos_bar_returns) >= 30:
                daily = (1.0 + rep.oos_bar_returns.fillna(0.0)).resample("1D").prod() - 1.0
                key = f"{strat.meta.name}|{tf}"
                if rep.passed:
                    passed_daily[key] = daily
                if float(w.get("stitched_oos_sharpe", -999.0)) >= 0.40:
                    diag_daily[key] = daily

    # Evaluate 6-Year Daily Portfolio-Margin Funding Carry Basket (already validated 9/9)
    carry_syms = selected_syms or all_syms
    print("  [Eval] funding_carry_pm_basket_1d_6y | 1d_pm...", end=" ", flush=True)
    carry_rep, carry_daily, carry_trials = _evaluate_carry_1d_pm_6y_basket(
        store, carry_syms, exchange, round5_trials, n_bootstrap
    )
    round5_trials += carry_trials
    reports.append(carry_rep)
    ledger.trials.add(carry_trials, family="funding_carry", symbol=carry_rep["symbol"])
    ledger.record(carry_rep, run_id=run_id)
    cw = carry_rep.get("wfa") or {}
    cmc = carry_rep.get("monte_carlo") or {}
    cb = carry_rep.get("bootstrap") or {}
    print(
        f"[{'PASS' if carry_rep['passed'] else 'FAIL'}] ({sum(carry_rep['gates'].values())}/{len(carry_rep['gates'])}) "
        f"WFA_SR={cw.get('stitched_oos_sharpe', 0):+.2f} "
        f"Ret={cw.get('stitched_oos_return_pct', 0):+.2f}% DD={cw.get('stitched_oos_max_dd_pct', 0):.2f}% "
        f"PBO={(carry_rep.get('pbo') or {}).get('pbo', 1):.2f} DSR={carry_rep['dsr_oos']:.3f} "
        f"BootP={cb.get('p_value', 1):.4f} MC+={cmc.get('prob_positive', 0):.0%}",
        flush=True,
    )
    if carry_daily is not None:
        key = "funding_carry_pm_basket_1d_6y|1d"
        if carry_rep["passed"]:
            passed_daily[key] = carry_daily
        if float(cw.get("stitched_oos_sharpe", -999.0)) >= 0.40:
            diag_daily[key] = carry_daily

    ledger.save_trials()

    port_passed = _build_portfolio_block_with_curves(passed_daily)
    port_diag = _build_portfolio_block_with_curves(diag_daily)

    elapsed = time.perf_counter() - t0
    payload = {
        "run_id": run_id,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "elapsed_s": round(elapsed, 2),
        "train_end_utc": train_end_str,
        "exchange": exchange,
        "symbols": carry_syms,
        "timeframes": tfs,
        "round2_trials": round5_trials,
        "cumulative_trials": ledger.trials.total,
        "n_passed": sum(1 for r in reports if r.get("passed")),
        "n_total": len(reports),
        "portfolio_passed": port_passed,
        "portfolio_diagnostic": port_diag,
        "reports": reports,
    }

    json_path = ledger.reports_dir / f"{run_id}.json"
    json_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")

    html_content = render_dashboard_html(payload)
    html_latest = ledger.reports_dir / "dashboard_latest.html"
    html_ver = ledger.reports_dir / f"dashboard_{run_id}.html"
    html_latest.write_text(html_content, encoding="utf-8")
    html_ver.write_text(html_content, encoding="utf-8")

    print(
        f"\nRODADA 5 COMPLETE in {elapsed:.1f}s | Passed: {payload['n_passed']}/{payload['n_total']} "
        f"| Round5 Trials: {round5_trials}"
    )
    print(f"JSON Report:           {json_path}")
    print(f"Interactive Dashboard: {html_latest}", flush=True)
    return json_path, html_latest


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="quant_core.research.round5", description="Run Rodada 5 (vol-targeted 6y 1d research)")
    p.add_argument("--exchange", default="binance")
    p.add_argument("--timeframes", default="1d")
    p.add_argument("--bootstrap", type=int, default=500)
    args = p.parse_args(argv)
    tfs = [x.strip() for x in args.timeframes.split(",") if x.strip()]
    run_round5(exchange=args.exchange, timeframes=tfs, n_bootstrap=args.bootstrap)
    return 0


if __name__ == "__main__":
    sys.exit(main())
