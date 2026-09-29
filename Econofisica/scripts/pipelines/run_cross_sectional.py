"""
Busca cross-sectional + validação no holdout trancado.

Peça que faltava da Semana 2. A família cross-sectional tem contrato diferente
das direcionais: recebe VÁRIOS painéis alinhados e devolve uma posição por
ativo, formando um portfólio market-neutral (long os k mais fortes, short os k
mais fracos). Por isso não caberia no `run_search`, que avalia um (símbolo, tf)
por vez.

O retorno reportado é do PORTFÓLIO: a soma das pernas, cada uma já com peso
1/k. Como a soma das posições é ~0 quando short está ligado, o resultado não é
exposição de mercado disfarçada.

Uso:
    python scripts/pipelines/run_cross_sectional.py
"""
import json
import logging
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("xs")

SYMBOLS = os.environ.get(
    "ECONO_XS_SYMBOLS",
    "BTCUSDT,ETHUSDT,SOLUSDT,BNBUSDT,XRPUSDT,ADAUSDT,DOGEUSDT,AVAXUSDT,LINKUSDT,DOTUSDT",
).split(",")
TIMEFRAMES = os.environ.get("ECONO_XS_TFS", "4h,1h").split(",")
TOP_K = int(os.environ.get("ECONO_XS_TOPK", "3"))


def evaluate_config(panels_df, syms, mats, cfg, bar_minutes, keep_curves=False):
    """Avalia um config: monta as pernas e agrega o portfólio equal-weight."""
    import numpy as np

    from backend.search.backtest import pct_change, run_backtest
    from backend.search.families.cross_sectional import cross_sectional_positions

    pos_by_sym = cross_sectional_positions(syms, mats, cfg)
    close = mats["close"]
    n_bars = close.shape[0]

    # retorno do portfolio = soma dos retornos das pernas (pesos ja em pos)
    port_net = np.zeros(n_bars)
    legs = 0
    total_cost = 0.0
    total_trades = 0
    for j, s in enumerate(syms):
        pos = pos_by_sym[s]
        if pos.size != n_bars or not np.any(np.abs(pos) > 1e-12):
            continue
        r = run_backtest(
            pct_change(close[:, j]), pos, bar_minutes=bar_minutes,
            keep_curves=True, rebalance_band=0.0,  # pesos ja vem quantizados por 1/k
        )
        if r.bar_returns is not None:
            port_net += r.bar_returns
            legs += 1
            total_cost += r.cost_drag_pct
            total_trades += r.n_trades

    if legs == 0:
        return None

    equity = np.cumprod(1.0 + port_net)
    bars_per_year = (365 * 24 * 60) / bar_minutes
    sd = float(np.std(port_net, ddof=1))
    mean = float(np.mean(port_net))
    sh_obs = (mean / sd) if sd > 1e-15 else 0.0
    down = port_net[port_net < 0]
    dstd = float(np.sqrt(np.mean(down**2))) if down.size >= 3 else sd
    peak = np.maximum.accumulate(equity)
    dd = float(np.max((peak - equity) / np.maximum(peak, 1e-12)) * 100)
    years = n_bars * bar_minutes / (365 * 24 * 60)
    total = float((equity[-1] - 1.0) * 100)

    out = {
        "n_bars": n_bars,
        "n_legs": legs,
        "n_trades": total_trades,
        "total_return_pct": round(total, 4),
        "apr_pct": round(total / years, 3) if years > 1e-9 else 0.0,
        "sharpe": round(float(sh_obs * np.sqrt(bars_per_year)), 4),
        "sharpe_per_obs": round(float(sh_obs), 6),
        "sortino": round(float(mean / dstd * np.sqrt(bars_per_year)) if dstd > 1e-15 else 0.0, 4),
        "max_drawdown_pct": round(dd, 4),
        "cost_drag_pct": round(total_cost, 4),
    }
    return (out, equity) if keep_curves else (out, None)


def main():
    import asyncio

    import numpy as np

    from backend.config.holdout import HOLDOUT_START_MS, TRAIN_END_MS, describe
    from backend.evolution.validation.pbo import align_equity_returns, compute_pbo
    from backend.search.families.cross_sectional import align_panels, cross_sectional_configs
    from backend.search.features import TF_MINUTES, build_panel, load_panel
    from backend.search.stats import TrialCounter, deflated_sharpe

    t0 = time.time()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    syms_want = [s.strip().upper() for s in SYMBOLS if s.strip()]
    tfs = [t.strip() for t in TIMEFRAMES if t.strip()]

    print("=" * 78)
    print("  CROSS-SECTIONAL — SEMANA 2")
    print(f"  {describe()}")
    print(f"  {len(syms_want)} simbolos x {len(tfs)} tfs")
    print("=" * 78, flush=True)

    async def prep():
        for s in syms_want:
            for tf in tfs:
                await build_panel(s, tf, 1200)

    asyncio.run(prep())

    cfgs = cross_sectional_configs()
    trials = TrialCounter()
    out = {"generated_at": stamp, "symbols": syms_want, "timeframes": tfs,
           "n_configs": len(cfgs), "by_tf": {}}

    for tf in tfs:
        bar_min = float(TF_MINUTES[tf])
        panels = {}
        for s in syms_want:
            p = load_panel(s, tf)
            if p is not None:
                panels[s] = p.df
        if len(panels) < 4:
            log.warning(f"[{tf}] paineis insuficientes: {len(panels)}")
            continue

        # ── TREINO ──
        tr_panels = {s: d[d["timestamp"] <= TRAIN_END_MS].reset_index(drop=True)
                     for s, d in panels.items()}
        syms, ts_tr, mats_tr = align_panels(tr_panels)
        if ts_tr.size < 500:
            log.warning(f"[{tf}] treino alinhado curto: {ts_tr.size}")
            continue
        log.info(f"[{tf}] treino: {len(syms)} simbolos alinhados, {ts_tr.size} barras")

        rows = []
        for cfg in cfgs:
            r = evaluate_config(tr_panels, syms, mats_tr, cfg, bar_min)
            if r and r[0]:
                rows.append({"params": cfg, "is_metrics": r[0]})
        trials.add(len(cfgs), family="cross_sectional", symbol=f"portfolio_{tf}")
        log.info(f"[{tf}] {len(rows)} configs avaliados no treino")

        # ── HOLDOUT (leitura unica dos finalistas) ──
        rows.sort(key=lambda r: r["is_metrics"]["sharpe"], reverse=True)
        finalists = rows[:TOP_K]

        ho_panels = {s: d[d["timestamp"] >= HOLDOUT_START_MS].reset_index(drop=True)
                     for s, d in panels.items()}
        syms_ho, ts_ho, mats_ho = align_panels(ho_panels)
        log.info(f"[{tf}] holdout: {len(syms_ho)} simbolos, {ts_ho.size} barras")

        curves = []
        for f in finalists:
            res = evaluate_config(ho_panels, syms_ho, mats_ho, f["params"], bar_min,
                                  keep_curves=True)
            if res and res[0]:
                f["ho_metrics"] = res[0]
                if res[1] is not None:
                    curves.append(res[1])

        pbo = None
        if len(curves) >= 2:
            mat = align_equity_returns(curves)
            if mat is not None:
                pbo = compute_pbo(mat).to_dict()

        out["by_tf"][tf] = {
            "n_symbols_aligned": len(syms),
            "n_bars_train": int(ts_tr.size),
            "n_bars_holdout": int(ts_ho.size),
            "finalists": finalists,
            "pbo_holdout": pbo,
        }

    out["trials"] = trials.to_dict()
    # DSR com o n_trials desta busca; a barra da Semana 2 inteira e maior
    for tf, blk in out["by_tf"].items():
        bpy = (365 * 24 * 60) / TF_MINUTES[tf]
        for f in blk["finalists"]:
            m = f.get("ho_metrics")
            if not m:
                continue
            m["dsr_xs_trials"] = round(
                deflated_sharpe(m["sharpe_per_obs"], m["n_bars"], trials.total), 6
            )
            m["dsr_week2_trials"] = round(
                deflated_sharpe(m["sharpe_per_obs"], m["n_bars"], 9200 + trials.total), 6
            )
            m["envelope"] = trials.envelope(m["n_bars"], bpy)

    os.makedirs("results", exist_ok=True)
    path = os.path.join("results", f"cross_sectional_{stamp}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, default=str)
    print(f"\nRELATORIO: {path}  ({time.time()-t0:.0f}s)", flush=True)
    return path


if __name__ == "__main__":
    main()
