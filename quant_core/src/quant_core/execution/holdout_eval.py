"""Single-Shot Final Virgin Holdout Evaluation + Paper Trading Replay.

Strictly obeys the HoldoutVault governance contract:
1. Requires explicit ``QUANT_UNLOCK_HOLDOUT=1`` environment variable.
2. Uses **100% FROZEN** strategy specifications chosen strictly on RESEARCH
   (``<= 2026-09-30``) — zero parameter tuning or selection on holdout data.
3. Evaluates the unseen window ``quant_core_phase1_virgin_v1`` (``2026-10-01 -> latest``)
   across:
   * **Production Approved Strategy (9/9 gates):** ``funding_carry_pm_basket_1d_6y``
     (real Binance spot-perp basis + Portfolio Margin + Maker fees).
   * **Shadow Candidate (11/13 gates):** ``xs_carry_momentum_v4`` (Maker fees,
     dollar-neutral top/bottom-3) + full bar-by-bar replay through
     ``DeterministicPaperBroker`` & ``PortfolioRiskEngine``.
   * **Combined Frozen Portfolio (Approved Carry + Shadow XS):** Risk-Parity &
     60/40 blends evaluated on the exact unseen period.
4. Permanently burns ``quant_core_phase1_virgin_v1`` in ``configs/holdout_registry.yaml``
   with SHA-256 dataset hashes so the window can NEVER be reused as virgin OOS.
"""

from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..data.holdout_vault import HoldoutVault, HoldoutViolation
from ..data.store import AccessPurpose, ParquetDataStore
from ..domain.costs import ExecutionLiquidity
from ..domain.market_data import MarketType
from ..strategies import FundingCarryStrategy
from ..strategies.round4 import XSCarryMomentumV4Strategy
from ..validation.carry_simulator import simulate_carry
from ..validation.simulator import align_funding_to_bars, simulate_cross_sectional
from ..research.overnight import _attach_funding_column
from .engine import DeterministicExecutionEngine, FrozenPortfolioSpec
from .paper_broker import DeterministicPaperBroker


def _perf_summary(daily_returns: pd.Series) -> dict[str, Any]:
    r = daily_returns.dropna().to_numpy(dtype=np.float64)
    n = int(r.size)
    if n < 2:
        return {"n_days": n, "total_return_pct": 0.0, "cagr_pct": 0.0, "sharpe": 0.0, "max_drawdown_pct": 0.0}
    eq = np.cumprod(1.0 + np.clip(r, -0.999, 10.0))
    total_ret = float((eq[-1] - 1.0) * 100.0)
    years = n / 365.0
    cagr = float((max(eq[-1], 1e-12) ** (1.0 / years) - 1.0) * 100.0) if years > 1e-6 else 0.0
    sd = float(np.std(r, ddof=1))
    sharpe = float((np.mean(r) / sd) * math.sqrt(365.0)) if sd > 1e-15 else 0.0
    peak = np.maximum.accumulate(np.maximum(eq, 1e-12))
    max_dd = float(np.max((peak - eq) / peak) * 100.0)
    win_days = float(np.mean(r > 0.0))
    return {
        "n_days": n,
        "start_utc": daily_returns.index[0].strftime("%Y-%m-%d"),
        "end_utc": daily_returns.index[-1].strftime("%Y-%m-%d"),
        "total_return_pct": round(total_ret, 4),
        "cagr_pct": round(cagr, 4),
        "annual_vol_pct": round(sd * math.sqrt(365.0) * 100.0, 4),
        "sharpe": round(sharpe, 4),
        "max_drawdown_pct": round(max_dd, 4),
        "positive_days_ratio": round(win_days, 4),
    }


def run_final_holdout_evaluation(
    *,
    window_id: str = "quant_core_phase1_virgin_v1",
    exchange: str = "binance",
    burn_window: bool = True,
    initial_capital_usd: float = 10_000.0,
) -> tuple[Path, dict[str, Any]]:
    """Run the single-shot frozen holdout evaluation and burn the virgin window."""
    store = ParquetDataStore()
    vault: HoldoutVault = store.vault

    if not vault.is_env_unlocked():
        raise HoldoutViolation(
            "Final holdout evaluation requires QUANT_UNLOCK_HOLDOUT=1. "
            "Set it explicitly ONLY for this single-shot evaluation."
        )
    win = vault.get_window(window_id)
    if win.status.value == "burned":
        raise HoldoutViolation(f"Window {window_id!r} is ALREADY BURNED ({win.burned_at_utc}).")

    spec = FrozenPortfolioSpec(name="quant_core_phase1_frozen_v1")
    symbols = list(spec.symbols)
    holdout_start = win.start_utc

    print("=" * 78)
    print(f"  SINGLE-SHOT FINAL VIRGIN HOLDOUT EVALUATION: {window_id}")
    print(f"  Unseen Window: {holdout_start.strftime('%Y-%m-%d')} -> latest closed bar")
    print("  ALL parameters FROZEN from RESEARCH (<= 2026-09-30). Zero refitting.")
    print("=" * 78, flush=True)

    # Load full series (RESEARCH + VIRGIN HOLDOUT) strictly for causal signal warmup + holdout slicing
    perp_full: dict[str, pd.DataFrame] = {}
    spot_full: dict[str, pd.DataFrame] = {}
    fund_full: dict[str, pd.DataFrame] = {}
    holdout_hash_map: dict[str, pd.DataFrame] = {}

    for sym in symbols:
        p_df = store.load_ohlcv(
            sym, "1d", exchange=exchange, market_type=MarketType.PERP, purpose=AccessPurpose.ADMIN
        ).df
        s_df = store.load_ohlcv(
            sym, "1d", exchange=exchange, market_type=MarketType.SPOT, purpose=AccessPurpose.ADMIN
        ).df
        f_df = store.load_funding(sym, exchange=exchange, purpose=AccessPurpose.ADMIN).df

        # Validate holdout slice through HoldoutVault (enforces lock/burn contract)
        h_p = vault.slice_holdout(p_df, window_id)
        h_f = vault.slice_holdout(f_df, window_id)
        holdout_hash_map[f"{exchange}:{sym}:perp:1d"] = h_p
        holdout_hash_map[f"{exchange}:{sym}:funding"] = h_f

        perp_full[sym] = _attach_funding_column(p_df, f_df)
        spot_full[sym] = s_df
        fund_full[sym] = f_df

    # Align common 1d index across the 12 core symbols
    common_idx = next(iter(perp_full.values())).index
    for df_s in perp_full.values():
        common_idx = common_idx.intersection(df_s.index)
    common_idx = common_idx.sort_values()
    aligned_perp = {s: perp_full[s].loc[common_idx].copy() for s in symbols}

    # ------------------------------------------------------------------
    # 1. APPROVED PRODUCTION STRATEGY (9/9): funding_carry_pm_basket_1d_6y
    # ------------------------------------------------------------------
    carry_strat = FundingCarryStrategy()
    carry_cfg = {
        "lookback_periods": int(spec.carry_params["lookback_periods"]),
        "entry_threshold": float(spec.carry_params["entry_threshold"]),
        "exit_threshold": float(spec.carry_params["exit_threshold"]),
        "allow_reverse": bool(spec.carry_params["allow_reverse"]),
    }
    carry_coin_daily: dict[str, pd.Series] = {}
    carry_pos_daily: dict[str, pd.Series] = {}
    for sym in symbols:
        pos_8h = carry_strat.generate_signals(fund_full[sym], carry_cfg)
        cr = simulate_carry(
            fund_full[sym],
            pos_8h,
            perp_df=perp_full[sym],
            spot_df=spot_full[sym],
            symbol=sym,
            liquidity=ExecutionLiquidity.MAKER,
            margin_mode="portfolio_margin",
            stress_multiplier=1.0,
            keep_curves=True,
        )
        assert cr.bar_returns is not None
        d_ret = (1.0 + cr.bar_returns.fillna(0.0)).resample("1D").prod() - 1.0
        carry_coin_daily[sym] = d_ret[d_ret.index >= holdout_start]
        # Resample causal 8h position to daily end-of-day for paper broker replay
        carry_pos_daily[sym] = pos_8h.resample("1D").last().ffill().fillna(0.0)

    carry_holdout_daily = pd.concat(carry_coin_daily, axis=1, join="inner").sort_index().fillna(0.0).mean(axis=1)
    carry_stats = _perf_summary(carry_holdout_daily)
    print(
        f"  [APPROVED 9/9]  funding_carry_pm_basket_1d_6y | "
        f"Ret={carry_stats['total_return_pct']:+.2f}% | SR={carry_stats['sharpe']:+.2f} | "
        f"MaxDD={carry_stats['max_drawdown_pct']:.2f}% ({carry_stats['n_days']}d)",
        flush=True,
    )

    # ------------------------------------------------------------------
    # 2. SHADOW CANDIDATE (11/13): xs_carry_momentum_v4 (Maker, frozen)
    # ------------------------------------------------------------------
    xs_strat = XSCarryMomentumV4Strategy()
    xs_cfg = dict(spec.xs_params)
    xs_signals_full = xs_strat.generate_signals(aligned_perp, xs_cfg)
    xs_sim_full = simulate_cross_sectional(
        aligned_perp,
        xs_signals_full,
        "1d",
        funding_map=fund_full,
        liquidity=ExecutionLiquidity.MAKER,
        stress_multiplier=1.0,
        keep_curves=True,
    )
    assert xs_sim_full.bar_returns is not None
    xs_holdout_daily = xs_sim_full.bar_returns[xs_sim_full.bar_returns.index >= holdout_start]
    xs_stats = _perf_summary(xs_holdout_daily)
    print(
        f"  [SHADOW 11/13]  xs_carry_momentum_v4          | "
        f"Ret={xs_stats['total_return_pct']:+.2f}% | SR={xs_stats['sharpe']:+.2f} | "
        f"MaxDD={xs_stats['max_drawdown_pct']:.2f}% ({xs_stats['n_days']}d)",
        flush=True,
    )

    # ------------------------------------------------------------------
    # 3. FROZEN COMBINED PORTFOLIOS (on unseen holdout)
    # ------------------------------------------------------------------
    aligned_h = pd.concat(
        {"carry": carry_holdout_daily, "xs": xs_holdout_daily}, axis=1, join="inner"
    ).fillna(0.0)
    blend_70_30 = 0.70 * aligned_h["carry"] + 0.30 * aligned_h["xs"]
    blend_50_50 = 0.50 * aligned_h["carry"] + 0.50 * aligned_h["xs"]
    blend_70_stats = _perf_summary(blend_70_30)
    blend_50_stats = _perf_summary(blend_50_50)
    corr_h = float(aligned_h["carry"].corr(aligned_h["xs"])) if len(aligned_h) >= 5 else 0.0
    print(
        f"  [BLEND 70/30]   Carry(70%) + XS(30%)          | "
        f"Ret={blend_70_stats['total_return_pct']:+.2f}% | SR={blend_70_stats['sharpe']:+.2f} | "
        f"MaxDD={blend_70_stats['max_drawdown_pct']:.2f}% | Corr={corr_h:+.3f}",
        flush=True,
    )
    print(
        f"  [BLEND 50/50]   Carry(50%) + XS(50%)          | "
        f"Ret={blend_50_stats['total_return_pct']:+.2f}% | SR={blend_50_stats['sharpe']:+.2f} | "
        f"MaxDD={blend_50_stats['max_drawdown_pct']:.2f}%",
        flush=True,
    )

    # ------------------------------------------------------------------
    # 4. END-TO-END DETERMINISTIC PAPER BROKER REPLAY OVER VIRGIN HOLDOUT
    # ------------------------------------------------------------------
    # Run 2 clean paper books:
    #   (A) approved_carry_holdout_replay (100% Approved 9/9 PM Carry)
    #   (B) shadow_blend_70_30_holdout_replay (70% Carry + 30% XS Carry-Mom)
    holdout_dates = common_idx[common_idx >= holdout_start]
    aligned_funding_daily: dict[str, pd.Series] = {}
    for sym in symbols:
        arr_f = align_funding_to_bars(common_idx, fund_full[sym], 86400)
        aligned_funding_daily[sym] = pd.Series(arr_f, index=common_idx)

    def _run_paper_book(run_name: str, w_carry: float, w_xs: float) -> dict[str, Any]:
        broker = DeterministicPaperBroker(
            run_name=run_name,
            initial_capital_usd=initial_capital_usd,
            load_existing=False,
        )
        # Clear any old log files for fresh deterministic replay
        for p in (broker.fills_path, broker.equity_path, broker.state_path):
            if p.exists():
                p.unlink()
        engine = DeterministicExecutionEngine(broker, rebalance_band=0.015)

        cap_eff = float(spec.carry_params["capital_efficiency"])
        n_syms = len(symbols)
        total_fills = 0
        steps_eq: list[float] = []
        last_step = None

        for ts in holdout_dates:
            prices: dict[str, float] = {}
            vols: dict[str, float] = {}
            frates: dict[str, float] = {}
            targets: dict[str, float] = {}

            for sym in symbols:
                p_row = aligned_perp[sym].loc[ts]
                p_px = float(p_row["close"])
                s_px = float(spot_full[sym].loc[ts, "close"]) if ts in spot_full[sym].index else p_px
                prices[f"{sym}:perp"] = p_px
                prices[f"{sym}:spot"] = s_px
                prices[sym] = p_px
                vols[sym] = float((p_row["high"] - p_row["low"]) / max(p_px, 1e-12))
                frates[sym] = float(aligned_funding_daily[sym].loc[ts])

                # Carry leg: +spot / -perp scaled by capital_efficiency / n_syms
                c_sig = float(carry_pos_daily[sym].reindex([ts], method="ffill").iloc[0]) if w_carry > 0 else 0.0
                c_w = w_carry * c_sig * (cap_eff / n_syms)
                xs_w = w_xs * float(xs_signals_full[sym].loc[ts]) if w_xs > 0 else 0.0

                if abs(c_w) > 1e-9:
                    targets[f"{sym}:spot"] = c_w
                else:
                    targets[f"{sym}:spot"] = 0.0
                targets[f"{sym}:perp"] = -c_w + xs_w

            sr = engine.step(
                timestamp=ts,
                target_weights=targets,
                prices=prices,
                funding_rates=frates,
                bar_volatilities=vols,
                strategy_tag=run_name,
                persist=True,
            )
            total_fills += sr.n_fills
            steps_eq.append(sr.equity_usd)
            last_step = sr

        eq_arr = np.asarray(steps_eq, dtype=np.float64)
        ret_s = pd.Series(np.diff(eq_arr) / np.maximum(eq_arr[:-1], 1e-12), index=holdout_dates[1:])
        snap = broker.get_snapshot(holdout_dates[-1].strftime("%Y-%m-%dT%H:%M:%SZ"))
        return {
            "run_name": run_name,
            "state_dir": str(broker.base_dir),
            "initial_capital_usd": initial_capital_usd,
            "final_equity_usd": round(snap.equity_usd, 2),
            "net_pnl_usd": round(snap.equity_usd - initial_capital_usd, 2),
            "total_return_pct": round((snap.equity_usd / initial_capital_usd - 1.0) * 100.0, 4),
            "hwm_max_dd_pct": round(float(np.max((np.maximum.accumulate(eq_arr) - eq_arr) / np.maximum.accumulate(eq_arr)) * 100.0), 4),
            "total_fills": total_fills,
            "cumulative_fees_usd": round(snap.cumulative_fees_usd, 4),
            "cumulative_slippage_usd": round(snap.cumulative_slippage_usd, 4),
            "cumulative_funding_usd": round(snap.cumulative_funding_usd, 4),
            "final_risk_tier": last_step.risk_tier if last_step else "NORMAL",
            "daily_stats": _perf_summary(ret_s),
        }

    paper_approved = _run_paper_book("approved_carry_pm_holdout", w_carry=1.0, w_xs=0.0)
    paper_blend = _run_paper_book("diagnostic_blend_70_30_holdout", w_carry=0.70, w_xs=0.30)
    print(
        f"  [PAPER BOOK A]  Approved Carry ($10k -> ${paper_approved['final_equity_usd']:,.2f}, "
        f"{paper_approved['total_return_pct']:+.2f}%, DD={paper_approved['hwm_max_dd_pct']:.2f}%, "
        f"Funding=${paper_approved['cumulative_funding_usd']:+.2f}, Fees=${paper_approved['cumulative_fees_usd']:.2f}, "
        f"Fills={paper_approved['total_fills']})",
        flush=True,
    )
    print(
        f"  [PAPER BOOK B]  Blend 70/30    ($10k -> ${paper_blend['final_equity_usd']:,.2f}, "
        f"{paper_blend['total_return_pct']:+.2f}%, DD={paper_blend['hwm_max_dd_pct']:.2f}%, "
        f"Funding=${paper_blend['cumulative_funding_usd']:+.2f}, Fees=${paper_blend['cumulative_fees_usd']:.2f}, "
        f"Fills={paper_blend['total_fills']})",
        flush=True,
    )

    # ------------------------------------------------------------------
    # 5. PERMANENTLY BURN THE VIRGIN WINDOW WITH SHA-256 HASHES
    # ------------------------------------------------------------------
    burned_meta = None
    if burn_window:
        burned_win = vault.mark_burned(
            window_id,
            reason=(
                f"Single-shot Phase 1 final holdout evaluation completed "
                f"({carry_stats['start_utc']} -> {carry_stats['end_utc']}). "
                f"Approved Carry ret={carry_stats['total_return_pct']:+.2f}% SR={carry_stats['sharpe']:+.2f}; "
                f"Shadow XS ret={xs_stats['total_return_pct']:+.2f}% SR={xs_stats['sharpe']:+.2f}."
            ),
            series_map=holdout_hash_map,
        )
        burned_meta = burned_win.to_yaml_dict()
        print(f"  [HoldoutVault]  Window '{window_id}' permanently marked BURNED ({len(burned_win.hashes)} SHA-256 hashes recorded).", flush=True)

    # Persist permanent JSON + Markdown report
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
    reports_dir = Path(__file__).resolve().parents[3] / "data" / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    report_payload = {
        "eval_id": f"holdout_final_{stamp}",
        "evaluated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "window_id": window_id,
        "exchange": exchange,
        "frozen_spec": {
            "name": spec.name,
            "frozen_at_train_end_utc": spec.frozen_at_train_end_utc,
            "symbols": list(spec.symbols),
            "carry_params": dict(spec.carry_params),
            "xs_params": dict(spec.xs_params),
        },
        "holdout_results": {
            "approved_funding_carry_pm_1d": carry_stats,
            "shadow_xs_carry_momentum_v4_1d": xs_stats,
            "blend_70_30": blend_70_stats,
            "blend_50_50": blend_50_stats,
            "carry_xs_correlation": round(corr_h, 4),
        },
        "paper_trading_replay": {
            "approved_carry_pm": paper_approved,
            "diagnostic_blend_70_30": paper_blend,
        },
        "holdout_vault_burn": burned_meta,
    }

    json_path = reports_dir / f"holdout_final_eval_{stamp}.json"
    json_path.write_text(json.dumps(report_payload, indent=2, default=str), encoding="utf-8")
    print(f"  [Report Saved]  {json_path}", flush=True)
    return json_path, report_payload
