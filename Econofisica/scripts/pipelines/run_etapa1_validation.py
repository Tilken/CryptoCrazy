"""
Etapa 1 — Re-validação dos top-3 BTCUSDT do DB.

Objetivo: confirmar que pipeline MC+SPP+RC funciona end-to-end com fix de
timeout, e medir se algum genoma do DB ainda tem alpha sob o código atual
(pós CRIT/HIGH/MED fixes — métricas mudaram de escala).

Genomas escolhidos: top-3 BTCUSDT por fitness no DB com >=50 trades.
Dataset: 90d 15m (rápido — ~20min vs ~80min do 365d).
"""
import asyncio
import json
import logging
import os
import sqlite3
import sys
import time
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("etapa1")

SYMBOL = "BTCUSDT"
DAYS = 90
CAPITAL = 1000.0
POSITION_SIZE = 100.0


def fetch_top_genomes(n: int = 3) -> list:
    """Top-N BTCUSDT por fitness, diversos por run/genome_id."""
    conn = sqlite3.connect("econofisica.db")
    cur = conn.cursor()
    cur.execute("""
        SELECT g.genome_id, g.genome_json, g.fitness, g.sharpe, g.n_trades,
               g.max_drawdown, r.id as run_id, r.created_at
        FROM strategy_genomes g
        JOIN evolution_runs r ON g.evolution_run_id = r.id
        WHERE r.symbol = 'BTCUSDT' AND g.fitness > 0.5 AND g.n_trades >= 50
        ORDER BY g.fitness DESC, g.created_at DESC
        LIMIT 50
    """)
    rows = cur.fetchall()
    seen_genomes = set()
    result = []
    for r in rows:
        gid = r[0]
        if gid in seen_genomes:
            continue
        seen_genomes.add(gid)
        result.append({
            "genome_id": gid,
            "genome_json": r[1],
            "fitness": r[2],
            "sharpe": r[3],
            "n_trades": r[4],
            "max_drawdown": r[5],
            "run_id": r[6],
            "created_at": r[7],
        })
        if len(result) >= n:
            break
    conn.close()
    return result


async def main():
    t_start = time.time()
    print("=" * 70)
    print(f"  ETAPA 1 — Re-validação top-3 BTCUSDT ({DAYS}d 15m)")
    print("=" * 70)
    sys.stdout.flush()

    # 1. Pegar genomas
    candidates = fetch_top_genomes(n=3)
    if len(candidates) < 3:
        logger.error(f"Apenas {len(candidates)} genomas encontrados. Abortando.")
        sys.exit(1)

    logger.info(f"Top-3 BTCUSDT genomas (do DB, evoluídos antes dos fixes):")
    for i, c in enumerate(candidates):
        logger.info(
            f"  #{i+1}: {c['genome_id'][:8]} | fitness={c['fitness']:.4f} "
            f"sharpe={c['sharpe']:.2f} trades={c['n_trades']} dd={c['max_drawdown']:.2f}"
        )

    genomes_for_pipeline = [
        {"genome": json.loads(c["genome_json"]), "genome_id": c["genome_id"]}
        for c in candidates
    ]

    # 2. Rodar pipeline WFM + MC + SPP
    logger.info(f"Iniciando pipeline (timeout 30min/fase)...")
    from backend.evolution.validation.robustness import (
        run_validation_pipeline,
        get_validation_status,
        _serialize_validation,
    )

    val_task_id = str(uuid.uuid4())
    val_task = asyncio.create_task(
        run_validation_pipeline(
            task_id=val_task_id,
            genomes=genomes_for_pipeline,
            symbol=SYMBOL,
            days=DAYS,
            capital=CAPITAL,
            position_size=POSITION_SIZE,
        )
    )

    last_phase = ""
    while not val_task.done():
        await asyncio.sleep(15)
        st = get_validation_status(val_task_id)
        if st:
            elapsed = int(time.time() - t_start)
            if st.phase != last_phase:
                logger.info(f"  >>> FASE NOVA: {st.phase} (elapsed={elapsed}s)")
                last_phase = st.phase
            else:
                logger.info(f"  fase={st.phase} remaining={st.candidates_remaining} elapsed={elapsed}s")
        sys.stdout.flush()
    await val_task

    vst = get_validation_status(val_task_id)
    pipe_time = time.time() - t_start
    logger.info(f"Pipeline concluído em {int(pipe_time)}s (status={vst.status})")

    # 3. Reality Check sobre survivors (ou todos se algum passou WFM)
    from backend.evolution.validation.reality_check import permutation_test
    from backend.evolution.core.genome import StrategyGenome
    from backend.core.data.central import get_klines_central, TIMEFRAME_MINUTES

    logger.info("Carregando dados para Reality Check...")
    df_5m = await get_klines_central(SYMBOL, "5m", DAYS, ensure_download=False)
    df_15m = df_5m.resample("15min").agg({
        "open": "first", "high": "max", "low": "min",
        "close": "last", "volume": "sum",
    }).dropna()
    df_4h = df_5m.resample("240min").agg({
        "open": "first", "high": "max", "low": "min",
        "close": "last", "volume": "sum",
    }).dropna()

    rc_results = []
    for c in candidates:
        gd = json.loads(c["genome_json"])
        gnm = StrategyGenome.from_dict(gd)
        t_rc = time.time()
        try:
            # n_permutations=50 para acelerar (resolução p=0.02)
            rc = permutation_test(
                gnm, df_15m, n_permutations=50,
                capital=CAPITAL, position_size=POSITION_SIZE,
                macro_df=df_4h,
            )
            rc_results.append({"genome_id": c["genome_id"], "rc": rc})
            logger.info(
                f"RC {c['genome_id'][:8]}: obs={rc['observed_sortino']:.2f} "
                f"null_mean={rc['null_mean']:.2f} p={rc['p_value']:.3f} "
                f"passa={rc['passes']} ({int(time.time()-t_rc)}s)"
            )
        except Exception as e:
            logger.error(f"RC falhou para {c['genome_id'][:8]}: {e}")
            rc_results.append({"genome_id": c["genome_id"], "rc": None, "error": str(e)})

    # 4. Persist & report
    final_results = []
    for c, pipe_res in zip(candidates, vst.results if vst.results else []):
        rc = next((r["rc"] for r in rc_results if r["genome_id"] == c["genome_id"]), None)
        final_results.append({
            "genome_id": c["genome_id"],
            "db_fitness": c["fitness"],
            "db_sharpe": c["sharpe"],
            "db_trades": c["n_trades"],
            "wf_matrix": pipe_res.get("wf_matrix") if pipe_res else None,
            "mc_execution": pipe_res.get("mc_execution") if pipe_res else None,
            "spp": pipe_res.get("spp") if pipe_res else None,
            "reality_check": rc,
            "overall_passes": pipe_res.get("overall_passes", False) if pipe_res else False,
            "stages_passed": pipe_res.get("stages_passed", 0) if pipe_res else 0,
        })

    out_path = os.path.join("results", f"etapa1_validation_{int(time.time())}.json")
    os.makedirs("results", exist_ok=True)
    with open(out_path, "w") as f:
        json.dump({
            "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "symbol": SYMBOL,
            "days": DAYS,
            "pipeline_status": vst.status,
            "pipeline_error": vst.error,
            "total_time_seconds": int(time.time() - t_start),
            "results": final_results,
        }, f, indent=2, default=str)
    logger.info(f"Resultados salvos em {out_path}")

    # 5. Print summary
    print("\n" + "=" * 70)
    print("  RESUMO ETAPA 1")
    print("=" * 70)
    for r in final_results:
        gid = r["genome_id"][:8]
        wfm = r.get("wf_matrix") or {}
        mc = r.get("mc_execution") or {}
        spp = r.get("spp") or {}
        rc = r.get("reality_check") or {}
        print(f"\n  Genoma {gid}: stages_passed={r['stages_passed']}/3")
        print(f"    DB original: fitness={r['db_fitness']:.4f} sharpe={r['db_sharpe']:.2f} trades={r['db_trades']}")
        if wfm:
            print(f"    WFM: passes={wfm.get('passes')} stability={wfm.get('stability_ratio', 0):.2f} mean_sortino={wfm.get('mean_sortino', 0):.2f}")
        if mc:
            print(f"    MC : passes={mc.get('passes')} orig={mc.get('original_sortino', 0):.2f} mean={mc.get('mean_sortino', 0):.2f} p5={mc.get('p5_sortino', 0):.2f} degr={mc.get('degradation_pct', 0):.1f}%")
        if spp:
            print(f"    SPP: passes={spp.get('passes')} robustness={spp.get('robustness_score', 0):.2f} sensitive={len(spp.get('sensitive_params', []))}")
        if rc:
            print(f"    RC : passes={rc.get('passes')} obs={rc.get('observed_sortino', 0):.2f} null_mean={rc.get('null_mean', 0):.2f} p_value={rc.get('p_value', 0):.4f}")

    print(f"\n  Tempo total: {int(time.time() - t_start)}s")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())
