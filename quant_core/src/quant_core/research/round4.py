"""Rodada 4 Research Campaign: 6-Year Multi-Cycle Evaluation (2020-2026, 1d Maker + Daily PM Carry).

Key scientific upgrades from Rodada 3:
1. Expands Binance history from 3 years (~360d OOS) to **6 full years (~870d OOS)**
   covering the 2021 bull, 2022 bear market, 2023 sideways, 2024-2025 ETF bull, and 2026 chop.
2. Uses the 12 multi-cycle liquid pairs active before 2021-04 (avoiding inner-join
   truncation from 2022/2023 listings like OP/ARB/SUI).
3. Evaluates 5 parsimonious 1d Maker strategies (6-12 configs each) + Daily Portfolio-Margin
   Funding Carry Basket with real 1d Binance Spot-Perp basis (~60 total campaign trials).
4. Strictly RESEARCH ONLY (<= 2026-09-30); virgin holdout (2026-10-01 -> OPEN) remains LOCKED.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..data.instruments import load_phase1_universe
from ..data.store import AccessPurpose, ParquetDataStore
from ..domain.costs import ExecutionLiquidity
from ..domain.market_data import MarketType, SchemaError
from ..reporting.dashboard import render_dashboard_html
from ..strategies import FundingCarryStrategy
from ..strategies.round4 import ROUND4_STRATEGIES
from ..validation.carry_simulator import simulate_carry
from ..validation.causality import check_signal_causality
from ..validation.monte_carlo import run_monte_carlo
from ..validation.pbo import align_return_series, compute_pbo
from ..validation.pipeline import ValidationPolicy, config_key, validate_strategy
from ..validation.regimes import classify_regimes, compute_regime_breakdown
from ..validation.stats import deflated_sharpe_from_returns, stationary_block_bootstrap
from ..validation.walk_forward import WalkForwardConfig, run_walk_forward
from .experiment_log import ExperimentLedger
from .overnight import _attach_funding_column, _attach_oi_if_available
from .round2 import _build_portfolio_block_with_curves


def _evaluate_carry_1d_pm_6y_basket(
    store: ParquetDataStore,
    symbols: list[str],
    exchange: str,
    prior_trials: int,
    n_bootstrap: int,
) -> tuple[dict[str, Any], pd.Series | None, int]:
    """Evaluate 6-Year Daily Portfolio-Margin Funding Carry Basket with Real 1d Spot-Perp Basis."""
    strat = FundingCarryStrategy()
    # Lean 6-config grid (low DoF, wide plateau)
    configs = [
        {"lookback_periods": lb, "entry_threshold": et, "exit_threshold": 0.0, "allow_reverse": False}
        for lb in (3, 9, 21)
        for et in (0.0, 0.00003)
    ]
    pol = ValidationPolicy.from_yaml()

    loaded: dict[str, tuple[pd.DataFrame, pd.DataFrame | None, pd.DataFrame | None]] = {}
    for sym in symbols:
        try:
            fd = store.load_funding(sym, exchange=exchange, purpose=AccessPurpose.RESEARCH).df
        except (FileNotFoundError, SchemaError):
            continue
        p_df = s_df = None
        try:
            p_df = store.load_ohlcv(sym, "1d", exchange=exchange, market_type=MarketType.PERP, purpose=AccessPurpose.RESEARCH).df
            s_df = store.load_ohlcv(sym, "1d", exchange=exchange, market_type=MarketType.SPOT, purpose=AccessPurpose.RESEARCH).df
        except (FileNotFoundError, SchemaError):
            pass
        loaded[sym] = (fd, p_df, s_df)

    first_sym = "BTC" if "BTC" in loaded else sorted(loaded)[0]
    caus = check_signal_causality(strat.generate_signals, loaded[first_sym][0], configs[0])

    basket_daily_by_cfg: dict[str, pd.Series] = {}
    basis_used = 0
    margin_breach_any = False

    for cfg in configs:
        k = config_key(cfg)
        coin_daily: dict[str, pd.Series] = {}
        for sym, (f_df, p_df, s_df) in loaded.items():
            pos = strat.generate_signals(f_df, cfg)
            cr = simulate_carry(
                f_df,
                pos,
                perp_df=p_df,
                spot_df=s_df,
                symbol=sym,
                liquidity=ExecutionLiquidity.MAKER,
                margin_mode="portfolio_margin",
                stress_multiplier=1.0,
                keep_curves=True,
            )
            if cr.used_real_basis:
                basis_used += 1
            if cr.short_leg_margin_breach:
                margin_breach_any = True
            if cr.bar_returns is not None and len(cr.bar_returns) > 100:
                coin_daily[sym] = (1.0 + cr.bar_returns.fillna(0.0)).resample("1D").prod() - 1.0
        if coin_daily:
            bdf = pd.concat(coin_daily, axis=1, join="inner").sort_index().fillna(0.0)
            basket_daily_by_cfg[k] = bdf.mean(axis=1)

    ret_matrix = align_return_series(basket_daily_by_cfg)
    n_trials = prior_trials + len(configs)
    periods_yr = 365.0

    wfa = run_walk_forward(
        ret_matrix,
        periods_yr,
        config=WalkForwardConfig(
            n_windows=pol.wf_n_windows,
            train_ratio=pol.wf_train_ratio,
            purge_bars=3,
            min_positive_windows_ratio=pol.wf_min_positive_windows_ratio,
            min_oos_sharpe=pol.min_oos_sharpe,
        ),
        min_total_trades_for_selection=1,
    )
    pbo = compute_pbo(ret_matrix, n_splits=10, threshold=pol.max_pbo)
    best_key = wfa.folds[-1].selected_config_id if wfa.folds else list(basket_daily_by_cfg)[0]
    best_cfg = next(c for c in configs if config_key(c) == best_key)

    # Cost stress 1.0x / 1.5x / 2.0x (maker)
    stress_sr: dict[str, float] = {}
    stress_ret: dict[str, float] = {}
    for mult in (1.0, 1.5, 2.0):
        cd: dict[str, pd.Series] = {}
        for sym, (f_df, p_df, s_df) in loaded.items():
            pos = strat.generate_signals(f_df, best_cfg)
            cr = simulate_carry(
                f_df,
                pos,
                perp_df=p_df,
                spot_df=s_df,
                symbol=sym,
                liquidity=ExecutionLiquidity.MAKER,
                margin_mode="portfolio_margin",
                stress_multiplier=mult,
                keep_curves=True,
            )
            if cr.bar_returns is not None and len(cr.bar_returns) > 100:
                cd[sym] = (1.0 + cr.bar_returns.fillna(0.0)).resample("1D").prod() - 1.0
        b_s = pd.concat(cd, axis=1, join="inner").sort_index().fillna(0.0).mean(axis=1)
        arr_s = b_s.to_numpy(dtype=np.float64)
        sd_s = float(np.std(arr_s, ddof=1))
        stress_sr[f"{mult:.1f}x"] = round(float(np.mean(arr_s) / sd_s * np.sqrt(periods_yr)) if sd_s > 1e-15 else 0.0, 4)
        stress_ret[f"{mult:.1f}x"] = round(float((np.prod(1.0 + arr_s) - 1.0) * 100.0), 4)

    oos_daily = wfa.stitched_oos_returns
    oos_arr = oos_daily.to_numpy(dtype=np.float64) if oos_daily is not None else np.array([])
    dsr_val = deflated_sharpe_from_returns(oos_arr, n_trials=n_trials)
    boot = stationary_block_bootstrap(
        oos_arr, periods_yr, n_bootstrap=n_bootstrap, avg_block_len=10, alpha=pol.bootstrap_p_value_max
    )
    mc = run_monte_carlo(
        oos_arr,
        n_simulations=max(300, n_bootstrap),
        cost_jitter_std=0.0,
        skip_prob=0.05,
        min_prob_positive=0.75,
    )

    oos_reg: dict[str, dict[str, Any]] = {}
    if oos_daily is not None and "BTC" in loaded and loaded["BTC"][1] is not None:
        btc_1d = loaded["BTC"][1]["close"].dropna()
        reg_s = classify_regimes(btc_1d, "1d")
        oos_reg = {k: v.to_dict() for k, v in compute_regime_breakdown(oos_daily, reg_s, 365.0).items()}

    # Visual IS vs OOS curve
    full_daily = basket_daily_by_cfg[best_key]
    visual: dict[str, Any] = {}
    if oos_daily is not None and len(oos_daily) > 0:
        split_ts = oos_daily.index[0]
        is_d = full_daily[full_daily.index < split_ts]
        is_eq = np.cumprod(1.0 + is_d.to_numpy(dtype=np.float64))
        is_pk = np.maximum.accumulate(np.maximum(is_eq, 1e-12))
        is_dd = -((is_pk - is_eq) / is_pk) * 100.0
        anchor = float(is_eq[-1]) if is_eq.size > 0 else 1.0
        oos_eq = anchor * np.cumprod(1.0 + oos_arr)
        full_eq = np.concatenate([is_eq, oos_eq]) if is_eq.size > 0 else oos_eq
        full_pk = np.maximum.accumulate(np.maximum(full_eq, 1e-12))
        oos_dd = -((full_pk[len(is_eq) :] - oos_eq) / full_pk[len(is_eq) :]) * 100.0
        visual = {
            "split_date": split_ts.strftime("%Y-%m-%d"),
            "is_dates": [t.strftime("%Y-%m-%d") for t in is_d.index],
            "is_equity": [round(float(v), 5) for v in is_eq],
            "is_dd": [round(float(v), 3) for v in is_dd],
            "oos_dates": [t.strftime("%Y-%m-%d") for t in oos_daily.index],
            "oos_equity": [round(float(v), 5) for v in oos_eq],
            "oos_standalone_equity": [round(float(v), 5) for v in np.cumprod(1.0 + oos_arr)],
            "oos_dd": [round(float(v), 3) for v in oos_dd],
            "trades_total": len(loaded),
            "trades": [],
        }

    gates = {
        "causality": caus.is_causal,
        "walk_forward": wfa.passes,
        "cost_stress": bool(stress_ret.get("1.5x", 0.0) > 0.0 and stress_sr.get("1.5x", 0.0) > 0.0),
        "no_margin_breach": not margin_breach_any,
        "max_drawdown": wfa.stitched_oos_max_dd_pct <= pol.max_drawdown_pct,
        "pbo": pbo.passes,
        "dsr": dsr_val >= pol.min_dsr,
        "bootstrap": boot.passes,
        "monte_carlo": mc.passes,
    }
    rep = {
        "strategy_name": "funding_carry_pm_basket_1d_6y",
        "family": "funding_carry",
        "symbol": f"BASKET_{len(loaded)}",
        "timeframe": "1d_portfolio_margin",
        "passed": all(gates.values()),
        "n_configs_evaluated": len(configs),
        "n_trials_global": n_trials,
        "best_params": {
            **best_cfg,
            "liquidity": "maker",
            "margin_mode": "portfolio_margin",
            "real_basis_1d": basis_used > 0,
        },
        "dsr_oos": round(dsr_val, 6),
        "gates": gates,
        "rejection_reasons": [g for g, ok in gates.items() if not ok],
        "causality": caus.to_dict(),
        "best_sim": {
            "n_bars": len(ret_matrix),
            "n_trades": len(loaded),
            "total_return_pct": round(float((np.prod(1.0 + full_daily.to_numpy()) - 1.0) * 100.0), 4),
            "sharpe": stress_sr.get("1.0x", 0.0),
            "max_drawdown_pct": round(wfa.stitched_oos_max_dd_pct, 4),
            "used_real_basis": basis_used > 0,
        },
        "wfa": wfa.to_dict(),
        "pbo": pbo.to_dict(),
        "cost_stress": {
            "sharpe_by_multiplier": stress_sr,
            "return_pct_by_multiplier": stress_ret,
            "required_positive_at": 1.5,
            "passes": gates["cost_stress"],
        },
        "bootstrap": boot.to_dict(),
        "monte_carlo": mc.to_dict(),
        "oos_regime_metrics": oos_reg,
        "visual_payload": visual,
    }
    return rep, oos_daily, len(configs)


def run_round4(
    *,
    exchange: str = "binance",
    timeframes: list[str] | None = None,
    n_bootstrap: int = 500,
    min_history_days: int = 1900,
) -> tuple[Path, Path]:
    t0 = time.perf_counter()
    run_id = "round4_" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
    all_syms = load_phase1_universe()
    tfs = timeframes or ["1d"]

    store = ParquetDataStore()
    ledger = ExperimentLedger()
    pol = ValidationPolicy.from_yaml()
    train_end_str = store.vault.train_end_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    print("=" * 78)
    print("  QUANT_CORE RODADA 4 — 6-YEAR MULTI-CYCLE RESEARCH (2020-2026, 1d MAKER + PM CARRY)")
    print(f"  Run ID: {run_id} | Exchange: {exchange} | Timeframes: {', '.join(tfs)}")
    print(f"  HoldoutVault: RESEARCH ONLY (<= {train_end_str}) | Virgin holdout LOCKED")
    print("=" * 78, flush=True)

    funding_by_sym: dict[str, pd.DataFrame] = {}
    for sym in all_syms:
        try:
            funding_by_sym[sym] = store.load_funding(sym, exchange=exchange, purpose=AccessPurpose.RESEARCH).df
        except (FileNotFoundError, SchemaError):
            pass

    # Select multi-cycle coins with full >= min_history_days research coverage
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
        panels_by_tf[tf] = pmap
        if tf == tfs[0]:
            selected_syms = sorted(pmap)
        if pmap:
            common_start = common_idx[0].strftime("%Y-%m-%d")
            common_end = common_idx[-1].strftime("%Y-%m-%d")
            print(
                f"  [Data] Loaded {len(pmap)} multi-cycle symbols for {tf} "
                f"({common_start} -> {common_end}, {len(common_idx)} bars); skipped newer: {', '.join(skipped) or 'none'}",
                flush=True,
            )

    reports: list[dict[str, Any]] = []
    passed_daily: dict[str, pd.Series] = {}
    diag_daily: dict[str, pd.Series] = {}
    round4_trials = 0

    for tf in tfs:
        panels = panels_by_tf[tf]
        for strat, liq_str in ROUND4_STRATEGIES:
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
                prior_global_trials=round4_trials,
                n_bootstrap=n_bootstrap,
            )
            round4_trials += rep.n_configs_evaluated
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

    # Evaluate 6-Year Daily Portfolio-Margin Funding Carry Basket (real 1d spot-perp basis)
    carry_syms = selected_syms or all_syms
    print("  [Eval] funding_carry_pm_basket_1d_6y | 1d_pm...", end=" ", flush=True)
    carry_rep, carry_daily, carry_trials = _evaluate_carry_1d_pm_6y_basket(
        store, carry_syms, exchange, round4_trials, n_bootstrap
    )
    round4_trials += carry_trials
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
        "round2_trials": round4_trials,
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
        f"\nRODADA 4 COMPLETE in {elapsed:.1f}s | Passed: {payload['n_passed']}/{payload['n_total']} "
        f"| Round4 Trials: {round4_trials}"
    )
    print(f"JSON Report:           {json_path}")
    print(f"Interactive Dashboard: {html_latest}", flush=True)
    return json_path, html_latest


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="quant_core.research.round4", description="Run Rodada 4 (6-year 1d multi-cycle research)")
    p.add_argument("--exchange", default="binance")
    p.add_argument("--timeframes", default="1d")
    p.add_argument("--bootstrap", type=int, default=500)
    args = p.parse_args(argv)
    tfs = [x.strip() for x in args.timeframes.split(",") if x.strip()]
    run_round4(exchange=args.exchange, timeframes=tfs, n_bootstrap=args.bootstrap)
    return 0


if __name__ == "__main__":
    sys.exit(main())
