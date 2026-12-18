"""CLI for Phase 1 Crypto Data Pipeline (health, sync, audit, reconcile, holdout-status)."""

from __future__ import annotations

import argparse
import datetime as dt
import sys

from ..domain.market_data import MarketType
from .adapters import AdapterError, BinanceAdapter, BybitAdapter
from .holdout_vault import HoldoutVault
from .instruments import load_phase1_universe, normalize_base_symbol
from .quality import (
    audit_funding,
    audit_ohlcv,
    cross_validate_funding,
    cross_validate_ohlcv,
)
from .store import AccessPurpose, ParquetDataStore


def _parse_csv(raw: str | None, default: list[str]) -> list[str]:
    if not raw:
        return default
    return [x.strip() for x in raw.split(",") if x.strip()]


def _make_adapter(name: str):
    key = name.lower()
    if key == "binance":
        return BinanceAdapter()
    if key == "bybit":
        return BybitAdapter()
    raise ValueError(f"Unknown exchange adapter: {name!r}")


def cmd_health(_args: argparse.Namespace) -> int:
    adapters = [BinanceAdapter(), BybitAdapter()]
    ok_all = True
    try:
        for a in adapters:
            h = a.health()
            print(h)
            if not h.available:
                ok_all = False
    finally:
        for a in adapters:
            a.close()
    return 0 if ok_all else 1


def cmd_holdout_status(_args: argparse.Namespace) -> int:
    vault = HoldoutVault()
    print(vault.summary())
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    symbols = [normalize_base_symbol(s) for s in _parse_csv(args.symbols, load_phase1_universe())]
    timeframes = _parse_csv(args.timeframes, ["1h", "4h", "1d"])
    exchanges = [e.lower() for e in _parse_csv(args.exchanges, ["binance", "bybit"])]
    market_types = [MarketType.PERP]
    if args.include_spot:
        market_types.append(MarketType.SPOT)

    end_dt = dt.datetime.now(dt.timezone.utc)
    start_dt = end_dt - dt.timedelta(days=int(args.days))

    store = ParquetDataStore()
    adapters = {ex: _make_adapter(ex) for ex in exchanges}
    errors = 0

    try:
        for ex, adapter in adapters.items():
            print(f"\n=== Syncing {ex.upper()} ({start_dt.date()} -> {end_dt.date()}) ===")
            for sym in symbols:
                for mtype in market_types:
                    for tf in timeframes:
                        try:
                            md = adapter.fetch_ohlcv(
                                sym, tf, market_type=mtype, start=start_dt, end=end_dt
                            )
                            path = store.save_ohlcv(md, exchange=ex)
                            rep = audit_ohlcv(md)
                            flag = "OK" if rep.passed else "WARN"
                            print(
                                f"  [{flag}] {ex} {sym}:{mtype.value} {tf:3s} | "
                                f"rows={len(md):5d} missing={rep.missing_bars_count} -> {path.name}"
                            )
                        except AdapterError as exc:
                            errors += 1
                            print(f"  [ERR] {ex} {sym}:{mtype.value} {tf:3s} | {exc}")

                if args.include_funding:
                    try:
                        fd = adapter.fetch_funding(sym, start=start_dt, end=end_dt)
                        store.save_funding(fd, exchange=ex)
                        frep = audit_funding(fd)
                        flag = "OK" if frep.passed else "WARN"
                        print(
                            f"  [{flag}] {ex} {sym}:funding | "
                            f"rows={len(fd):5d} mean_apr={frep.mean_apr_pct:+.2f}%"
                        )
                    except AdapterError as exc:
                        errors += 1
                        print(f"  [ERR] {ex} {sym}:funding | {exc}")

                if args.include_oi:
                    for tf in timeframes:
                        try:
                            oi = adapter.fetch_open_interest(sym, tf, start=start_dt, end=end_dt)
                            store.save_open_interest(oi, exchange=ex)
                            print(f"  [OK]  {ex} {sym}:oi {tf:3s} | rows={len(oi):5d}")
                        except AdapterError as exc:
                            errors += 1
                            print(f"  [ERR] {ex} {sym}:oi {tf:3s} | {exc}")
    finally:
        for adapter in adapters.values():
            adapter.close()

    print(f"\nSync completed with {errors} error(s).")
    return 0 if errors == 0 else 2


def cmd_audit(args: argparse.Namespace) -> int:
    symbols = [normalize_base_symbol(s) for s in _parse_csv(args.symbols, load_phase1_universe())]
    timeframes = _parse_csv(args.timeframes, ["1h", "4h", "1d"])
    exchange = args.exchange.lower()
    mtype = MarketType(args.market_type.lower())
    store = ParquetDataStore()

    failed = 0
    for sym in symbols:
        for tf in timeframes:
            try:
                md = store.load_ohlcv(
                    sym, tf, exchange=exchange, market_type=mtype, purpose=AccessPurpose.ADMIN
                )
                rep = audit_ohlcv(md)
                tag = "PASS" if rep.passed else "FAIL"
                if not rep.passed:
                    failed += 1
                warn = f" | {'; '.join(rep.warnings)}" if rep.warnings else ""
                print(
                    f"[{tag}] {exchange} {sym}:{mtype.value} {tf:3s} | "
                    f"rows={rep.n_rows} ({rep.start_utc} -> {rep.end_utc}) "
                    f"missing={rep.missing_bars_count} ({rep.missing_ratio:.3%}) "
                    f"max_gap={rep.longest_gap_bars}{warn}"
                )
            except FileNotFoundError:
                print(f"[MISS] {exchange} {sym}:{mtype.value} {tf:3s} not synced yet")
    return 0 if failed == 0 else 1


def cmd_reconcile(args: argparse.Namespace) -> int:
    symbols = [normalize_base_symbol(s) for s in _parse_csv(args.symbols, load_phase1_universe())]
    tf = args.timeframe
    mtype = MarketType(args.market_type.lower())
    store = ParquetDataStore()
    failed = 0

    for sym in symbols:
        try:
            a = store.load_ohlcv(
                sym, tf, exchange="binance", market_type=mtype, purpose=AccessPurpose.ADMIN
            )
            b = store.load_ohlcv(
                sym, tf, exchange="bybit", market_type=mtype, purpose=AccessPurpose.ADMIN
            )
            rep = cross_validate_ohlcv(a, b, max_close_diff_pct=float(args.max_diff_pct))
            tag = "PASS" if rep.passed else "FAIL"
            if not rep.passed:
                failed += 1
            print(
                f"[{tag}] OHLCV {sym}:{mtype.value} {tf:3s} | overlap={rep.overlap_rows} "
                f"only_bin={rep.only_in_primary} only_byb={rep.only_in_secondary} "
                f"med={rep.median_diff:.4f}% p99={rep.p99_diff:.4f}% max={rep.max_diff:.4f}% "
                f"div={rep.divergent_count}"
            )
        except FileNotFoundError as exc:
            print(f"[SKIP] {sym}: {exc}")

        if args.funding:
            try:
                fa = store.load_funding(sym, exchange="binance", purpose=AccessPurpose.ADMIN)
                fb = store.load_funding(sym, exchange="bybit", purpose=AccessPurpose.ADMIN)
                frep = cross_validate_funding(fa, fb)
                ftag = "PASS" if frep.passed else "FAIL"
                print(
                    f"[{ftag}] FUND  {sym} | overlap={frep.overlap_rows} "
                    f"med={frep.median_diff:.2f}bps p99={frep.p99_diff:.2f}bps max={frep.max_diff:.2f}bps"
                )
            except FileNotFoundError:
                pass
    return 0 if failed == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="quant_core.data.cli", description="quant_core Phase 1 data CLI")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("health", help="Check connectivity to Binance and Bybit public APIs")
    sub.add_parser("holdout-status", help="Display HoldoutVault boundaries and burn status")

    ps = sub.add_parser("sync", help="Download and persist OHLCV, funding, and OI to Parquet")
    ps.add_argument("--symbols", default=None, help="Comma-separated base symbols (default: phase1 universe)")
    ps.add_argument("--timeframes", default="1h,4h,1d", help="Comma-separated timeframes")
    ps.add_argument("--exchanges", default="binance,bybit", help="Comma-separated exchanges")
    ps.add_argument("--days", type=int, default=365, help="Lookback days to sync")
    ps.add_argument("--include-spot", action="store_true", help="Also download Spot OHLCV (for basis)")
    ps.add_argument("--include-funding", action="store_true", help="Also download perpetual funding history")
    ps.add_argument("--include-oi", action="store_true", help="Also download open interest history")

    pa = sub.add_parser("audit", help="Audit locally stored Parquet data quality")
    pa.add_argument("--symbols", default=None)
    pa.add_argument("--timeframes", default="1h,4h,1d")
    pa.add_argument("--exchange", default="binance")
    pa.add_argument("--market-type", default="perp")

    pr = sub.add_parser("reconcile", help="Cross-validate Binance vs Bybit OHLCV and funding")
    pr.add_argument("--symbols", default=None)
    pr.add_argument("--timeframe", default="4h")
    pr.add_argument("--market-type", default="perp")
    pr.add_argument("--max-diff-pct", type=float, default=1.0)
    pr.add_argument("--funding", action="store_true")

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "health":
        return cmd_health(args)
    if args.command == "holdout-status":
        return cmd_holdout_status(args)
    if args.command == "sync":
        return cmd_sync(args)
    if args.command == "audit":
        return cmd_audit(args)
    if args.command == "reconcile":
        return cmd_reconcile(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
