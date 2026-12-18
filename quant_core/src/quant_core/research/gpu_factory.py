"""Continuous & Timed Compositional GPU Strategy Factory (`gpu_factory`).

Solves both limitations of static catalog runners:
1. **Timed OR Infinite Continuous Execution:**
   * ``--duration-minutes N`` (e.g. 5, 30, 120, 480): runs continuously for N minutes.
   * ``--continuous`` (or ``--duration-minutes 0``): runs non-stop through 10,000+
     compositional causal hypotheses across our expanded 35-coin Binance universe
     until stopped gracefully via ``stop.flag`` (triggered by the Dashboard's
     **⏹ Parar Pesquisa** button) or ``Ctrl+C``.
2. **Live Checkpointing & HTML Size Guard:**
   * Checkpoints ``dashboard_latest.html`` and ``gpu_factory_latest.json`` every batch
     (~12–18 seconds) so partial discoveries are immediately viewable and never lost.
   * Retains full equity/trade/MC curves for ALL ``GOLD`` and ``ALPHA`` winners plus top 80
     ranked strategies, trimming bulky arrays on rejected tail entries so the HTML stays snappy
     even after 8+ hours of overnight mining.
3. **Strict Holdout Governance:**
   * Reads ONLY ``AccessPurpose.RESEARCH`` (``<= 2026-09-30``). Virgin holdout ``v2`` stays LOCKED.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import signal
import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd

from ..acceleration import detect_hardware_backend, parallel_map_configs
from ..data.instruments import load_phase1_universe
from ..data.store import AccessPurpose, ParquetDataStore
from ..domain.costs import ExecutionLiquidity
from ..domain.market_data import MarketType, SchemaError
from ..reporting.dashboard import render_dashboard_html
from ..strategies.compositional import build_compositional_strategy_stream
from ..strategies.round4 import XSCarryMomentumV4Strategy
from ..validation.pipeline import ValidationPolicy, validate_strategy
from .discovery_gpu import _attach_spot_close, _evaluate_concentrated_carry_pm
from .experiment_log import ExperimentLedger
from .overnight import _attach_funding_column, _attach_oi_if_available
from .round2 import _build_portfolio_block_with_curves


def _compact_report_for_html(rep: dict[str, Any], keep_full_charts: bool) -> dict[str, Any]:
    if keep_full_charts:
        return rep
    slim = dict(rep)
    slim["visual_payload"] = {}
    if isinstance(slim.get("monte_carlo"), dict):
        mc = dict(slim["monte_carlo"])
        for k in ("fan_x", "fan_p5", "fan_p25", "fan_p50", "fan_p75", "fan_p95", "sample_paths", "terminal_returns_hist"):
            mc[k] = []
        slim["monte_carlo"] = mc
    return slim


def run_gpu_factory(
    *,
    exchange: str = "binance",
    timeframes: list[str] | None = None,
    duration_minutes: float = 15.0,
    continuous: bool = False,
    n_bootstrap: int = 500,
    batch_size: int = 6,
    reset_history: bool = False,
    min_history_days_1d: int = 1800,
    stop_flag_path: Path | None = None,
) -> tuple[Path, Path]:
    t0 = time.perf_counter()
    hw = detect_hardware_backend()
    is_continuous = continuous or (duration_minutes <= 0.0)
    deadline = None if is_continuous else (t0 + float(duration_minutes) * 60.0)

    store = ParquetDataStore()
    ledger = ExperimentLedger()
    pol = ValidationPolicy.from_yaml()
    train_end_str = store.vault.train_end_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    reports_dir = ledger.reports_dir
    reports_dir.mkdir(parents=True, exist_ok=True)
    stop_file = stop_flag_path or (reports_dir / "factory_stop.flag")
    if stop_file.exists():
        try:
            stop_file.unlink()
        except Exception:
            pass

    state_file = reports_dir / "gpu_factory_accumulated_state.json"
    run_id = "gpu_factory_" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")

    stop_requested = False

    def _on_sig(_signum: int, _frame: Any) -> None:
        nonlocal stop_requested
        stop_requested = True

    try:
        signal.signal(signal.SIGINT, _on_sig)
        signal.signal(signal.SIGTERM, _on_sig)
    except Exception:
        pass

    def _should_stop() -> bool:
        if stop_requested or stop_file.exists():
            return True
        if deadline is not None and time.perf_counter() >= deadline:
            return True
        return False

    all_syms = load_phase1_universe()
    tfs = timeframes or ["1d", "4h"]
    mode_label = "CONTINUOUS (∞ até clicar em Parar)" if is_continuous else f"TIMED ({duration_minutes:.1f} min)"

    print("=" * 86)
    print("  QUANT_CORE GPU COMPOSITIONAL FACTORY — CONTINUOUS MULTI-FAMILY DISCOVERY")
    print(f"  Mode: {mode_label} | Hardware: {hw.active_backend}")
    print(f"  Run ID: {run_id} | Universe: {len(all_syms)} coins | TFs: {', '.join(tfs)}")
    print(f"  HoldoutVault: RESEARCH ONLY (<= {train_end_str}) | Virgin Holdout v2 LOCKED")
    print("=" * 86, flush=True)

    # Load all RESEARCH datasets across the expanded 35-coin universe
    funding_by_sym: dict[str, pd.DataFrame] = {}
    for sym in all_syms:
        try:
            funding_by_sym[sym] = store.load_funding(sym, exchange=exchange, purpose=AccessPurpose.RESEARCH).df
        except (FileNotFoundError, SchemaError):
            pass

    panels_by_tf: dict[str, dict[str, pd.DataFrame]] = {}
    raw_by_tf: dict[str, dict[str, pd.DataFrame]] = {}
    for tf in tfs:
        raw_map: dict[str, pd.DataFrame] = {}
        basket_map: dict[str, pd.DataFrame] = {}
        min_bars = min_history_days_1d if tf == "1d" else 3500
        for sym in all_syms:
            try:
                df = store.load_ohlcv(sym, tf, exchange=exchange, market_type=MarketType.PERP, purpose=AccessPurpose.RESEARCH).df
                if len(df) < 400:
                    continue
                spot_tf = None
                try:
                    spot_tf = store.load_ohlcv(sym, tf, exchange=exchange, market_type=MarketType.SPOT, purpose=AccessPurpose.RESEARCH).df
                except (FileNotFoundError, SchemaError):
                    pass
                df = _attach_oi_if_available(store, df, sym, tf)
                df = _attach_funding_column(df, funding_by_sym.get(sym))
                df = _attach_spot_close(df, spot_tf)
                raw_map[sym] = df
                if len(df) >= min_bars:
                    basket_map[sym] = df
            except (FileNotFoundError, SchemaError):
                continue

        if len(basket_map) >= 4:
            c_idx = next(iter(basket_map.values())).index
            for ds in basket_map.values():
                c_idx = c_idx.intersection(ds.index)
            c_idx = c_idx.sort_values()
            basket_map = {s: ds.loc[c_idx].copy() for s, ds in basket_map.items()}
            print(
                f"  [Data {tf}] Individual coins={len(raw_map)} | Common basket coins={len(basket_map)} "
                f"({c_idx[0].strftime('%Y-%m-%d')} -> {c_idx[-1].strftime('%Y-%m-%d')}, {len(c_idx)} bars)",
                flush=True,
            )
        raw_by_tf[tf] = raw_map
        panels_by_tf[tf] = basket_map

    # Load previous accumulated discoveries unless reset_history=True
    seen_ids: set[str] = set()
    all_reports: dict[str, dict[str, Any]] = {}
    approved_daily_curves: dict[str, pd.Series] = {}

    if not reset_history and state_file.exists():
        try:
            prev = json.loads(state_file.read_text(encoding="utf-8"))
            seen_ids = set(prev.get("seen_ids") or [])
            for r in prev.get("kept_reports") or []:
                tid = f"{r['strategy_name']}|{r['symbol']}|{r['timeframe']}"
                all_reports[tid] = r
            print(f"  [Resume] Loaded {len(seen_ids)} previously tested IDs ({len(all_reports)} retained in leaderboard).", flush=True)
        except Exception:
            seen_ids = set()

    session_trials = 0
    session_evaluated = 0
    family_trials: dict[str, int] = {}

    def _save_checkpoint(is_final: bool = False) -> tuple[Path, Path]:
        # Sort reports: GOLD first, then ALPHA, then by WFA OOS Sharpe
        def _rank_key(r: dict[str, Any]):
            tier = r.get("approval_tier") or ("GOLD" if r.get("passed") else ("ALPHA" if r.get("passed_alpha") else "REJECTED"))
            t_rank = 2 if tier == "GOLD" else (1 if tier == "ALPHA" else 0)
            sr = float((r.get("wfa") or {}).get("stitched_oos_sharpe", -999.0))
            return (t_rank, sr)

        sorted_reps = sorted(all_reports.values(), key=_rank_key, reverse=True)
        n_gold = sum(1 for r in sorted_reps if r.get("passed") or r.get("approval_tier") == "GOLD")
        n_alpha = sum(
            1 for r in sorted_reps
            if (r.get("passed_alpha") or r.get("approval_tier") == "ALPHA") and not r.get("passed")
        )

        # Keep full charts for all GOLD + ALPHA + top 80 candidates; compact the rest
        html_reps: list[dict[str, Any]] = []
        for idx_r, r in enumerate(sorted_reps[:250]):
            is_winner = bool(r.get("passed") or r.get("passed_alpha") or idx_r < 80)
            html_reps.append(_compact_report_for_html(r, keep_full_charts=is_winner))

        port_approved = _build_portfolio_block_with_curves(approved_daily_curves) if len(approved_daily_curves) >= 2 else None

        tier_counts = {}
        for tk in ("$100", "$1000", "$10000", "$100000"):
            tier_counts[tk] = {
                "viable_total": sum(1 for r in sorted_reps if ((r.get("capital_tiers") or {}).get(tk) or {}).get("viable")),
                "passed_and_viable": sum(
                    1
                    for r in sorted_reps
                    if (r.get("passed") or r.get("passed_alpha"))
                    and ((r.get("capital_tiers") or {}).get(tk) or {}).get("viable")
                ),
            }

        elapsed = time.perf_counter() - t0
        syms_union = sorted({s for m in raw_by_tf.values() for s in m})
        payload = {
            "run_id": run_id,
            "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "elapsed_s": round(elapsed, 1),
            "factory_mode": mode_label,
            "factory_running": not is_final,
            "hardware_backend": hw.to_dict(),
            "train_end_utc": train_end_str,
            "exchange": exchange,
            "symbols": syms_union,
            "timeframes": tfs,
            "round2_trials": session_trials,
            "cumulative_trials": ledger.trials.total,
            "n_passed": n_gold,
            "n_passed_alpha": n_alpha,
            "n_approved_total": n_gold + n_alpha,
            "n_total": len(sorted_reps),
            "session_evaluated": session_evaluated,
            "capital_tier_summary": tier_counts,
            "portfolio_passed": port_approved,
            "portfolio_diagnostic": port_approved,
            "reports": html_reps,
        }

        jp = reports_dir / "gpu_factory_latest.json"
        jp.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        if is_final:
            (reports_dir / f"{run_id}.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")

        # Save lightweight persistent resume state (keep winners + top 150)
        state_payload = {
            "updated_at_utc": payload["generated_at_utc"],
            "seen_ids": sorted(seen_ids),
            "kept_reports": html_reps[:180],
        }
        tmp_st = state_file.with_suffix(".json.tmp")
        tmp_st.write_text(json.dumps(state_payload, default=str), encoding="utf-8")
        tmp_st.replace(state_file)

        html_str = render_dashboard_html(payload)
        h_latest = reports_dir / "dashboard_latest.html"
        h_latest.write_text(html_str, encoding="utf-8")
        if is_final:
            (reports_dir / f"dashboard_{run_id}.html").write_text(html_str, encoding="utf-8")
        return jp, h_latest

    # ------------------------------------------------------------------
    # PHASE 0: Ensure Capital-Tiered Carry Baselines + Reference XS are present
    # ------------------------------------------------------------------
    base_1d_syms = sorted(panels_by_tf.get("1d") or {})
    core_12_syms = [
        s for s in ("ADA", "AVAX", "BNB", "BTC", "DOGE", "DOT", "ETH", "LINK", "LTC", "NEAR", "SOL", "XRP")
        if s in (raw_by_tf.get("1d") or {})
    ]
    if len(base_1d_syms) >= 6:
        carry_baselines = [
            ("carry_pm_top1_seed100", 1, True, core_12_syms or base_1d_syms),
            ("carry_pm_top3_starter1k", 3, True, core_12_syms or base_1d_syms),
            ("funding_carry_pm_basket_23_6y", len(base_1d_syms), False, base_1d_syms),
        ]
        c_prior = 0
        for cname, top_n, excl, c_uni in carry_baselines:
            tid = f"{cname}|TOP{top_n}_CARRY_PM|1d_portfolio_margin"
            if tid not in seen_ids and not _should_stop():
                crep, cdaily, ctrials = _evaluate_concentrated_carry_pm(
                    store,
                    c_uni,
                    exchange,
                    strategy_name=cname,
                    top_n_coins=top_n,
                    exclude_btc_eth=excl,
                    prior_family_trials=c_prior,
                    n_bootstrap=n_bootstrap,
                )
                c_prior += ctrials
                session_trials += ctrials
                session_evaluated += 1
                crep["passed_alpha"] = bool(crep["passed"])
                crep["approval_tier"] = "GOLD" if crep["passed"] else "REJECTED"
                seen_ids.add(tid)
                all_reports[tid] = crep
                ledger.trials.add(ctrials, family="funding_carry", symbol=crep["symbol"])
                if cdaily is not None and crep["passed"]:
                    approved_daily_curves[f"{cname}|1d"] = cdaily
                cw = crep.get("wfa") or {}
                print(
                    f"  [Carry] {cname:34s} -> [{crep['approval_tier']:8s}] "
                    f"SR={cw.get('stitched_oos_sharpe',0):+.2f} Ret={cw.get('stitched_oos_return_pct',0):+.2f}% "
                    f"DD={cw.get('stitched_oos_max_dd_pct',0):.2f}% DSR={crep['dsr_oos']:.3f}",
                    flush=True,
                )

        # Also evaluate xs_carry_momentum_v4 on the expanded 24-coin 6-year basket!
        xs_ref = XSCarryMomentumV4Strategy()
        ref_tid = f"{xs_ref.meta.name}|BASKET_{len(base_1d_syms)}|1d"
        if ref_tid not in seen_ids and not _should_stop():
            rep_ref = validate_strategy(
                xs_ref,
                panels_by_tf["1d"],
                "1d",
                symbol=f"BASKET_{len(base_1d_syms)}",
                funding_data=funding_by_sym,
                liquidity=ExecutionLiquidity.MAKER,
                policy=pol,
                prior_global_trials=0,
                n_bootstrap=n_bootstrap,
            )
            session_trials += rep_ref.n_configs_evaluated
            session_evaluated += 1
            d_ref = rep_ref.to_dict()
            seen_ids.add(ref_tid)
            all_reports[ref_tid] = d_ref
            ledger.trials.add(rep_ref.n_configs_evaluated, family=xs_ref.meta.family, symbol=d_ref["symbol"])
            if rep_ref.oos_bar_returns is not None and (rep_ref.passed or rep_ref.passed_alpha):
                approved_daily_curves[f"{xs_ref.meta.name}|1d"] = rep_ref.oos_bar_returns
            w_r = d_ref.get("wfa") or {}
            print(
                f"  [XS-Ref] {xs_ref.meta.name:33s} -> [{d_ref['approval_tier']:8s}] "
                f"SR={w_r.get('stitched_oos_sharpe',0):+.2f} Ret={w_r.get('stitched_oos_return_pct',0):+.1f}% "
                f"DD={w_r.get('stitched_oos_max_dd_pct',0):.1f}%",
                flush=True,
            )

    _save_checkpoint(is_final=False)

    # ------------------------------------------------------------------
    # PHASE 1: Compositional Stream (10,000+ Unique Causal Combinations!)
    # ------------------------------------------------------------------
    # Prioritize $5-min-notional coins for single-asset $100 strategies
    excluded_100 = {"BTC", "ETH", "BCH", "ETC"}
    coins_1d = [s for s in sorted(raw_by_tf.get("1d") or {}) if s not in excluded_100 and len(raw_by_tf["1d"][s]) >= 1200]
    coins_4h = [s for s in sorted(raw_by_tf.get("4h") or {}) if s not in excluded_100 and len(raw_by_tf["4h"][s]) >= 3500]
    active_tfs = [tf for tf in tfs if raw_by_tf.get(tf)]

    full_stream = build_compositional_strategy_stream(
        single_coins_1d=coins_1d,
        single_coins_4h=coins_4h,
        include_timeframes=active_tfs,
    )
    pending_stream = [item for item in full_stream if item[0] not in seen_ids]
    if not pending_stream and full_stream:
        # Entire 10,000+ stream exhausted -> start fresh cycle
        seen_ids.clear()
        pending_stream = full_stream

    print(
        f"\n  [Factory Stream] {len(pending_stream):,} unseen causal strategy hypotheses queued "
        f"(out of {len(full_stream):,} total compositional space).\n",
        flush=True,
    )

    def _run_task(item: tuple[str, Any, str, str]):
        task_id, strat_obj, target_sym, tf_code = item
        fam = strat_obj.meta.family
        prior_f = min(family_trials.get(fam, 0), 120)
        if target_sym == "BASKET":
            panel = panels_by_tf.get(tf_code) or {}
            if len(panel) < 4:
                return task_id, None
            rep = validate_strategy(
                strat_obj,
                panel,
                tf_code,
                symbol=f"BASKET_{len(panel)}",
                funding_data=funding_by_sym,
                liquidity=ExecutionLiquidity.MAKER,
                policy=pol,
                prior_global_trials=prior_f,
                n_bootstrap=n_bootstrap,
            )
        else:
            df_coin = (raw_by_tf.get(tf_code) or {}).get(target_sym)
            if df_coin is None:
                return task_id, None
            rep = validate_strategy(
                strat_obj,
                df_coin,
                tf_code,
                symbol=target_sym,
                funding_data=funding_by_sym.get(target_sym),
                liquidity=ExecutionLiquidity.MAKER,
                policy=pol,
                prior_global_trials=prior_f,
                n_bootstrap=n_bootstrap,
            )
        return task_id, rep

    cursor = 0
    b_sz = max(1, int(batch_size))
    while cursor < len(pending_stream) and not _should_stop():
        batch = pending_stream[cursor : cursor + b_sz]
        cursor += len(batch)

        results = parallel_map_configs(_run_task, batch, max_workers=min(len(batch), 6))
        for task_id, rep in results:
            seen_ids.add(task_id)
            if rep is None:
                continue
            session_trials += rep.n_configs_evaluated
            session_evaluated += 1
            family_trials[rep.family] = family_trials.get(rep.family, 0) + rep.n_configs_evaluated
            d = rep.to_dict()
            if d["symbol"] != "" and not d["symbol"].startswith("BASKET"):
                d["strategy_name"] = f"{d['strategy_name']}_{d['symbol']}"
            all_reports[task_id] = d
            ledger.trials.add(rep.n_configs_evaluated, family=rep.family, symbol=d["symbol"])

            if rep.oos_bar_returns is not None and (rep.passed or rep.passed_alpha):
                daily = (1.0 + rep.oos_bar_returns.fillna(0.0)).resample("1D").prod() - 1.0
                if len(approved_daily_curves) < 40:
                    approved_daily_curves[f"{d['strategy_name']}|{d['timeframe']}"] = daily

            tier = d.get("approval_tier", "REJECTED")
            if tier in ("GOLD", "ALPHA"):
                w = d.get("wfa") or {}
                c100 = ((d.get("capital_tiers") or {}).get("$100") or {}).get("viable", False)
                print(
                    f"  ★ [{tier:5s}] {d['strategy_name']:46s} | {d['timeframe']:2s} | "
                    f"SR={w.get('stitched_oos_sharpe',0):+.2f} Ret={w.get('stitched_oos_return_pct',0):+.1f}% "
                    f"DD={w.get('stitched_oos_max_dd_pct',0):.1f}% PBO={(d.get('pbo') or {}).get('pbo',0):.2f} "
                    f"MC+={(d.get('monte_carlo') or {}).get('prob_positive',0):.0%} $100={'OK' if c100 else '--'}",
                    flush=True,
                )

        ledger.save_trials()
        jp, hp = _save_checkpoint(is_final=False)
        el_min = (time.perf_counter() - t0) / 60.0
        n_g = sum(1 for r in all_reports.values() if r.get("passed") or r.get("approval_tier") == "GOLD")
        n_a = sum(
            1 for r in all_reports.values()
            if (r.get("passed_alpha") or r.get("approval_tier") == "ALPHA") and not r.get("passed")
        )
        rem_str = "∞ (Contínuo)" if deadline is None else f"{max(0.0, (deadline - time.perf_counter())/60.0):.1f}m rem"
        print(
            f"  [Checkpoint {el_min:5.1f}m | {rem_str}] Evaluated={session_evaluated} (Total={len(all_reports)}) "
            f"| GOLD={n_g} | ALPHA={n_a} | Dashboard updated",
            flush=True,
        )

    jp_final, hp_final = _save_checkpoint(is_final=True)
    if stop_file.exists():
        try:
            stop_file.unlink()
        except Exception:
            pass

    el_tot = time.perf_counter() - t0
    n_g = sum(1 for r in all_reports.values() if r.get("passed") or r.get("approval_tier") == "GOLD")
    n_a = sum(
        1 for r in all_reports.values()
        if (r.get("passed_alpha") or r.get("approval_tier") == "ALPHA") and not r.get("passed")
    )
    print("=" * 86)
    print(
        f"  GPU FACTORY FINISHED ({el_tot/60.0:.2f} min) | Session Evaluated: {session_evaluated} "
        f"| Approved GOLD: {n_g} | Approved ALPHA: {n_a}"
    )
    print(f"  Dashboard Ready: {hp_final}")
    print("=" * 86, flush=True)
    return jp_final, hp_final


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="quant_core.research.gpu_factory", description="Run Continuous or Timed Compositional GPU Factory")
    p.add_argument("--exchange", default="binance")
    p.add_argument("--timeframes", default="1d,4h")
    p.add_argument("--duration-minutes", type=float, default=15.0, help="Target runtime in minutes (<=0 for continuous)")
    p.add_argument("--continuous", action="store_true", help="Run indefinitely until stop flag or Ctrl+C")
    p.add_argument("--bootstrap", type=int, default=500)
    p.add_argument("--batch-size", type=int, default=6)
    p.add_argument("--reset", action="store_true", help="Clear previously accumulated factory leaderboard")
    args = p.parse_args(argv)
    tfs = [x.strip() for x in args.timeframes.split(",") if x.strip()]
    run_gpu_factory(
        exchange=args.exchange,
        timeframes=tfs,
        duration_minutes=args.duration_minutes,
        continuous=args.continuous,
        n_bootstrap=args.bootstrap,
        batch_size=args.batch_size,
        reset_history=args.reset,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
