"""
Quick Control Pipeline — ETH 90d (runs in PARALLEL with main BTC pipeline)
==========================================================================
Purpose: independent data point for cross-validation.

If both pipelines (BTC 180d + ETH 90d) yield overfit/no-alpha, the problem is
likely structural (model complexity vs sample size) — not a data fluke.
If only one fails, we have evidence of data-specific behavior.

Config (lighter than full pipeline):
  - ETHUSDT  (different symbol from main run for diversification)
  - 90 days  (half the window; ~1.5h evolution)
  - pop=10   (actual ~205 due to popsize floor; still valid)
  - gen=15   (explore 2 + refine 13)
  - WF n=5   (walk-forward consistent with main)

Expected wall time: ~3-6h while main pipeline runs alongside.

Usage:
    .venv/Scripts/python.exe quick_control_pipeline.py
"""
import asyncio
import logging
import os
import sys
import time
import uuid
from datetime import datetime, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("control_pipeline")

SYMBOL = "ETHUSDT"
TIMEFRAME = "1h"
DAYS = 90
POPULATION_SIZE = 10
GENERATIONS = 15
CAPITAL = 1000.0
POSITION_SIZE = 100.0
N_TOP_GENOMES = 3
N_PERMUTATIONS = 100
POLL_INTERVAL = 60


def fmt_time(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else f"{m}m{s:02d}s"


async def main():
    t_start = time.time()
    logger.info("=" * 70)
    logger.info("  QUICK CONTROL PIPELINE (ETH parallel to main BTC run)")
    logger.info(f"  {SYMBOL} | {TIMEFRAME} | {DAYS}d | pop={POPULATION_SIZE} | gen={GENERATIONS}")
    logger.info("=" * 70)

    # ── Step 1: Data Check ───────────────────────────────────────────────
    logger.info("")
    logger.info("STEP 1/5: Checking data availability...")
    from backend.core.data.central import central_status, get_klines_central

    status = await central_status(SYMBOL)
    candles_5m = status.get("total_candles_5m", 0)
    min_candles = DAYS * 288

    logger.info(f"  Cache: {candles_5m:,} candles 5m (~{status.get('days_approx', 0):.0f} days)")
    if candles_5m < min_candles:
        logger.warning(f"  Insufficient data ({candles_5m} < {min_candles}). Downloading...")
        from backend.core.data.central import download_base_5m
        await download_base_5m(SYMBOL, DAYS)
        status = await central_status(SYMBOL)
        if status.get("total_candles_5m", 0) < 1000:
            logger.error("  FATAL: Still insufficient data after download")
            return 1

    df_5m = await get_klines_central(SYMBOL, "5m", DAYS, ensure_download=False)
    if df_5m is None or len(df_5m) < 1000:
        logger.error(f"  FATAL: DataFrame too small")
        return 1
    logger.info(f"  Loaded {len(df_5m):,} bars (5m)")

    # ── Step 2: Evolution ────────────────────────────────────────────────
    logger.info("")
    logger.info("STEP 2/5: Running Evolution (parallel control run)...")
    logger.info(f"  Population: {POPULATION_SIZE} (actual ~{max(5, POPULATION_SIZE // 41) * 41} individuals)")

    from backend.evolution.core.engine import run_evolution, get_evolution_status, get_best_genomes
    from backend.evolution.validation.walk_forward import WalkForwardConfig

    evo_task_id = str(uuid.uuid4())
    t_evo_start = time.time()

    wf_config = WalkForwardConfig(n_windows=5, aggregation="mean")

    evo_task = asyncio.create_task(
        run_evolution(
            task_id=evo_task_id,
            df_base_5m=df_5m,
            symbol=SYMBOL,
            timeframe=TIMEFRAME,
            population_size=POPULATION_SIZE,
            generations=GENERATIONS,
            capital=CAPITAL,
            position_size=POSITION_SIZE,
            wf_config=wf_config,
        )
    )

    last_gen = -1
    while True:
        await asyncio.sleep(POLL_INTERVAL)
        st = get_evolution_status(evo_task_id)
        if st is None:
            continue
        if st.generation != last_gen:
            last_gen = st.generation
            elapsed = fmt_time(time.time() - t_evo_start)
            bf = st.best_fitness if st.best_fitness is not None else float("nan")
            logger.info(f"  Gen {st.generation}/{st.total_generations} | "
                        f"Best: {bf:.4f} | Elapsed: {elapsed}")
        if st.status in ("done", "error"):
            break

    try:
        await evo_task
    except Exception as e:
        logger.error(f"  Evolution raised: {e}")

    st = get_evolution_status(evo_task_id)
    t_evo_elapsed = time.time() - t_evo_start
    if st is None or st.status == "error":
        logger.error(f"  EVOLUTION FAILED: {st.error if st else 'unknown'}")
        return 1

    logger.info(f"  EVOLUTION COMPLETE in {fmt_time(t_evo_elapsed)}")
    logger.info(f"  Best fitness: {st.best_fitness:.4f}")

    top_genomes = get_best_genomes(evo_task_id, top_n=N_TOP_GENOMES)
    if not top_genomes:
        logger.error("  No genomes produced")
        return 1

    logger.info(f"  Top {len(top_genomes)} genomes:")
    for i, g in enumerate(top_genomes):
        logger.info(f"    #{i+1} | {g.get('genome_id', '?')[:12]}... | "
                    f"fitness={g.get('fitness', 0):.4f} sharpe={g.get('sharpe', 0):.3f} "
                    f"trades={g.get('n_trades', 0)} dsr={g.get('dsr', 0):.3f}")

    # ── Step 3: Validation ───────────────────────────────────────────────
    logger.info("")
    logger.info("STEP 3/5: Validation Pipeline (WFM+MC+SPP)...")

    from backend.evolution.validation.robustness import run_validation_pipeline, get_validation_status

    val_task_id = str(uuid.uuid4())
    t_val_start = time.time()

    genome_dicts = []
    for g in top_genomes:
        gd = g.get("genome", g)
        if "genome_id" not in gd and "genome_id" in g:
            gd["genome_id"] = g["genome_id"]
        genome_dicts.append(gd)

    val_task = asyncio.create_task(
        run_validation_pipeline(
            task_id=val_task_id, genomes=genome_dicts, symbol=SYMBOL,
            days=DAYS, capital=CAPITAL, position_size=POSITION_SIZE,
        )
    )

    while True:
        await asyncio.sleep(POLL_INTERVAL)
        val_st = get_validation_status(val_task_id)
        if val_st is None:
            continue
        elapsed = fmt_time(time.time() - t_val_start)
        logger.info(f"  Phase: {val_st.phase} | "
                    f"Candidates: {val_st.candidates_remaining}/{val_st.candidates_initial} | "
                    f"Elapsed: {elapsed}")
        if val_st.status in ("done", "error"):
            break

    try:
        await val_task
    except Exception as e:
        logger.error(f"  Validation raised: {e}")

    val_st = get_validation_status(val_task_id)
    if val_st is None or val_st.status == "error":
        logger.error(f"  VALIDATION FAILED: {val_st.error if val_st else 'unknown'}")
        return 1

    logger.info(f"  Survivors: {val_st.candidates_remaining}/{val_st.candidates_initial}")
    survivors = [vr for vr in (val_st.results if hasattr(val_st, "results") else [])
                 if vr.get("overall_passes")]

    # ── Step 4: Reality Check on survivors (or all for diagnostic) ───────
    logger.info("")
    logger.info("STEP 4/5: Reality Check on survivors...")

    from backend.evolution.validation.reality_check import permutation_test
    from backend.evolution.core.genome import StrategyGenome
    from backend.core.data.central import TIMEFRAME_MINUTES

    rc_candidates = survivors if survivors else (val_st.results if hasattr(val_st, "results") else [])
    df_15m = df_5m.resample("15min").agg({
        "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
    }).dropna()
    df_4h = df_5m.resample("240min").agg({
        "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
    }).dropna()

    rc_results = []
    for i, cand in enumerate(rc_candidates):
        gd = cand.get("genome_dict", cand.get("genome", cand))
        gid = str(cand.get("genome_id", gd.get("genome_id", f"g{i}")))[:12]
        try:
            genome_obj = StrategyGenome.from_dict(gd)
            rc = permutation_test(
                genome=genome_obj, df=df_15m, n_permutations=N_PERMUTATIONS,
                capital=CAPITAL, position_size=POSITION_SIZE, significance=0.05,
                macro_df=df_4h,
            )
            logger.info(f"  [{i+1}/{len(rc_candidates)}] {gid} | "
                        f"{'PASS' if rc.get('passes') else 'FAIL'} | "
                        f"p={rc.get('p_value', 1.0):.3f} | "
                        f"obs_sortino={rc.get('observed_sortino', 0):.3f}")
            rc_results.append({"gid": gid, **rc})
        except Exception as e:
            logger.error(f"  RC error for {gid}: {e}")
            rc_results.append({"gid": gid, "passes": False, "error": str(e)})

    # ── Step 5: Report ───────────────────────────────────────────────────
    logger.info("")
    logger.info("=" * 70)
    logger.info("  CONTROL PIPELINE REPORT")
    logger.info("=" * 70)
    total_elapsed = time.time() - t_start
    n_full_pass = sum(1 for vr in (val_st.results if hasattr(val_st, "results") else [])
                      if vr.get("overall_passes") and
                      any(r["gid"] == str(vr.get("genome_id", ""))[:12] and r.get("passes")
                          for r in rc_results))
    logger.info(f"  Total time: {fmt_time(total_elapsed)}")
    logger.info(f"  Evolution: {fmt_time(t_evo_elapsed)}")
    logger.info(f"  Symbol: {SYMBOL} ({DAYS}d)")
    logger.info(f"  RESULT: {n_full_pass}/{N_TOP_GENOMES} genomes passed all 4 tests")

    # Save results
    results_file = os.path.join(os.path.dirname(__file__), "control_pipeline_results.txt")
    with open(results_file, "w", encoding="utf-8") as f:
        f.write(f"Quick Control Pipeline (ETH)\n")
        f.write(f"Run: {datetime.now(timezone.utc).isoformat()}\n")
        f.write(f"Config: {SYMBOL} {DAYS}d pop={POPULATION_SIZE} gen={GENERATIONS}\n")
        f.write(f"Wall time: {fmt_time(total_elapsed)}\n\n")
        f.write(f"Evolution best_fitness: {st.best_fitness:.4f}\n\n")
        for i, g in enumerate(top_genomes):
            f.write(f"Top #{i+1}: {g.get('genome_id', '?')[:16]} | fitness={g.get('fitness', 0):.4f} | "
                    f"sharpe={g.get('sharpe', 0):.3f} | trades={g.get('n_trades', 0)}\n")
        f.write(f"\nFinal: {n_full_pass}/{N_TOP_GENOMES} passed all 4 tests\n")

    logger.info(f"  Saved: {results_file}")
    return 0 if n_full_pass > 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
