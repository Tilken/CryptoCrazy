"""
Pipeline v3 — Fase 0 (2026-09-28/29).

Evolui com a REGUA CORRIGIDA, valida no treino, e le o HOLDOUT TRANCADO
uma unica vez.

Diferencas em relacao a leva v2:
  * genoma de 8 genes evoluiveis (era 44, com 1-4 obs/param)
  * budget de busca explicito (a v2 rodava ~3520 avaliacoes crendo 600)
  * DoF de 10 trades/param (era 2)
  * funding de perp cobrado (estava 100% ausente)
  * min_hold aplicado no kernel (nunca era passado)
  * anualizacao pela taxa real de trades (era sqrt(252))
  * DSR em escala consistente (saturava em 1,000)
  * CPCV-alt ligado ao gate (nunca era chamado)
  * PBO calculado (nao existia)
  * HOLDOUT de 181 dias que a evolucao nao consegue ler

Uso:
    python scripts/pipelines/run_v3_holdout.py BTCUSDT ETHUSDT
"""
import asyncio
import json
import logging
import os
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("v3")
logging.getLogger("backend.evolution.core.engine").setLevel(logging.WARNING)

TIMEFRAME = os.environ.get("ECONO_TIMEFRAME", "4h")
TRAIN_DAYS = int(os.environ.get("ECONO_V3_TRAIN_DAYS", "770"))
POPULATION = int(os.environ.get("ECONO_V3_POP", "20"))
GENERATIONS = int(os.environ.get("ECONO_V3_GENS", "10"))
CAPITAL = 10_000.0
POSITION_SIZE = 100.0   # ignorado: o sizing usa genome.position_size_pct
TOP_N = int(os.environ.get("ECONO_V3_TOPN", "5"))
POLL = 20

# Gates finais
PBO_MAX = 0.30
RC_PERMUTATIONS = int(os.environ.get("ECONO_V3_RC_PERMS", "200"))
RC_ALPHA = 0.05


def fmt(sec):
    h, r = divmod(int(sec), 3600)
    m, s = divmod(r, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else f"{m}m{s:02d}s"


async def evolve_and_validate(symbol: str) -> dict:
    """Evolucao + validacao, TUDO no periodo de treino (holdout inalcancavel)."""
    from backend.config.holdout import TRAIN_END_MS, describe
    from backend.core.data.central import get_klines_central
    from backend.evolution.core.engine import (
        get_best_genomes,
        get_evolution_status,
        run_evolution,
    )
    from backend.evolution.core.genome import EVOLVABLE_KEYS_V3, FROZEN_V3
    from backend.evolution.validation.walk_forward import WalkForwardConfig

    t0 = time.time()
    print("=" * 74)
    print(f"  V3 — {symbol}")
    print(f"  {describe()}")
    print(f"  treino={TRAIN_DAYS}d | pop={POPULATION} | gen={GENERATIONS} | tf={TIMEFRAME}")
    print(f"  genes evoluiveis={len(EVOLVABLE_KEYS_V3)} | congelados={len(FROZEN_V3)}")
    print("=" * 74, flush=True)

    # include_holdout=False e o default — o corte acontece dentro do central.
    df_5m = await get_klines_central(symbol, "5m", TRAIN_DAYS, ensure_download=False)
    if df_5m is None or len(df_5m) < 5000:
        return {"symbol": symbol, "error": f"dados insuficientes: {0 if df_5m is None else len(df_5m)}"}

    last_ms = int(df_5m["timestamp"].max())
    assert last_ms <= TRAIN_END_MS, (
        f"VAZAMENTO: evolucao recebeu barra em {last_ms} > fronteira {TRAIN_END_MS}"
    )
    logger.info(
        f"[{symbol}] treino: {len(df_5m)} candles 5m (~{len(df_5m)/288:.0f}d), "
        f"ultima barra {last_ms} <= fronteira {TRAIN_END_MS} OK"
    )

    task_id = str(uuid.uuid4())
    evo = asyncio.create_task(
        run_evolution(
            task_id=task_id,
            df_base_5m=df_5m,
            symbol=symbol,
            timeframe=TIMEFRAME,
            population_size=POPULATION,
            generations=GENERATIONS,
            capital=CAPITAL,
            position_size=POSITION_SIZE,
            # Fase 0 2026-09-29: SEM walk-forward na evolucao.
            # Em modo WF o fitness aplica floors de trade POR JANELA
            # (_MIN_TRADES_WF_HARD_REJECT=3, _MIN_TRADES_WF_FLOOR=8). A
            # estrategia faz ~18-27 trades em 770 dias; com 5 janelas isso da
            # 2-5 trades por janela de teste, batendo no hard-reject, e o
            # fitness virava -1.0 para praticamente toda a populacao — DE sem
            # gradiente. Foi o que produziu o genoma degenerado de 3 trades na
            # primeira leva v3. O turnover baixo que a v2 buscou e
            # estruturalmente incompativel com WF de 5 janelas.
            # O trabalho out-of-sample fica com WFM/MC/SPP/CPCV na validacao e,
            # sobretudo, com o HOLDOUT TRANCADO.
            wf_config=None,
            evolvable_keys=EVOLVABLE_KEYS_V3,
            frozen_params=FROZEN_V3,
            # Fase 0 2026-09-29: fitness na janela de treino INTEIRA.
            # `evaluate_genome` usava split 70/30 e media so os ultimos 30%
            # (231 dias), onde a estrategia faz ~12 trades — abaixo de
            # _MIN_TRADES_FLOOR=30, logo fitness = -1.0 para TODA a populacao.
            # Medido no genoma vencedor do run 2:
            #   ultimos  30% -> 12 trades, fitness -1.0000
            #   ultimos  50% -> 20 trades, fitness -1.0000
            #   ultimos  70% -> 30 trades, fitness -0.0597
            #   janela 100%  -> 43 trades, fitness +0.0035
            # A DE estava otimizando uma CONSTANTE. O trabalho out-of-sample
            # nao precisa desse split interno: existe o HOLDOUT TRANCADO.
            train_split=0.0,
        )
    )
    while not evo.done():
        await asyncio.sleep(POLL)
        st = get_evolution_status(task_id)
        if st:
            bf = "avaliando pop inicial" if st.best_fitness is None else f"{st.best_fitness:.4f}"
            logger.info(
                f"[{symbol}] gen {st.generation}/{st.total_generations} | best={bf} | {fmt(time.time()-t0)}"
            )
        sys.stdout.flush()
    await evo

    st = get_evolution_status(task_id)
    if not st or st.status != "done":
        return {"symbol": symbol, "error": f"evolucao falhou: {st.error if st else 'sem status'}"}

    top = get_best_genomes(task_id, top_n=TOP_N)
    if not top:
        return {"symbol": symbol, "error": "nenhum genoma"}
    logger.info(f"[{symbol}] evolucao: {fmt(time.time()-t0)}, {len(top)} genomas")

    # ── validacao (treino) ──
    from backend.evolution.validation.robustness import (
        get_validation_status,
        run_validation_pipeline,
    )

    vid = str(uuid.uuid4())
    vtask = asyncio.create_task(
        run_validation_pipeline(
            task_id=vid,
            genomes=[g["genome"] for g in top],
            symbol=symbol,
            days=TRAIN_DAYS,
            capital=CAPITAL,
            position_size=POSITION_SIZE,
        )
    )
    while not vtask.done():
        await asyncio.sleep(POLL)
        vs = get_validation_status(vid)
        if vs:
            logger.info(f"[{symbol}] validacao: fase={vs.phase} restantes={vs.candidates_remaining}")
        sys.stdout.flush()
    await vtask
    vs = get_validation_status(vid)

    return {
        "symbol": symbol,
        "evo_task_id": task_id,
        "train_days": TRAIN_DAYS,
        "train_last_ms": last_ms,
        "population": POPULATION,
        "generations": GENERATIONS,
        "n_evolvable": len(EVOLVABLE_KEYS_V3),
        "top_genomes": [{k: v for k, v in g.items() if k != "equity_fingerprint"} for g in top],
        "validation": {
            "status": vs.status if vs else None,
            "phase": vs.phase if vs else None,
            "error": vs.error if vs else None,
            "pbo": vs.pbo if vs else None,
            "results": vs.results if vs else [],
        },
        "elapsed_s": round(time.time() - t0, 1),
    }


async def evaluate_on_holdout(symbol: str, genome_dicts: list) -> list:
    """
    LEITURA UNICA DO HOLDOUT. Tudo aqui e final.

    Retorna uma linha por genoma com as metricas liquidas (fees + funding ja
    embutidos no backtest) e o Reality Check no proprio holdout.
    """
    import pandas as pd

    from backend.config.holdout import HOLDOUT_START_MS, TRAIN_END_MS
    from backend.core.data.central import TIMEFRAME_MINUTES, get_klines_central
    from backend.evolution.core.genome import StrategyGenome
    from backend.evolution.fitness import _evaluate_single_window_fast, trades_per_year
    from backend.evolution.validation.reality_check import permutation_test

    df_all = await get_klines_central(
        symbol, "5m", 1200, ensure_download=False, include_holdout=True
    )
    if df_all is None or df_all.empty:
        return [{"symbol": symbol, "error": "sem dados"}]

    df_ho_5m = df_all[df_all["timestamp"] > TRAIN_END_MS]
    if len(df_ho_5m) < 2000:
        return [{"symbol": symbol, "error": f"holdout curto: {len(df_ho_5m)}"}]

    def _rs(df, minutes):
        return (
            df.resample(f"{minutes}min")
            .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
            .dropna()
        )

    df_ho = _rs(df_ho_5m, TIMEFRAME_MINUTES["4h"])
    df_ho_macro = _rs(df_ho_5m, TIMEFRAME_MINUTES["4h"])
    days = len(df_ho_5m) / 288.0
    logger.info(
        f"[{symbol}] HOLDOUT: {len(df_ho_5m)} candles 5m -> {len(df_ho)} barras 4h "
        f"({days:.0f} dias), primeira={int(df_ho_5m['timestamp'].min())} "
        f">= {HOLDOUT_START_MS}"
    )

    out = []
    for gd in genome_dicts:
        g = StrategyGenome.from_dict(gd["genome"] if "genome" in gd else gd)
        row = {"symbol": symbol, "genome_id": g.genome_id[:8]}
        try:
            r = _evaluate_single_window_fast(
                g, df_ho, 0, len(df_ho),
                capital=CAPITAL, position_size=POSITION_SIZE,
                macro_df=df_ho_macro, return_equity=True,
            )
            tpy = trades_per_year(r.n_trades, len(df_ho), 240.0)
            row.update({
                "n_trades": r.n_trades,
                "trades_per_year": round(tpy, 1),
                "total_return_pct": round(r.total_return_pct, 3),
                "return_annualized_pct": round(
                    r.total_return_pct * (365.0 / max(days, 1.0)), 2
                ),
                "sharpe": round(r.sharpe, 3),
                "sortino": round(r.sortino, 3),
                "max_drawdown_pct": round(r.max_drawdown, 3),
                "profit_factor": round(r.profit_factor, 3),
                "win_rate": round(r.win_rate, 3),
                "dsr": round(r.dsr, 4),
                "equity_curve": [round(float(x), 4) for x in (r.equity_curve or [])],
            })
        except Exception as e:
            row["error"] = f"backtest: {type(e).__name__}: {e}"
            out.append(row)
            continue

        # Reality Check NO HOLDOUT (gate: p<alpha E sortino>0)
        try:
            rc = permutation_test(
                g, df_ho, n_permutations=RC_PERMUTATIONS,
                capital=CAPITAL, position_size=POSITION_SIZE,
                significance=RC_ALPHA, macro_df=None,
            )
            row["rc"] = {
                "p_value": rc["p_value"],
                "observed_sortino": rc["observed_sortino"],
                "significant": rc["significant"],
                "profitable": rc["profitable"],
                "passes": rc["passes"],
                "reject_reason": rc["reject_reason"],
            }
        except Exception as e:
            row["rc"] = {"error": f"{type(e).__name__}: {e}", "passes": False}
        out.append(row)
        logger.info(
            f"[{symbol}] {row['genome_id']}: ret={row.get('total_return_pct')}% "
            f"sharpe={row.get('sharpe')} trades={row.get('n_trades')} "
            f"RC_passa={row.get('rc', {}).get('passes')}"
        )
        sys.stdout.flush()
    return out


async def main(symbols):
    os.makedirs("results", exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    report = {"generated_at": stamp, "symbols": {}}

    for sym in symbols:
        tv = await evolve_and_validate(sym)
        report["symbols"][sym] = {"train": tv}
        if tv.get("error"):
            logger.error(f"[{sym}] {tv['error']}")
            continue

        # Holdout para TODOS os top genomas (nao so os que passaram) — assim
        # sabemos se o gate de treino tem algum poder preditivo.
        ho = await evaluate_on_holdout(sym, tv["top_genomes"])
        report["symbols"][sym]["holdout"] = ho

        path = os.path.join("results", f"v3_{sym.replace('USDT','').lower()}_{stamp}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(report["symbols"][sym], f, indent=1, default=str)
        logger.info(f"[{sym}] salvo em {path}")

    out = os.path.join("results", f"v3_holdout_report_{stamp}.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, default=str)
    print(f"\nRELATORIO: {out}")
    return out


if __name__ == "__main__":
    syms = [s.upper() for s in sys.argv[1:]] or ["BTCUSDT", "ETHUSDT"]
    asyncio.run(main(syms))
