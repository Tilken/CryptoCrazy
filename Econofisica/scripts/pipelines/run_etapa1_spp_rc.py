"""
SPP + Reality Check standalone para os top-3 do run 66f87cf3.

Pula WFM/MC (já rodados, todos passaram) e foca no que faltou por causa do
timeout do MC. Lê genomes persistidos por `run_quick_test.py` em
`results/genomes_*.json`.

ETA: SPP ~5-8min/genoma × 3 = 15-25min. RC 50 perms × 3 = 5-15min. Total 20-40min.
"""
import asyncio
import json
import logging
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("etapa1_spp_rc")

GENOMES_JSON = "results/genomes_66f87cf3_1778698609.json"
CAPITAL = 1000.0
POSITION_SIZE = 100.0


async def main():
    t_start = time.time()
    print("=" * 70)
    print(f"  ETAPA 1 — SPP + Reality Check (top-3 run 66f87cf3)")
    print("=" * 70)
    sys.stdout.flush()

    with open(GENOMES_JSON) as f:
        d = json.load(f)
    symbol = d["symbol"]
    days = d["days"]
    top = d["top_genomes"]
    logger.info(f"Carregado {len(top)} genomas | {symbol} {days}d")
    for g in top:
        gi = g.get("genome", g)
        logger.info(
            f"  {gi.get('genome_id','?')[:8]}: fitness={g.get('fitness'):.4f} "
            f"sharpe={g.get('sharpe'):.2f} trades={g.get('n_trades')}"
        )

    from backend.evolution.core.genome import StrategyGenome
    from backend.core.data.central import get_klines_central, TIMEFRAME_MINUTES
    from backend.evolution.validation.robustness import system_parameter_permutation
    from backend.evolution.validation.reality_check import permutation_test

    logger.info(f"Carregando dados {symbol} {days}d...")
    df_5m = await get_klines_central(symbol, "5m", days, ensure_download=False)
    if df_5m is None:
        logger.error("Sem dados!")
        sys.exit(1)
    df_15m = df_5m.resample("15min").agg({
        "open": "first", "high": "max", "low": "min",
        "close": "last", "volume": "sum",
    }).dropna()
    df_4h = df_5m.resample("240min").agg({
        "open": "first", "high": "max", "low": "min",
        "close": "last", "volume": "sum",
    }).dropna()
    logger.info(f"Dados: 15m={len(df_15m)} 4h={len(df_4h)}")

    results = []
    for i, g in enumerate(top):
        g_inner = g.get("genome", g)
        gnm = StrategyGenome.from_dict(g_inner)
        gid_short = g_inner["genome_id"][:8]
        logger.info(f"=== Genoma {i+1}/{len(top)}: {gid_short} ===")

        # SPP
        t_spp = time.time()
        try:
            spp = system_parameter_permutation(
                gnm, df_15m,
                capital=CAPITAL, position_size=POSITION_SIZE,
                macro_df=df_4h,
            )
            spp_result = {
                "robustness_score": spp.robustness_score,
                "sensitive_params": spp.sensitive_params,
                "passes": spp.passes,
                "perturbations": spp.perturbations,
            }
            logger.info(
                f"SPP {gid_short}: robustness={spp.robustness_score:.2f} "
                f"sensitive={len(spp.sensitive_params)} passes={spp.passes} "
                f"({int(time.time()-t_spp)}s)"
            )
        except Exception as e:
            logger.error(f"SPP falhou: {e}", exc_info=True)
            spp_result = {"error": str(e)}

        # Reality Check
        t_rc = time.time()
        try:
            rc = permutation_test(
                gnm, df_15m, n_permutations=50,
                capital=CAPITAL, position_size=POSITION_SIZE,
                macro_df=df_4h,
            )
            logger.info(
                f"RC {gid_short}: obs={rc['observed_sortino']:.2f} "
                f"null_mean={rc['null_mean']:.2f} p={rc['p_value']:.3f} "
                f"passes={rc['passes']} ({int(time.time()-t_rc)}s)"
            )
        except Exception as e:
            logger.error(f"RC falhou: {e}", exc_info=True)
            rc = {"error": str(e)}

        results.append({
            "genome_id": g_inner["genome_id"],
            "db_fitness": g.get("fitness"),
            "db_sharpe": g.get("sharpe"),
            "db_trades": g.get("n_trades"),
            "spp": spp_result,
            "reality_check": rc,
        })

    out_path = f"results/etapa1_spp_rc_{int(time.time())}.json"
    with open(out_path, "w") as f:
        json.dump({
            "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "evo_task_id": "66f87cf3",
            "symbol": symbol,
            "days": days,
            "total_time_seconds": int(time.time() - t_start),
            "results": results,
        }, f, indent=2, default=str)
    logger.info(f"Salvo em {out_path}")

    print("\n" + "=" * 70)
    print("  RESUMO SPP + RC")
    print("=" * 70)
    for r in results:
        gid = r["genome_id"][:8]
        spp = r["spp"]
        rc = r["reality_check"]
        print(f"\n  {gid} (fit={r['db_fitness']:.4f} sharpe={r['db_sharpe']:.2f} trades={r['db_trades']}):")
        if "error" not in spp:
            print(f"    SPP: passes={spp['passes']} robustness={spp['robustness_score']:.2f} sensitive_params={spp['sensitive_params']}")
        if "error" not in rc:
            print(f"    RC : passes={rc['passes']} obs={rc['observed_sortino']:.2f} null_mean={rc['null_mean']:.2f} p_value={rc['p_value']:.4f} percentile={rc['percentile']:.0f}%")

    print(f"\n  Tempo total: {int(time.time() - t_start)}s")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())
