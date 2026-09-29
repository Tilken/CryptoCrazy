"""
Busca larga por FAMÍLIA + validação dos finalistas no HOLDOUT TRANCADO.

Semana 2. O objetivo é escalar em LARGURA DE HIPÓTESES — famílias que discordam
entre si, vários timeframes, vários instrumentos — e não em milhões de
variações da mesma tese. A leva v3 mostrou que re-parametrizar uma tese única
não produz nada: 0 de 7 genomas passaram.

Ordem do run:
  1. materializa o cache de features por (símbolo, timeframe);
  2. varre cada família em paralelo, SÓ no período de treino;
  3. escolhe os finalistas por família (top-k por Sharpe in-sample);
  4. lê o HOLDOUT uma vez e mede os finalistas lá;
  5. aplica a régua: DSR e PBO com o n_trials VERDADEIRO do run inteiro.

O ponto que amarra tudo: `n_trials` é o total de TODAS as famílias, todos os
timeframes, todos os instrumentos. Se a busca testar 50 mil hipóteses, a barra
sobe para 50 mil — não para o tamanho de uma família.

Uso:
    python scripts/pipelines/run_week2_search.py
    ECONO_W2_TFS=4h,1h ECONO_W2_SYMBOLS=BTCUSDT,ETHUSDT python ... run_week2_search.py
"""
import json
import logging
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("w2")

SYMBOLS = os.environ.get(
    "ECONO_W2_SYMBOLS",
    "BTCUSDT,ETHUSDT,SOLUSDT,BNBUSDT,XRPUSDT,ADAUSDT,DOGEUSDT,AVAXUSDT,LINKUSDT,DOTUSDT",
).split(",")
TIMEFRAMES = os.environ.get("ECONO_W2_TFS", "4h,1h").split(",")
TOP_K = int(os.environ.get("ECONO_W2_TOPK", "3"))
DAYS = int(os.environ.get("ECONO_W2_DAYS", "1200"))
N_WORKERS = int(os.environ.get("ECONO_W2_WORKERS", str(os.cpu_count() or 8)))


async def build_cache(symbols, timeframes):
    from backend.search.features import build_panel

    ok = []
    for s in symbols:
        for tf in timeframes:
            p = await build_panel(s.strip().upper(), tf.strip(), DAYS)
            if p is None:
                log.warning(f"[cache] {s} {tf}: painel indisponivel")
            else:
                ok.append((s.strip().upper(), tf.strip(), len(p)))
    for s, tf, n in ok:
        log.info(f"[cache] {s} {tf}: {n} barras")
    return ok


def main():
    import asyncio

    import numpy as np

    from backend.config.holdout import HOLDOUT_START_MS, TRAIN_END_MS, describe
    from backend.search.backtest import pct_change, run_backtest
    from backend.search.carry import (
        carry_configs, evaluate_carry, funding_stats, funding_symbols,
    )
    from backend.search.engine import run_search
    from backend.search.families.directional import DIRECTIONAL_FAMILIES
    from backend.search.features import load_panel
    from backend.search.stats import TrialCounter, deflated_sharpe
    from backend.evolution.validation.pbo import align_equity_returns, compute_pbo

    t0 = time.time()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    symbols = [s.strip().upper() for s in SYMBOLS if s.strip()]
    tfs = [t.strip() for t in TIMEFRAMES if t.strip()]

    print("=" * 78)
    print("  BUSCA LARGA — SEMANA 2")
    print(f"  {describe()}")
    print(f"  {len(symbols)} simbolos x {len(tfs)} timeframes | top-{TOP_K} por familia")
    print("=" * 78, flush=True)

    asyncio.run(build_cache(symbols, tfs))

    trials = TrialCounter()

    # ── 1. famílias direcionais, só no treino ──
    rep = run_search(
        DIRECTIONAL_FAMILIES, symbols, tfs,
        end_ms=TRAIN_END_MS, n_workers=N_WORKERS, logger=log, chunk_log_every=5000,
    )
    trials.merge(rep.trials)

    # ── 2. carry, só no treino ──
    carry_syms = [s for s in funding_symbols() if s in symbols]
    carry_cfgs = carry_configs()
    log.info(f"[carry] {len(carry_syms)} simbolos x {len(carry_cfgs)} configs")
    carry_rows = []
    for s in carry_syms:
        for cfg in carry_cfgs:
            r = evaluate_carry(s, cfg, end_ms=TRAIN_END_MS)
            if r.n_periods >= 200:
                carry_rows.append({"symbol": s, "params": cfg, "metrics": r.to_dict()})
        trials.add(len(carry_cfgs), family="carry", symbol=s)

    # ── 3. finalistas por família ──
    finalists = {}
    for fam, best in rep.best_by_family("sharpe", TOP_K).items():
        finalists[fam] = [
            {"symbol": c.symbol, "timeframe": c.timeframe, "params": c.params,
             "is_metrics": c.metrics}
            for c in best
        ]
    carry_sorted = sorted(carry_rows, key=lambda r: r["metrics"]["sharpe"], reverse=True)
    finalists["carry"] = [
        {"symbol": r["symbol"], "timeframe": "8h_funding", "params": r["params"],
         "is_metrics": r["metrics"]}
        for r in carry_sorted[:TOP_K]
    ]

    log.info(f"[trials] TOTAL do run = {trials.total}  {trials.by_family}")

    # ── 4. HOLDOUT — leitura única ──
    log.info("[holdout] leitura unica dos finalistas")
    holdout = {}
    curves_by_family = {}
    for fam, items in finalists.items():
        rows = []
        curves = []
        for it in items:
            if fam == "carry":
                r = evaluate_carry(
                    it["symbol"], it["params"],
                    start_ms=HOLDOUT_START_MS, keep_curves=True,
                )
                m = r.to_dict()
                n_obs = r.n_periods
                bars_per_year = 1095.0
                if r.bar_returns is not None and r.bar_returns.size > 10:
                    curves.append(r.equity)
            else:
                panel = load_panel(it["symbol"], it["timeframe"])
                if panel is None:
                    continue
                ho = panel.slice_ms(HOLDOUT_START_MS, None)
                if len(ho) < 100:
                    continue
                from backend.search.families.directional import DIRECTIONAL_FAMILIES as DF

                famobj = {f.name: f for f in DF}[fam]
                p = dict(it["params"]); p["_bar_minutes"] = float(panel.bar_minutes)
                pos = famobj.signal_fn(ho.df, p)
                r = run_backtest(
                    pct_change(ho.close), pos,
                    bar_minutes=float(panel.bar_minutes), keep_curves=True,
                )
                m = r.to_dict()
                n_obs = r.n_bars
                bars_per_year = (365 * 24 * 60) / panel.bar_minutes
                if r.equity is not None:
                    curves.append(r.equity)

            # DSR com o n_trials VERDADEIRO do run inteiro
            m["dsr_true_ntrials"] = round(
                deflated_sharpe(m.get("sharpe_per_obs", 0.0), n_obs, trials.total), 6
            )
            m["envelope"] = trials.envelope(n_obs, bars_per_year)
            rows.append({**it, "ho_metrics": m})
        holdout[fam] = rows
        if len(curves) >= 2:
            curves_by_family[fam] = curves

    # ── 5. PBO por família, no holdout ──
    pbo_by_family = {}
    for fam, curves in curves_by_family.items():
        mat = align_equity_returns(curves)
        if mat is None:
            pbo_by_family[fam] = {"pbo": None, "error": "curvas insuficientes"}
            continue
        res = compute_pbo(mat)
        pbo_by_family[fam] = res.to_dict()

    out = {
        "generated_at": stamp,
        "symbols": symbols,
        "timeframes": tfs,
        "n_workers": N_WORKERS,
        "search_elapsed_s": rep.elapsed_s,
        "total_elapsed_s": round(time.time() - t0, 1),
        "trials": trials.to_dict(),
        "funding_stats_train": {
            s: funding_stats(s, end_ms=TRAIN_END_MS) for s in carry_syms
        },
        "finalists": finalists,
        "holdout": holdout,
        "pbo_by_family": pbo_by_family,
        "search_errors": rep.errors[:10],
    }
    os.makedirs("results", exist_ok=True)
    path = os.path.join("results", f"week2_search_{stamp}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, default=str)
    print(f"\nRELATORIO: {path}", flush=True)
    return path


if __name__ == "__main__":
    main()
