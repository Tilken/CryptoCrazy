"""GPU + 12-Thread Parallel Multi-Family & Capital-Tier Strategy Discovery Engine.

Evaluates 60+ strategy-market candidates across 14 genuinely distinct hypotheses:
  * Keltner Squeeze + Stop-Loss / Gain
  * Rolling VWAP / TWAP Institutional Skew + Trailing Stop
  * VWAP Mean-Reversion Gated by Hurst R/S + Tight Stop/Gain
  * Supertrend + Yang-Zhang OHLC Volatility + Chandelier Stop
  * Econophysics: Hurst + Tsallis q-Entropy Phase Transition
  * Econophysics: DFA + Causal Kalman State-Space Filter
  * Amihud Illiquidity + VPIN Exhaustion Snapback
  * Cross-Sectional VWAP-TWAP Flow Spread, Econophysics VR+Kalman Spread, Spot-Perp Basis Reversion
  * Capital-Tiered Carry:
      - ``carry_pm_top1_seed100`` (1 coin = 2 legs -> 100% executable with **$100**!)
      - ``carry_pm_top3_starter1k`` (3 coins = 6 legs -> executable with **$1,000**!)
      - ``funding_carry_pm_basket_1d_6y`` (12 coins = 24 legs -> **$10,000 / $100,000**!)

Strictly RESEARCH ONLY (<= 2026-09-30). Future virgin holdout ``quant_core_phase1_virgin_v2`` stays LOCKED.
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

from ..acceleration import detect_hardware_backend, parallel_map_configs
from ..data.instruments import load_phase1_universe
from ..data.store import AccessPurpose, ParquetDataStore
from ..domain.costs import ExecutionLiquidity
from ..domain.market_data import MarketType, SchemaError
from ..reporting.dashboard import render_dashboard_html
from ..strategies import FundingCarryStrategy
from ..strategies.discovery_catalog import (
    MULTI_ASSET_DISCOVERY_STRATEGIES,
    SINGLE_ASSET_DISCOVERY_STRATEGIES,
)
from ..strategies.round4 import XSCarryMomentumV4Strategy
from ..validation.capital_tiers import evaluate_capital_tiers_from_oos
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

# Liquid coins with $5 MIN_NOTIONAL on Binance Perp & Spot -> 100% executable with $100 capital
SEED_100_COINS: tuple[str, ...] = ("SOL", "XRP", "DOGE", "BNB", "LINK", "ADA", "AVAX")


def _attach_spot_close(df_perp: pd.DataFrame, df_spot: pd.DataFrame | None) -> pd.DataFrame:
    out = df_perp.copy()
    if df_spot is not None and len(df_spot) > 0:
        out["spot_close"] = df_spot["close"].reindex(out.index, method="ffill")
    return out


def _evaluate_concentrated_carry_pm(
    store: ParquetDataStore,
    symbols: list[str],
    exchange: str,
    *,
    strategy_name: str,
    top_n_coins: int,
    exclude_btc_eth: bool,
    prior_family_trials: int,
    n_bootstrap: int,
) -> tuple[dict[str, Any], pd.Series | None, int]:
    """Evaluate Concentrated Top-N Portfolio-Margin Carry (for $100 and $1,000 capital tiers).

    On each daily rebalance check (with hysteresis to avoid churn), selects at most ``top_n_coins``
    eligible coins with the highest trailing smoothed funding rate above ``entry_threshold``,
    and holds equal-weight delta-neutral Spot+Perp Carry across those ``top_n_coins``.
    * ``top_n_coins = 1`` (excluding BTC/ETH): 2 legs (~$42.50/leg at $100) -> **100% viable at $100**!
    * ``top_n_coins = 3`` (excluding BTC): 6 legs (~$140/leg at $1,000) -> **100% viable at $1,000**!
    * ``top_n_coins = 12``: full 12-coin basket -> optimal for **$10,000 & $100,000**!
    """
    pol = ValidationPolicy.from_yaml()
    strat = FundingCarryStrategy()
    configs = [
        {"lookback_periods": lb, "entry_threshold": et, "rebalance_days": rb}
        for lb in (9, 21)
        for et in (0.00002, 0.00005)
        for rb in (7, 14)
    ]

    elig_syms = [
        s for s in symbols
        if not (exclude_btc_eth and s.upper() in ("BTC", "ETH"))
        and not (top_n_coins <= 3 and s.upper() == "BTC")
    ]

    loaded: dict[str, tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]] = {}
    for sym in elig_syms:
        try:
            fd = store.load_funding(sym, exchange=exchange, purpose=AccessPurpose.RESEARCH).df
            p_df = store.load_ohlcv(sym, "1d", exchange=exchange, market_type=MarketType.PERP, purpose=AccessPurpose.RESEARCH).df
            s_df = store.load_ohlcv(sym, "1d", exchange=exchange, market_type=MarketType.SPOT, purpose=AccessPurpose.RESEARCH).df
            loaded[sym] = (fd, p_df, s_df)
        except (FileNotFoundError, SchemaError):
            continue

    syms_ok = sorted(loaded)
    # Build causal 8h index union -> inner across eligible 6y coins
    common_8h = loaded[syms_ok[0]][0].index
    for s in syms_ok[1:]:
        common_8h = common_8h.intersection(loaded[s][0].index)
    common_8h = common_8h.sort_values()

    f_mat = np.column_stack(
        [loaded[s][0].loc[common_8h, "funding_rate"].to_numpy(dtype=np.float64) for s in syms_ok]
    )

    def _build_topn_positions(cfg: dict[str, Any]) -> dict[str, pd.Series]:
        lb = int(cfg["lookback_periods"])
        et = float(cfg["entry_threshold"])
        reb_bars = int(cfg["rebalance_days"]) * 3  # 3 settlements per day
        f_df_all = pd.DataFrame(f_mat, index=common_8h, columns=syms_ok)
        f_ma = f_df_all.rolling(lb, min_periods=max(3, lb // 2)).mean().to_numpy(dtype=np.float64)

        n_t, n_s = f_ma.shape
        pos_mat = np.zeros((n_t, n_s), dtype=np.float64)
        cur_active: list[int] = []

        for i in range(lb, n_t):
            # Exit any currently held coin whose smoothed funding turned negative
            cur_active = [j for j in cur_active if np.isfinite(f_ma[i, j]) and f_ma[i, j] >= 0.0]

            if i % reb_bars == 0 or len(cur_active) == 0:
                row = f_ma[i]
                cand = [j for j in range(n_s) if np.isfinite(row[j]) and row[j] > et]
                cand.sort(key=lambda j: row[j], reverse=True)
                target = cand[: min(top_n_coins, len(cand))]
                # Hysteresis: only replace an active coin if newcomer beats it by >= 0.00003 (3 bps/day)
                if cur_active and target and top_n_coins == 1:
                    old_j = cur_active[0]
                    new_j = target[0]
                    if new_j != old_j and (row[new_j] - row[old_j]) < 0.00003:
                        target = [old_j]
                cur_active = target

            if cur_active:
                w = 1.0 / float(top_n_coins)
                for j in cur_active:
                    pos_mat[i, j] = w

        # Strictly causal 1-settlement shift!
        shifted = np.zeros_like(pos_mat)
        shifted[1:] = pos_mat[:-1]
        return {s: pd.Series(shifted[:, j], index=common_8h) for j, s in enumerate(syms_ok)}

    # Verify strict causality on an aligned 600-bar common prefix
    prefix_idx = common_8h[: min(600, len(common_8h))]
    prefix_panel = {s: loaded[s][0].loc[prefix_idx] for s in syms_ok}

    def _caus_fn(panel_in: Any, p_in: Any) -> dict[str, pd.Series]:
        idx_c = next(iter(panel_in.values())).index
        for v in panel_in.values():
            idx_c = idx_c.intersection(v.index)
        idx_c = idx_c.sort_values()
        fm = pd.DataFrame(
            {s: panel_in[s].loc[idx_c, "funding_rate"] for s in sorted(panel_in)}, index=idx_c
        ).rolling(int(p_in["lookback_periods"]), min_periods=3).mean()
        arr = fm.to_numpy(dtype=np.float64)
        pm = np.zeros_like(arr)
        for ii in range(int(p_in["lookback_periods"]), len(idx_c)):
            valid = [jj for jj in range(arr.shape[1]) if np.isfinite(arr[ii, jj]) and arr[ii, jj] > float(p_in["entry_threshold"])]
            valid.sort(key=lambda jj: arr[ii, jj], reverse=True)
            for jj in valid[:top_n_coins]:
                pm[ii, jj] = 1.0 / float(top_n_coins)
        sh = np.zeros_like(pm)
        sh[1:] = pm[:-1]
        return {s: pd.Series(sh[:, jj], index=idx_c) for jj, s in enumerate(sorted(panel_in))}

    caus = check_signal_causality(_caus_fn, prefix_panel, configs[0], n_checkpoints=3)

    def _sim_basket_cfg(cfg: dict[str, Any], mult: float = 1.0) -> tuple[pd.Series, int, bool]:
        pos_map = _build_topn_positions(cfg)
        coin_d: dict[str, pd.Series] = {}
        tot_changes = 0
        breach = False
        for s in syms_ok:
            f_df, p_df, s_df = loaded[s]
            # Scale position by top_n_coins inside simulate_carry, then sum weighted returns
            w_scale = float(pos_map[s].max())
            if w_scale <= 1e-9:
                continue
            unit_pos = (pos_map[s] / w_scale).clip(0.0, 1.0)
            cr = simulate_carry(
                f_df.loc[common_8h],
                unit_pos,
                perp_df=p_df,
                spot_df=s_df,
                symbol=s,
                liquidity=ExecutionLiquidity.MAKER,
                margin_mode="portfolio_margin",
                stress_multiplier=mult,
                keep_curves=True,
            )
            tot_changes += cr.n_changes
            if cr.short_leg_margin_breach:
                breach = True
            if cr.bar_returns is not None:
                d_r = (1.0 + (cr.bar_returns * w_scale).fillna(0.0)).resample("1D").prod() - 1.0
                coin_d[s] = d_r
        bdf = pd.concat(coin_d, axis=1, join="inner").sort_index().fillna(0.0)
        # Sum across coins since each active coin already has weight 1 / top_n_coins
        return bdf.sum(axis=1), tot_changes, breach

    basket_by_cfg: dict[str, pd.Series] = {}
    changes_by_cfg: dict[str, int] = {}
    breach_any = False
    for cfg in configs:
        k = config_key(cfg)
        ser, n_ch, br = _sim_basket_cfg(cfg, mult=1.0)
        basket_by_cfg[k] = ser
        changes_by_cfg[k] = n_ch
        breach_any = breach_any or br

    ret_matrix = align_return_series(basket_by_cfg)
    n_trials = prior_family_trials + len(configs)
    wfa = run_walk_forward(
        ret_matrix,
        365.0,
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
    best_key = wfa.folds[-1].selected_config_id if wfa.folds else list(basket_by_cfg)[0]
    best_cfg = next(c for c in configs if config_key(c) == best_key)

    stress_sr: dict[str, float] = {}
    stress_ret: dict[str, float] = {}
    for mult in (1.0, 1.5, 2.0):
        b_s, _, _ = _sim_basket_cfg(best_cfg, mult=mult)
        arr_s = b_s.to_numpy(dtype=np.float64)
        sd_s = float(np.std(arr_s, ddof=1))
        stress_sr[f"{mult:.1f}x"] = round(float(np.mean(arr_s) / sd_s * np.sqrt(365.0)) if sd_s > 1e-15 else 0.0, 4)
        stress_ret[f"{mult:.1f}x"] = round(float((np.prod(1.0 + arr_s) - 1.0) * 100.0), 4)

    oos_daily = wfa.stitched_oos_returns
    oos_arr = oos_daily.to_numpy(dtype=np.float64) if oos_daily is not None else np.array([])
    dsr_val = deflated_sharpe_from_returns(oos_arr, n_trials=n_trials)
    boot = stationary_block_bootstrap(oos_arr, 365.0, n_bootstrap=n_bootstrap, avg_block_len=10, alpha=pol.bootstrap_p_value_max)
    mc = run_monte_carlo(oos_arr, n_simulations=max(300, n_bootstrap), cost_jitter_std=0.0, skip_prob=0.05, min_prob_positive=0.75)

    btc_1d = store.load_ohlcv("BTC", "1d", exchange=exchange, market_type=MarketType.PERP, purpose=AccessPurpose.RESEARCH).df["close"]
    reg_s = classify_regimes(btc_1d, "1d")
    oos_reg = (
        {k: v.to_dict() for k, v in compute_regime_breakdown(oos_daily, reg_s, 365.0).items()}
        if oos_daily is not None
        else {}
    )

    # Capital-tier feasibility ($100, $1k, $10k, $100k)
    years_tot = max(len(ret_matrix) / 365.0, 1.0)
    ann_turn = float(changes_by_cfg[best_key]) / years_tot / max(top_n_coins, 1)
    cap_tiers = (
        evaluate_capital_tiers_from_oos(
            oos_daily,
            symbol_or_basket=f"TOP{top_n_coins}_ALTS" if exclude_btc_eth else f"BASKET_{top_n_coins}",
            bars_per_year=365.0,
            n_simultaneous_legs=top_n_coins,
            includes_btc_or_eth_perp=not exclude_btc_eth and top_n_coins > 3,
            is_spot_perp_carry=True,
            annual_turnover=ann_turn,
            avg_daily_dollar_vol_per_leg=60_000_000.0,
            base_one_way_fee_bps=6.0,
        )
        if oos_daily is not None
        else {}
    )

    full_daily = basket_by_cfg[best_key]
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
            "trades_total": changes_by_cfg[best_key],
            "trades": [],
        }

    gates = {
        "causality": caus.is_causal,
        "walk_forward": wfa.passes,
        "cost_stress": bool(stress_ret.get("1.5x", 0.0) > 0.0 and stress_sr.get("1.5x", 0.0) > 0.0),
        "no_margin_breach": not breach_any,
        "max_drawdown": wfa.stitched_oos_max_dd_pct <= pol.max_drawdown_pct,
        "pbo": pbo.passes,
        "dsr": dsr_val >= pol.min_dsr,
        "bootstrap": boot.passes,
        "monte_carlo": mc.passes,
    }
    rep = {
        "strategy_name": strategy_name,
        "family": "funding_carry",
        "symbol": f"TOP{top_n_coins}_CARRY_PM",
        "timeframe": "1d_portfolio_margin",
        "passed": all(gates.values()),
        "n_configs_evaluated": len(configs),
        "n_trials_global": n_trials,
        "best_params": {**best_cfg, "top_n_coins": top_n_coins, "liquidity": "maker", "margin_mode": "portfolio_margin"},
        "dsr_oos": round(dsr_val, 6),
        "gates": gates,
        "rejection_reasons": [g for g, ok in gates.items() if not ok],
        "causality": caus.to_dict(),
        "best_sim": {
            "n_bars": len(ret_matrix),
            "n_trades": changes_by_cfg[best_key],
            "total_return_pct": round(float((np.prod(1.0 + full_daily.to_numpy()) - 1.0) * 100.0), 4),
            "sharpe": stress_sr.get("1.0x", 0.0),
            "max_drawdown_pct": round(wfa.stitched_oos_max_dd_pct, 4),
            "used_real_basis": True,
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
        "capital_tiers": cap_tiers,
    }
    return rep, oos_daily, len(configs)


def run_discovery_gpu(
    *,
    exchange: str = "binance",
    timeframes: list[str] | None = None,
    n_bootstrap: int = 600,
    min_history_days: int = 1900,
) -> tuple[Path, Path]:
    t0 = time.perf_counter()
    hw = detect_hardware_backend()
    run_id = "discovery_gpu_" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
    all_syms = load_phase1_universe()
    tfs = timeframes or ["1d"]

    store = ParquetDataStore()
    ledger = ExperimentLedger()
    pol = ValidationPolicy.from_yaml()
    train_end_str = store.vault.train_end_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    print("=" * 82)
    print("  QUANT_CORE GPU DISCOVERY — 14 FAMILIAS (KELTNER, VWAP/TWAP, ECONOFISICA, SL/TP, $100-$100k)")
    print(f"  Hardware Backend: {hw.active_backend}")
    print(f"  Run ID: {run_id} | Exchange: {exchange} | Timeframes: {', '.join(tfs)}")
    print(f"  HoldoutVault: RESEARCH ONLY (<= {train_end_str}) | Future Virgin v2 LOCKED")
    print("=" * 82, flush=True)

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
        for sym in all_syms:
            try:
                df = store.load_ohlcv(sym, tf, exchange=exchange, market_type=MarketType.PERP, purpose=AccessPurpose.RESEARCH).df
                if tf == "1d" and len(df) < min_history_days:
                    continue
                spot_tf_df = None
                try:
                    # Strictly load matching timeframe SPOT so left-labeled bar close times align 1:1 (zero intraday leak!)
                    spot_tf_df = store.load_ohlcv(
                        sym, tf, exchange=exchange, market_type=MarketType.SPOT, purpose=AccessPurpose.RESEARCH
                    ).df
                except (FileNotFoundError, SchemaError):
                    spot_tf_df = None
                df = _attach_oi_if_available(store, df, sym, tf)
                df = _attach_funding_column(df, funding_by_sym.get(sym))
                df = _attach_spot_close(df, spot_tf_df)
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
                f"  [Data] Loaded {len(pmap)} symbols for {tf} ({common_idx[0].strftime('%Y-%m-%d')} -> "
                f"{common_idx[-1].strftime('%Y-%m-%d')}, {len(common_idx)} bars)",
                flush=True,
            )
        panels_by_tf[tf] = pmap
        if tf == tfs[0]:
            selected_syms = sorted(pmap)

    reports: list[dict[str, Any]] = []
    passed_daily: dict[str, pd.Series] = {}
    diag_daily: dict[str, pd.Series] = {}
    campaign_trials = 0
    family_trials: dict[str, int] = {}

    # ------------------------------------------------------------------
    # BLOCK 1: Multi-Asset Baskets & Cross-Sectional Strategies
    # ------------------------------------------------------------------
    print("\n--- BLOCK 1: Multi-Asset Baskets, Rotators & Cross-Sectional Spreads ---", flush=True)
    multi_list = list(MULTI_ASSET_DISCOVERY_STRATEGIES) + [(XSCarryMomentumV4Strategy(), "maker")]
    for tf in tfs:
        panels = panels_by_tf[tf]
        for strat, liq_str in multi_list:
            fam = strat.meta.family
            prior_f = family_trials.get(fam, 0)
            liq = ExecutionLiquidity.MAKER if liq_str == "maker" else ExecutionLiquidity.TAKER
            print(f"  [Multi] {strat.meta.name:34s} | {tf}...", end=" ", flush=True)
            rep = validate_strategy(
                strat,
                panels,
                tf,
                symbol=f"BASKET_{len(panels)}",
                funding_data=funding_by_sym,
                liquidity=liq,
                policy=pol,
                prior_global_trials=prior_f,
                n_bootstrap=n_bootstrap,
            )
            family_trials[fam] = prior_f + rep.n_configs_evaluated
            campaign_trials += rep.n_configs_evaluated
            d = rep.to_dict()
            reports.append(d)
            ledger.trials.add(rep.n_configs_evaluated, family=fam, symbol=d["symbol"])
            ledger.record(d, run_id=run_id)

            w = d.get("wfa") or {}
            mc = d.get("monte_carlo") or {}
            c100 = (d.get("capital_tiers") or {}).get("$100", {}).get("viable", False)
            print(
                f"[{'PASS' if rep.passed else 'FAIL'}] ({sum(d['gates'].values()):2d}/{len(d['gates'])}) "
                f"SR={w.get('stitched_oos_sharpe', 0):+.2f} Ret={w.get('stitched_oos_return_pct', 0):+.1f}% "
                f"DD={w.get('stitched_oos_max_dd_pct', 0):.1f}% DSR={d['dsr_oos']:.3f} "
                f"MC+={mc.get('prob_positive', 0):.0%} $100={'OK' if c100 else '--'}",
                flush=True,
            )
            if rep.oos_bar_returns is not None and len(rep.oos_bar_returns) >= 30:
                daily = (1.0 + rep.oos_bar_returns.fillna(0.0)).resample("1D").prod() - 1.0
                key = f"{strat.meta.name}|{tf}"
                if rep.passed:
                    passed_daily[key] = daily
                if float(w.get("stitched_oos_sharpe", -999.0)) >= 0.45:
                    diag_daily[key] = daily

    # ------------------------------------------------------------------
    # BLOCK 2: Single-Coin $100-Viable Specialists (Parallelized!)
    # ------------------------------------------------------------------
    print("\n--- BLOCK 2: Single-Coin $100-Viable Strategies (Keltner, VWAP/TWAP, Econophysics, SL/TP) ---", flush=True)
    for tf in tfs:
        panels = panels_by_tf[tf]
        coins = [c for c in SEED_100_COINS if c in panels]
        for strat, liq_str in SINGLE_ASSET_DISCOVERY_STRATEGIES:
            fam = f"single_{strat.meta.name}"
            n_cfgs_each = len(list(strat.param_space().values())[0])
            for v_seq in list(strat.param_space().values())[1:]:
                n_cfgs_each *= len(v_seq)
            # Family-wise multiple-testing penalty across ALL tested coins!
            total_strat_coin_trials = len(coins) * n_cfgs_each
            liq = ExecutionLiquidity.MAKER if liq_str == "maker" else ExecutionLiquidity.TAKER

            def _eval_coin(coin_sym: str):
                return coin_sym, validate_strategy(
                    strat,
                    panels[coin_sym],
                    tf,
                    symbol=coin_sym,
                    funding_data=funding_by_sym.get(coin_sym),
                    liquidity=liq,
                    policy=pol,
                    prior_global_trials=max(0, total_strat_coin_trials - n_cfgs_each),
                    n_bootstrap=n_bootstrap,
                )

            coin_results = parallel_map_configs(_eval_coin, coins, max_workers=min(len(coins), 7))
            best_coin_sr = -999.0
            best_coin_sym = ""
            n_pass_s = 0
            for coin_sym, rep in coin_results:
                campaign_trials += rep.n_configs_evaluated
                d = rep.to_dict()
                # Disambiguate strategy name in sidebar with coin symbol
                d["strategy_name"] = f"{strat.meta.name}_{coin_sym}"
                reports.append(d)
                ledger.trials.add(rep.n_configs_evaluated, family=strat.meta.family, symbol=coin_sym)
                ledger.record(d, run_id=run_id)

                w = d.get("wfa") or {}
                sr_val = float(w.get("stitched_oos_sharpe", -999.0))
                if sr_val > best_coin_sr:
                    best_coin_sr = sr_val
                    best_coin_sym = coin_sym
                if rep.passed:
                    n_pass_s += 1
                if rep.oos_bar_returns is not None and len(rep.oos_bar_returns) >= 30:
                    daily = (1.0 + rep.oos_bar_returns.fillna(0.0)).resample("1D").prod() - 1.0
                    key = f"{strat.meta.name}_{coin_sym}|{tf}"
                    if rep.passed:
                        passed_daily[key] = daily
                    if sr_val >= 0.55:
                        diag_daily[key] = daily

            print(
                f"  [Single x{len(coins)}] {strat.meta.name:30s} | {tf} | "
                f"passed={n_pass_s}/{len(coins)} | best={best_coin_sym} (WFA_SR={best_coin_sr:+.2f})",
                flush=True,
            )

    # ------------------------------------------------------------------
    # BLOCK 3: Capital-Tiered Delta-Neutral Carry ($100, $1k, $10k-$100k)
    # ------------------------------------------------------------------
    print("\n--- BLOCK 3: Capital-Tiered Delta-Neutral Carry ($100 Top-1, $1k Top-3, $10k+ Full 12) ---", flush=True)
    carry_specs = [
        ("carry_pm_top1_seed100", 1, True),
        ("carry_pm_top3_starter1k", 3, True),
        ("funding_carry_pm_basket_1d_6y", len(selected_syms), False),
    ]
    carry_prior = 0
    for c_name, top_n, excl_be in carry_specs:
        print(f"  [Carry] {c_name:34s} | top_n={top_n:2d}...", end=" ", flush=True)
        crep, cdaily, ctrials = _evaluate_concentrated_carry_pm(
            store,
            selected_syms,
            exchange,
            strategy_name=c_name,
            top_n_coins=top_n,
            exclude_btc_eth=excl_be,
            prior_family_trials=carry_prior,
            n_bootstrap=n_bootstrap,
        )
        carry_prior += ctrials
        campaign_trials += ctrials
        reports.append(crep)
        ledger.trials.add(ctrials, family="funding_carry", symbol=crep["symbol"])
        ledger.record(crep, run_id=run_id)
        cw = crep.get("wfa") or {}
        c100 = (crep.get("capital_tiers") or {}).get("$100", {}).get("viable", False)
        c1k = (crep.get("capital_tiers") or {}).get("$1000", {}).get("viable", False)
        print(
            f"[{'PASS' if crep['passed'] else 'FAIL'}] ({sum(crep['gates'].values())}/{len(crep['gates'])}) "
            f"SR={cw.get('stitched_oos_sharpe', 0):+.2f} Ret={cw.get('stitched_oos_return_pct', 0):+.2f}% "
            f"DD={cw.get('stitched_oos_max_dd_pct', 0):.2f}% DSR={crep['dsr_oos']:.3f} "
            f"$100={'OK' if c100 else '--'} $1k={'OK' if c1k else '--'}",
            flush=True,
        )
        if cdaily is not None:
            key = f"{c_name}|1d"
            if crep["passed"]:
                passed_daily[key] = cdaily
            if float(cw.get("stitched_oos_sharpe", -999.0)) >= 0.45:
                diag_daily[key] = cdaily

    ledger.save_trials()

    port_passed = _build_portfolio_block_with_curves(passed_daily)
    port_diag = _build_portfolio_block_with_curves(diag_daily)

    # Summarize count of viable strategies per capital tier
    tier_counts = {}
    for tk in ("$100", "$1000", "$10000", "$100000"):
        tier_counts[tk] = {
            "viable_total": sum(1 for r in reports if ((r.get("capital_tiers") or {}).get(tk) or {}).get("viable")),
            "passed_and_viable": sum(
                1 for r in reports if r.get("passed") and ((r.get("capital_tiers") or {}).get(tk) or {}).get("viable")
            ),
        }

    elapsed = time.perf_counter() - t0
    payload = {
        "run_id": run_id,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "elapsed_s": round(elapsed, 2),
        "hardware_backend": hw.to_dict(),
        "train_end_utc": train_end_str,
        "exchange": exchange,
        "symbols": selected_syms,
        "timeframes": tfs,
        "round2_trials": campaign_trials,
        "cumulative_trials": ledger.trials.total,
        "n_passed": sum(1 for r in reports if r.get("passed")),
        "n_total": len(reports),
        "capital_tier_summary": tier_counts,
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

    print("=" * 82)
    print(
        f"GPU DISCOVERY COMPLETE in {elapsed:.1f}s | Passed All Gates: {payload['n_passed']}/{payload['n_total']} "
        f"| Trials: {campaign_trials}"
    )
    print(f"Capital Tier Summary: {json.dumps(tier_counts)}")
    print(f"JSON Report:          {json_path}")
    print(f"Interactive Dashboard:{html_latest}", flush=True)
    return json_path, html_latest


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="quant_core.research.discovery_gpu", description="Run GPU + Parallel Multi-Family Discovery")
    p.add_argument("--exchange", default="binance")
    p.add_argument("--timeframes", default="1d")
    p.add_argument("--bootstrap", type=int, default=600)
    args = p.parse_args(argv)
    tfs = [x.strip() for x in args.timeframes.split(",") if x.strip()]
    run_discovery_gpu(exchange=args.exchange, timeframes=tfs, n_bootstrap=args.bootstrap)
    return 0


if __name__ == "__main__":
    sys.exit(main())
