"""
Walk-forward recente (rolling 7d) sobre os últimos 60 dias para cada genome
validado (BTC×3 + ETH×2). Não bloqueia operação — só análise.

Gate proposto: P&L > -2.0% em ≥ 70% das janelas → "passa no gate recente".

Output: results/wf_recente_analysis_20260525.json
"""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.evolution.core.genome import StrategyGenome  # noqa: E402
from backend.api.routes.backtest import _backtest_single_genome, _genome_from_dict  # noqa: E402
from backend.core.data.central import get_klines_central  # noqa: E402

# ── Config ─────────────────────────────────────────────────────────────────────
TOTAL_DAYS = 60
WINDOW_DAYS = 7
TIMEFRAME = "5m"
CAPITAL = 10000.0
POSITION_SIZE = 100.0
GATE_MAX_LOSS_PCT = -2.0
GATE_MIN_SURVIVAL_RATE = 0.70

JSON_FILES = [
    ROOT / "results" / "genomes_btc_a0eb350f_1779339816.json",
    ROOT / "results" / "genomes_eth_06378c01_1779647328.json",
]
OUT_JSON = ROOT / "results" / "wf_recente_analysis_20260525.json"


def load_genomes(paths):
    out = []
    for jp in paths:
        if not jp.exists(): continue
        d = json.loads(jp.read_text())
        sym = d["symbol"]; evo_short = d["evo_task_id"][:8]
        v = d.get("validation") or {}
        vr_by_id = {r["genome_id"]: r for r in (v.get("results") or [])}
        for rank, g in enumerate(d["top_genomes"], start=1):
            gid = g["genome_id"]
            vr = vr_by_id.get(gid)
            if not vr or not vr.get("overall_passes"): continue
            out.append({
                "name": f"{sym[:3]}_{evo_short}_top{rank}",
                "symbol": sym, "genome_id": gid, "genome_short": gid[:8],
                "rank": rank, "genome_dict": g["genome"],
                "orig_sortino": g.get("sortino"), "orig_sharpe": g.get("sharpe"),
            })
    return out


async def run_wf(bot, dfs):
    """Para cada bot, splita 60d em janelas de 7d sem sobreposição
    (e.g. ~8 janelas) e roda backtest em cada uma."""
    sym = bot["symbol"]
    df = dfs[sym]
    if df is None or df.empty:
        return {"error": "no data"}

    # 60d * 24h * 12 (5m bars) = 17280 candles; janelas de 7d = 2016 candles
    bars_per_window = WINDOW_DAYS * 24 * 12
    total_bars = TOTAL_DAYS * 24 * 12
    df_recent = df.iloc[-total_bars:] if len(df) > total_bars else df

    windows = []
    n = len(df_recent)
    for start in range(0, n - bars_per_window + 1, bars_per_window):
        end = start + bars_per_window
        sub = df_recent.iloc[start:end]
        if len(sub) < bars_per_window * 0.5: continue
        try:
            genome = _genome_from_dict(bot["genome_dict"])
            r = _backtest_single_genome(
                genome=genome, df=sub.copy(),
                capital=CAPITAL, position_size=POSITION_SIZE, timeframe=TIMEFRAME,
            )
            ec = r.get("equity_curve") or []
            trades = r.get("trades") or []
            final_cap = float(r.get("capital_final", CAPITAL))
            pnl_pct = (final_cap - CAPITAL) / CAPITAL * 100.0
            # Sharpe simplificado por janela
            sharpe = 0.0
            if ec and len(ec) >= 3:
                eqs = np.array([p["equity"] for p in ec], dtype=float)
                rets = np.diff(np.log(eqs + 1e-12))
                if len(rets) > 1 and np.std(rets) > 1e-12:
                    sharpe = float(np.mean(rets) / np.std(rets) * np.sqrt(252 * 24 * 12))
            # Max DD por janela
            eq_vals = [p["equity"] for p in ec] or [CAPITAL]
            peak = eq_vals[0]; max_dd_pct = 0.0
            for v in eq_vals:
                peak = max(peak, v)
                if peak > 0:
                    max_dd_pct = max(max_dd_pct, (peak - v) / peak * 100.0)
            wins = sum(1 for t in trades if t.get("pnl", 0) > 0)
            win_rate = (wins / len(trades) * 100.0) if trades else 0.0
            windows.append({
                "window_idx": len(windows),
                "start": sub.index[0].isoformat(),
                "end": sub.index[-1].isoformat(),
                "trades": len(trades),
                "pnl_pct": round(pnl_pct, 4),
                "sharpe": round(sharpe, 4),
                "max_dd_pct": round(max_dd_pct, 4),
                "win_rate": round(win_rate, 2),
                "final_cap": round(final_cap, 2),
            })
        except Exception as e:
            windows.append({"window_idx": len(windows), "error": str(e)})
    return {"windows": windows}


def aggregate(windows):
    valid = [w for w in windows if "pnl_pct" in w]
    if not valid:
        return {"n_windows": 0, "pass_gate": False}
    pnls = [w["pnl_pct"] for w in valid]
    sharpes = [w["sharpe"] for w in valid]
    dds = [w["max_dd_pct"] for w in valid]
    survival = sum(1 for p in pnls if p > GATE_MAX_LOSS_PCT)
    survival_rate = survival / len(pnls)
    return {
        "n_windows": len(valid),
        "pnl_pct_mean": round(float(np.mean(pnls)), 4),
        "pnl_pct_median": round(float(np.median(pnls)), 4),
        "pnl_pct_min": round(float(np.min(pnls)), 4),
        "pnl_pct_max": round(float(np.max(pnls)), 4),
        "sharpe_mean": round(float(np.mean(sharpes)), 4),
        "max_dd_pct_max": round(float(np.max(dds)), 4),
        "n_windows_survived": int(survival),
        "survival_rate": round(survival_rate, 4),
        "pass_gate": survival_rate >= GATE_MIN_SURVIVAL_RATE,
    }


async def main():
    bots = load_genomes(JSON_FILES)
    print(f"== {len(bots)} bots para WF recente ==")
    for b in bots: print(f"  {b['name']}")

    # Carrega dados (cache)
    syms = sorted({b["symbol"] for b in bots})
    dfs = {}
    print(f"\n== Carregando klines {TIMEFRAME} {TOTAL_DAYS}d para {syms} ==")
    for s in syms:
        df = await get_klines_central(s, TIMEFRAME, TOTAL_DAYS, ensure_download=False)
        if df is None or df.empty:
            df = await get_klines_central(s, TIMEFRAME, TOTAL_DAYS, ensure_download=True)
        dfs[s] = df
        if df is not None: print(f"  {s}: {len(df)} candles, {df.index[0]} -> {df.index[-1]}")

    # Per-bot WF
    results = []
    for b in bots:
        print(f"\n-- WF {b['name']} ({b['symbol']}) --")
        wf = await run_wf(b, dfs)
        agg = aggregate(wf.get("windows", []))
        print(f"   {agg['n_windows']} janelas, mean_pnl={agg.get('pnl_pct_mean')}%, "
              f"survival={agg.get('n_windows_survived')}/{agg['n_windows']} "
              f"({agg.get('survival_rate', 0)*100:.0f}%), gate={agg['pass_gate']}")
        results.append({
            "name": b["name"], "symbol": b["symbol"],
            "genome_id": b["genome_id"], "rank": b["rank"],
            "orig_sortino": b["orig_sortino"], "orig_sharpe": b["orig_sharpe"],
            "wf_windows": wf.get("windows", []),
            "aggregate": agg,
        })

    out = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "config": {
            "total_days": TOTAL_DAYS, "window_days": WINDOW_DAYS,
            "timeframe": TIMEFRAME, "capital": CAPITAL,
            "gate_max_loss_pct": GATE_MAX_LOSS_PCT,
            "gate_min_survival_rate": GATE_MIN_SURVIVAL_RATE,
        },
        "bots": results,
        "summary": {
            "n_bots": len(results),
            "n_pass_gate": sum(1 for r in results if r["aggregate"]["pass_gate"]),
            "passing": [r["name"] for r in results if r["aggregate"]["pass_gate"]],
            "failing": [r["name"] for r in results if not r["aggregate"]["pass_gate"]],
        },
    }
    OUT_JSON.write_text(json.dumps(out, indent=2, default=str))
    print(f"\n== Salvo: {OUT_JSON} ==")
    print(f"\n== Summary ==")
    print(f"  {out['summary']['n_pass_gate']}/{out['summary']['n_bots']} passam no gate "
          f"(P&L > {GATE_MAX_LOSS_PCT}% em ≥{int(GATE_MIN_SURVIVAL_RATE*100)}% das janelas)")
    print(f"  Pass: {out['summary']['passing']}")
    print(f"  Fail: {out['summary']['failing']}")


if __name__ == "__main__":
    asyncio.run(main())
