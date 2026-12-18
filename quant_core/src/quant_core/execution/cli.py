"""CLI for Deterministic Paper Trading & Single-Shot Virgin Holdout Evaluation.

Commands:
  * ``python -m quant_core.execution.cli status [--run-name ...]``
  * ``python -m quant_core.execution.cli paper-step [--run-name ...] [--blend]``
  * ``python -m quant_core.execution.cli eval-holdout`` (requires QUANT_UNLOCK_HOLDOUT=1)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..data.store import AccessPurpose, ParquetDataStore
from ..domain.market_data import MarketType
from ..research.overnight import _attach_funding_column
from ..strategies import FundingCarryStrategy
from ..strategies.round4 import XSCarryMomentumV4Strategy
from ..validation.simulator import align_funding_to_bars
from .engine import DeterministicExecutionEngine, FrozenPortfolioSpec
from .holdout_eval import run_final_holdout_evaluation
from .paper_broker import DEFAULT_PAPER_DIR, DeterministicPaperBroker


def cmd_status(args: argparse.Namespace) -> int:
    run_dir = DEFAULT_PAPER_DIR / args.run_name
    state_path = run_dir / "state.json"
    if not state_path.exists():
        print(f"No paper trading state found for run '{args.run_name}' ({state_path}).")
        return 1
    raw = json.loads(state_path.read_text(encoding="utf-8"))
    print(json.dumps(raw, indent=2))
    return 0


def cmd_paper_step(args: argparse.Namespace) -> int:
    """Run one deterministic daily paper-trading step on the latest closed Binance bar."""
    spec = FrozenPortfolioSpec(
        name=args.run_name,
        carry_sleeve_weight=0.70 if args.blend else 1.0,
        xs_sleeve_weight=0.30 if args.blend else 0.0,
    )
    store = ParquetDataStore()
    symbols = list(spec.symbols)
    perp_map = {}
    spot_map = {}
    fund_map = {}
    for sym in symbols:
        p_df = store.load_ohlcv(sym, "1d", exchange=args.exchange, market_type=MarketType.PERP, purpose=AccessPurpose.ADMIN).df
        s_df = store.load_ohlcv(sym, "1d", exchange=args.exchange, market_type=MarketType.SPOT, purpose=AccessPurpose.ADMIN).df
        f_df = store.load_funding(sym, exchange=args.exchange, purpose=AccessPurpose.ADMIN).df
        perp_map[sym] = _attach_funding_column(p_df, f_df)
        spot_map[sym] = s_df
        fund_map[sym] = f_df

    common_idx = next(iter(perp_map.values())).index
    for df_s in perp_map.values():
        common_idx = common_idx.intersection(df_s.index)
    common_idx = common_idx.sort_values()
    aligned_perp = {s: perp_map[s].loc[common_idx] for s in symbols}
    latest_ts = common_idx[-1]

    carry_strat = FundingCarryStrategy()
    carry_cfg = {
        "lookback_periods": int(spec.carry_params["lookback_periods"]),
        "entry_threshold": float(spec.carry_params["entry_threshold"]),
        "exit_threshold": float(spec.carry_params["exit_threshold"]),
        "allow_reverse": bool(spec.carry_params["allow_reverse"]),
    }
    xs_signals = (
        XSCarryMomentumV4Strategy().generate_signals(aligned_perp, dict(spec.xs_params))
        if spec.xs_sleeve_weight > 0
        else {}
    )

    cap_eff = float(spec.carry_params["capital_efficiency"])
    n_syms = len(symbols)
    prices: dict[str, float] = {}
    vols: dict[str, float] = {}
    frates: dict[str, float] = {}
    targets: dict[str, float] = {}

    for sym in symbols:
        p_row = aligned_perp[sym].loc[latest_ts]
        p_px = float(p_row["close"])
        s_px = float(spot_map[sym].loc[latest_ts, "close"]) if latest_ts in spot_map[sym].index else p_px
        prices[f"{sym}:perp"] = p_px
        prices[f"{sym}:spot"] = s_px
        prices[sym] = p_px
        vols[sym] = float((p_row["high"] - p_row["low"]) / max(p_px, 1e-12))
        arr_f = align_funding_to_bars(common_idx[-5:], fund_map[sym], 86400)
        frates[sym] = float(arr_f[-1]) if len(arr_f) else 0.0

        c_pos = carry_strat.generate_signals(fund_map[sym], carry_cfg)
        c_sig = float(c_pos.iloc[-1]) if len(c_pos) else 0.0
        c_w = spec.carry_sleeve_weight * c_sig * (cap_eff / n_syms)
        xs_w = spec.xs_sleeve_weight * float(xs_signals[sym].loc[latest_ts]) if sym in xs_signals else 0.0
        targets[f"{sym}:spot"] = c_w
        targets[f"{sym}:perp"] = -c_w + xs_w

    broker = DeterministicPaperBroker(
        run_name=args.run_name,
        initial_capital_usd=float(args.capital),
        load_existing=True,
    )
    engine = DeterministicExecutionEngine(broker, rebalance_band=0.015)
    report = engine.step(
        timestamp=latest_ts,
        target_weights=targets,
        prices=prices,
        funding_rates=frates,
        bar_volatilities=vols,
        strategy_tag=spec.name,
        persist=True,
    )
    print(json.dumps(report.to_dict(), indent=2))
    return 0


def cmd_eval_holdout(args: argparse.Namespace) -> int:
    run_final_holdout_evaluation(
        window_id=args.window_id,
        exchange=args.exchange,
        burn_window=not args.no_burn,
        initial_capital_usd=float(args.capital),
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="quant_core.execution.cli", description="Deterministic Execution & Paper Trading CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    ps = sub.add_parser("status", help="Show persisted paper trading account state")
    ps.add_argument("--run-name", default="live_paper_carry_pm")
    ps.set_defaults(func=cmd_status)

    pp = sub.add_parser("paper-step", help="Execute one deterministic daily paper-trading step")
    pp.add_argument("--run-name", default="live_paper_carry_pm")
    pp.add_argument("--exchange", default="binance")
    pp.add_argument("--capital", type=float, default=10_000.0)
    pp.add_argument("--blend", action="store_true", help="Include 30%% shadow xs_carry_momentum_v4 sleeve")
    pp.set_defaults(func=cmd_paper_step)

    ph = sub.add_parser("eval-holdout", help="Run single-shot final virgin holdout evaluation (QUANT_UNLOCK_HOLDOUT=1)")
    ph.add_argument("--window-id", default="quant_core_phase1_virgin_v1")
    ph.add_argument("--exchange", default="binance")
    ph.add_argument("--capital", type=float, default=10_000.0)
    ph.add_argument("--no-burn", action="store_true", help="Dry-run without burning window (for testing only)")
    ph.set_defaults(func=cmd_eval_holdout)

    args = p.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
