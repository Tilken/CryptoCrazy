"""Paper Trading & Virgin Holdout View Payload Loader for the Dashboard & Server API."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..data.holdout_vault import HoldoutVault

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PAPER_DIR = PROJECT_ROOT / "data" / "paper_trading"
DEFAULT_REPORTS_DIR = PROJECT_ROOT / "data" / "reports"


def _read_jsonl(path: Path, max_rows: int | None = None) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if max_rows is not None and len(lines) > max_rows:
        lines = lines[-max_rows:]
    out: list[dict[str, Any]] = []
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        try:
            out.append(json.loads(ln))
        except json.JSONDecodeError:
            continue
    return out


def _load_book(book_dir: Path) -> dict[str, Any] | None:
    state_path = book_dir / "state.json"
    if not state_path.exists():
        return None
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except Exception:
        return None

    eq_rows = _read_jsonl(book_dir / "equity_log.jsonl", max_rows=1000)
    fills = _read_jsonl(book_dir / "fills.jsonl", max_rows=300)

    init_cap = float(state.get("initial_capital_usd", 10_000.0))
    cash = float(state.get("cash_usd", init_cap))
    positions_map = state.get("positions") or {}
    unrealized = sum(float(p.get("unrealized_pnl_usd", 0.0)) for p in positions_map.values())
    equity = cash + unrealized
    peak = max(float(state.get("peak_equity_usd", equity)), equity, 1e-12)
    hwm_dd = max(0.0, (peak - equity) / peak * 100.0)
    gross = sum(abs(float(p.get("notional_usd", 0.0))) for p in positions_map.values()) / max(equity, 1e-12)
    net = sum(float(p.get("notional_usd", 0.0)) for p in positions_map.values()) / max(equity, 1e-12)

    last_eq = eq_rows[-1] if eq_rows else {}
    dates = [str(r.get("timestamp_utc", ""))[:10] for r in eq_rows]
    equities = [round(float(r.get("equity_usd", init_cap)), 2) for r in eq_rows]
    dds = [-round(float(r.get("hwm_drawdown_pct", 0.0)), 4) for r in eq_rows]

    return {
        "run_name": str(state.get("run_name", book_dir.name)),
        "initial_capital_usd": round(init_cap, 2),
        "cash_usd": round(cash, 2),
        "equity_usd": round(equity, 2),
        "peak_equity_usd": round(peak, 2),
        "net_pnl_usd": round(equity - init_cap, 2),
        "return_pct": round((equity / max(init_cap, 1e-12) - 1.0) * 100.0, 4),
        "realized_pnl_usd": round(float(state.get("realized_pnl_usd", 0.0)), 2),
        "unrealized_pnl_usd": round(unrealized, 2),
        "hwm_drawdown_pct": round(hwm_dd, 4),
        "gross_exposure": round(gross, 4),
        "net_exposure": round(net, 4),
        "cumulative_fees_usd": round(float(state.get("cumulative_fees_usd", 0.0)), 4),
        "cumulative_slippage_usd": round(float(state.get("cumulative_slippage_usd", 0.0)), 4),
        "cumulative_funding_usd": round(float(state.get("cumulative_funding_usd", 0.0)), 4),
        "risk_tier": str(last_eq.get("risk_tier", "NORMAL")),
        "last_updated_utc": str(last_eq.get("timestamp_utc", state.get("last_day_str", ""))),
        "n_positions": len(positions_map),
        "n_fills_total": int(state.get("fill_seq", len(fills))),
        "positions": sorted(positions_map.values(), key=lambda x: (str(x.get("symbol", "")), str(x.get("market_type", "")))),
        "equity_curve": {
            "dates": dates,
            "equity_usd": equities,
            "drawdown_pct": dds,
        },
        "fills": fills,
    }


def load_paper_trading_payload(
    *,
    paper_dir: Path | None = None,
    reports_dir: Path | None = None,
) -> dict[str, Any]:
    """Load all persisted Paper Trading books, latest Holdout verdict, and HoldoutVault status."""
    pdir = paper_dir or DEFAULT_PAPER_DIR
    rdir = reports_dir or DEFAULT_REPORTS_DIR

    books: list[dict[str, Any]] = []
    if pdir.exists():
        for sub in sorted(pdir.iterdir()):
            if sub.is_dir():
                b = _load_book(sub)
                if b is not None:
                    books.append(b)

    # Put live_paper_* books first so the live daily book is selected by default
    books.sort(key=lambda b: (0 if b["run_name"].startswith("live_") else 1, b["run_name"]))

    holdout_eval: dict[str, Any] | None = None
    if rdir.exists():
        hfiles = sorted(rdir.glob("holdout_final_eval_*.json"), reverse=True)
        if hfiles:
            try:
                holdout_eval = json.loads(hfiles[0].read_text(encoding="utf-8"))
            except Exception:
                holdout_eval = None

    vault_windows: list[dict[str, Any]] = []
    try:
        vault = HoldoutVault()
        for w in vault.windows.values():
            d = w.to_yaml_dict()
            d["n_hashes"] = len(d.get("hashes") or {})
            d.pop("hashes", None)
            vault_windows.append(d)
    except Exception:
        pass

    return {
        "books": books,
        "holdout_eval": holdout_eval,
        "holdout_vault_windows": vault_windows,
    }
