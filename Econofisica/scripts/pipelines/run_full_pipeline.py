"""
Econofisica Full Pipeline: Evolution + Validation + Reality Check
================================================================

Runs end-to-end:
  1. Data check (BTCUSDT 180d 5m cache)
  2. Evolution (pop=50, gen=40, 180d, Numba+ThreadPool)
  3. Validation Pipeline on top-3 genomes:
     - Walk-Forward Matrix (WFM 5x5)
     - Monte Carlo Execution (100 sims)
     - System Parameter Permutation (SPP, +/-10%)
  4. Reality Check (100 permutations) on survivors
  5. Final report

Usage:
    .venv/Scripts/python.exe run_full_pipeline.py
"""
import asyncio
import logging
import sys
import os
import time
import uuid
from datetime import datetime, timezone

# Ensure project root is in PYTHONPATH (script lives at scripts/pipelines/)
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("pipeline")

# ── Config ────────────────────────────────────────────────────────────────────
SYMBOL = "BTCUSDT"
TIMEFRAME = "1h"
DAYS = 180
POPULATION_SIZE = 30   # actual_pop = max(5,30//41)*41 = 205
GENERATIONS = 40       # 10 explore + 30 refine (Sprint D: gen_switch=25%)
CAPITAL = 1000.0
POSITION_SIZE = 100.0
N_TOP_GENOMES = 3
N_PERMUTATIONS = 100
POLL_INTERVAL = 60  # seconds (longer polling for multi-hour run)


def fmt_time(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else f"{m}m{s:02d}s"


async def main():
    t_start = time.time()
    logger.info("=" * 70)
    logger.info("  ECONOFISICA FULL PIPELINE")
    logger.info(f"  {SYMBOL} | {TIMEFRAME} | {DAYS}d | pop={POPULATION_SIZE} | gen={GENERATIONS}")
    logger.info("=" * 70)

    # ── Step 1: Data Check ────────────────────────────────────────────────
    logger.info("")
    logger.info("STEP 1/5: Checking data availability...")

    from backend.core.data.central import central_status, get_klines_central

    status = await central_status(SYMBOL)
    candles_5m = status.get("total_candles_5m", 0)
    days_approx = status.get("days_approx", 0)
    min_candles = DAYS * 288  # 288 candles/day at 5m

    logger.info(f"  Cache: {candles_5m:,} candles 5m (~{days_approx:.0f} days)")

    if candles_5m < min_candles:
        logger.warning(f"  Insufficient data ({candles_5m} < {min_candles}). Downloading...")
        from backend.core.data.central import download_base_5m
        dl_result = await download_base_5m(SYMBOL, DAYS)
        logger.info(f"  Downloaded: {dl_result}")
        # Re-check
        status = await central_status(SYMBOL)
        candles_5m = status.get("total_candles_5m", 0)
        if candles_5m < 1000:
            logger.error(f"  FATAL: Still insufficient data ({candles_5m}). Aborting.")
            return 1

    logger.info(f"  Data OK: {candles_5m:,} candles available")

    # Load base 5m DataFrame
    df_5m = await get_klines_central(SYMBOL, "5m", DAYS, ensure_download=False)
    if df_5m is None or len(df_5m) < 1000:
        logger.error(f"  FATAL: DataFrame too small ({len(df_5m) if df_5m is not None else 0})")
        return 1
    logger.info(f"  Loaded {len(df_5m):,} bars (5m)")

    # ── Step 2: Evolution ─────────────────────────────────────────────────
    logger.info("")
    logger.info("STEP 2/5: Running Evolution...")
    logger.info(f"  Population: {POPULATION_SIZE} (actual ~{max(5, POPULATION_SIZE // 41) * 41} individuals)")
    logger.info(f"  Generations: {GENERATIONS}")
    logger.info(f"  Window: {DAYS} days | Capital: ${CAPITAL} | Position: ${POSITION_SIZE}")

    from backend.evolution.core.engine import run_evolution, get_evolution_status, get_best_genomes
    from backend.evolution.validation.walk_forward import WalkForwardConfig

    evo_task_id = str(uuid.uuid4())
    t_evo_start = time.time()

    # Sprint B: Walk-forward durante evolução (anti-overfitting)
    # 2-Phase: explore (70/30 split) → refine (walk-forward 5 janelas)
    wf_config = WalkForwardConfig(n_windows=5, aggregation="mean")

    # Launch evolution in background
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

    # Poll progress
    last_gen = -1
    while True:
        await asyncio.sleep(POLL_INTERVAL)
        evo_st = get_evolution_status(evo_task_id)
        if evo_st is None:
            logger.warning("  Status not yet available...")
            continue

        if evo_st.generation != last_gen:
            last_gen = evo_st.generation
            elapsed = fmt_time(time.time() - t_evo_start)
            early = " [EARLY STOP]" if getattr(evo_st, "early_stopped", False) else ""
            logger.info(
                f"  Gen {evo_st.generation}/{evo_st.total_generations} | "
                f"Best fitness: {evo_st.best_fitness:.4f} | "
                f"Avg: {evo_st.avg_fitness:.4f} | "
                f"Elapsed: {elapsed}{early}"
            )

        if evo_st.status in ("done", "error"):
            break

    # Wait for the task to fully complete
    try:
        await evo_task
    except Exception as e:
        logger.error(f"  Evolution task raised: {e}")

    evo_st = get_evolution_status(evo_task_id)
    t_evo_elapsed = time.time() - t_evo_start

    if evo_st is None or evo_st.status == "error":
        err = evo_st.error if evo_st else "Unknown"
        logger.error(f"  EVOLUTION FAILED: {err}")
        return 1

    logger.info(f"  EVOLUTION COMPLETE in {fmt_time(t_evo_elapsed)}")
    logger.info(f"  Final best fitness: {evo_st.best_fitness:.4f}")
    if getattr(evo_st, "early_stopped", False):
        logger.warning("  NOTE: Evolution was early-stopped (DSR < 0.5 after gen 20)")

    # Get top-3 genomes
    top_genomes = get_best_genomes(evo_task_id, top_n=N_TOP_GENOMES)
    if not top_genomes:
        logger.error("  No genomes found after evolution!")
        return 1

    logger.info(f"  Top {len(top_genomes)} genomes:")
    for i, g in enumerate(top_genomes):
        logger.info(
            f"    #{i+1} | ID: {g.get('genome_id', '?')[:12]}... | "
            f"Fitness: {g.get('fitness', 0):.4f} | "
            f"Sharpe: {g.get('sharpe', 0):.3f} | "
            f"Sortino: {g.get('sortino', 0):.3f} | "
            f"Trades: {g.get('n_trades', 0)} | "
            f"DSR: {g.get('dsr', 0):.3f}"
        )

    # ── Step 3: Validation Pipeline (WFM + MC + SPP) ─────────────────────
    # NOTE (Sprint 10): Validation is now also run AUTOMATICALLY inside
    # portfolio_engine.py after per-coin evolution completes. This step
    # remains for single-symbol pipeline runs and diagnostic purposes.
    logger.info("")
    logger.info("STEP 3/5: Running Validation Pipeline (WFM + MC + SPP)...")

    from backend.evolution.validation.robustness import run_validation_pipeline, get_validation_status

    val_task_id = str(uuid.uuid4())
    t_val_start = time.time()

    # Format genomes for validation (expects list of dicts)
    genome_dicts = []
    for g in top_genomes:
        gd = g.get("genome", g)
        if "genome_id" not in gd and "genome_id" in g:
            gd["genome_id"] = g["genome_id"]
        genome_dicts.append(gd)

    val_task = asyncio.create_task(
        run_validation_pipeline(
            task_id=val_task_id,
            genomes=genome_dicts,
            symbol=SYMBOL,
            days=DAYS,
            capital=CAPITAL,
            position_size=POSITION_SIZE,
        )
    )

    # Poll validation progress
    while True:
        await asyncio.sleep(POLL_INTERVAL)
        val_st = get_validation_status(val_task_id)
        if val_st is None:
            continue

        elapsed = fmt_time(time.time() - t_val_start)
        logger.info(
            f"  Phase: {val_st.phase} | "
            f"Candidates: {val_st.candidates_remaining}/{val_st.candidates_initial} | "
            f"Elapsed: {elapsed}"
        )

        if val_st.status in ("done", "error"):
            break

    try:
        await val_task
    except Exception as e:
        logger.error(f"  Validation task raised: {e}")

    val_st = get_validation_status(val_task_id)
    t_val_elapsed = time.time() - t_val_start

    if val_st is None or val_st.status == "error":
        err = val_st.error if val_st else "Unknown"
        logger.error(f"  VALIDATION FAILED: {err}")
        return 1

    logger.info(f"  VALIDATION COMPLETE in {fmt_time(t_val_elapsed)}")
    logger.info(f"  Survivors: {val_st.candidates_remaining}/{val_st.candidates_initial}")

    # Print per-genome validation results
    validation_results = val_st.results if hasattr(val_st, "results") else []
    survivors_for_rc = []

    for vr in validation_results:
        gid = vr.get("genome_id", "?")[:12]
        stages = vr.get("stages_passed", 0)
        overall = vr.get("overall_passes", False)

        wfm = vr.get("wf_matrix", {})
        mc = vr.get("mc_execution", {})
        spp = vr.get("spp", {})

        wfm_pass = wfm.get("passes", False) if wfm else False
        mc_pass = mc.get("passes", False) if mc else False
        spp_pass = spp.get("passes", False) if spp else False

        wfm_detail = f"stability={wfm.get('stability_ratio', 0):.2f}, mean_sortino={wfm.get('mean_sortino', 0):.3f}" if wfm else "N/A"
        mc_detail = f"p5={mc.get('p5_sortino', 0):.3f}, degrad={mc.get('degradation_pct', 0):.1f}%" if mc else "N/A"
        spp_detail = f"robust={spp.get('robustness_score', 0):.2f}, sensitive={spp.get('sensitive_params', [])}" if spp else "N/A"

        status_str = "PASS" if overall else f"FAIL (stage {stages}/3)"

        logger.info(f"  Genome {gid}... [{status_str}]")
        logger.info(f"    WFM: {'PASS' if wfm_pass else 'FAIL'} | {wfm_detail}")
        logger.info(f"    MC:  {'PASS' if mc_pass else 'FAIL'} | {mc_detail}")
        logger.info(f"    SPP: {'PASS' if spp_pass else 'FAIL'} | {spp_detail}")

        if overall:
            survivors_for_rc.append(vr)

    # ── Step 4: Reality Check (Permutation Test) ─────────────────────────
    logger.info("")
    logger.info("STEP 4/5: Running Reality Check (White's Permutation Test)...")

    from backend.evolution.validation.reality_check import permutation_test
    from backend.evolution.core.genome import StrategyGenome
    from backend.core.data.central import TIMEFRAME_MINUTES

    rc_results = []

    if not survivors_for_rc:
        logger.warning("  No genomes survived validation pipeline. Running Reality Check on ALL top-3 for diagnostic.")
        # Run on all top-3 anyway for diagnostic purposes
        rc_candidates = validation_results if validation_results else [{"genome_dict": gd, "genome_id": gd.get("genome_id", "?")} for gd in genome_dicts]
    else:
        rc_candidates = survivors_for_rc

    # Prepare 15m data for reality check
    df_15m = df_5m.resample(f"{TIMEFRAME_MINUTES.get('15m', 15)}min").agg({
        "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
    }).dropna()

    df_4h = df_5m.resample(f"{TIMEFRAME_MINUTES.get('4h', 240)}min").agg({
        "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
    }).dropna()

    logger.info(f"  Testing {len(rc_candidates)} genome(s) with {N_PERMUTATIONS} permutations each...")

    for i, cand in enumerate(rc_candidates):
        gd = cand.get("genome_dict", cand.get("genome", cand))
        gid = cand.get("genome_id", gd.get("genome_id", f"genome_{i}"))
        gid_short = str(gid)[:12]

        logger.info(f"  [{i+1}/{len(rc_candidates)}] Genome {gid_short}...")
        t_rc_start = time.time()

        try:
            genome_obj = StrategyGenome.from_dict(gd)
            rc_result = permutation_test(
                genome=genome_obj,
                df=df_15m,
                n_permutations=N_PERMUTATIONS,
                capital=CAPITAL,
                position_size=POSITION_SIZE,
                significance=0.05,
                macro_df=df_4h,
            )
            t_rc_elapsed = time.time() - t_rc_start

            rc_pass = rc_result.get("passes", False)
            p_val = rc_result.get("p_value", 1.0)
            obs_sortino = rc_result.get("observed_sortino", 0)
            null_mean = rc_result.get("null_mean", 0)
            percentile = rc_result.get("percentile", 0)

            logger.info(
                f"    {'PASS' if rc_pass else 'FAIL'} | "
                f"p-value={p_val:.3f} | "
                f"observed_sortino={obs_sortino:.3f} | "
                f"null_mean={null_mean:.3f} | "
                f"percentile={percentile:.1f}% | "
                f"Time: {fmt_time(t_rc_elapsed)}"
            )

            rc_results.append({
                "genome_id": gid,
                "genome_id_short": gid_short,
                "passes": rc_pass,
                "p_value": p_val,
                "observed_sortino": obs_sortino,
                "null_mean": null_mean,
                "percentile": percentile,
                "from_validation": cand in survivors_for_rc,
            })
        except Exception as e:
            logger.error(f"    ERROR: {e}")
            rc_results.append({
                "genome_id": gid,
                "genome_id_short": gid_short,
                "passes": False,
                "p_value": 1.0,
                "observed_sortino": 0,
                "error": str(e),
                "from_validation": cand in survivors_for_rc,
            })

    # ── Step 5: Final Report ──────────────────────────────────────────────
    logger.info("")
    logger.info("=" * 70)
    logger.info("  FINAL REPORT")
    logger.info("=" * 70)

    total_elapsed = time.time() - t_start
    logger.info(f"  Total time: {fmt_time(total_elapsed)}")
    logger.info(f"  Evolution: {fmt_time(t_evo_elapsed)} | Validation: {fmt_time(t_val_elapsed)}")
    logger.info("")

    # Summary table
    logger.info("  GENOME         | WFM    | MC     | SPP    | REALITY | VERDICT")
    logger.info("  " + "-" * 64)

    n_full_pass = 0
    elimination_reasons = []

    for vr in validation_results:
        gid = str(vr.get("genome_id", "?"))[:12]
        wfm = vr.get("wf_matrix", {})
        mc = vr.get("mc_execution", {})
        spp = vr.get("spp", {})

        wfm_p = "PASS" if (wfm and wfm.get("passes")) else "FAIL"
        mc_p = "PASS" if (mc and mc.get("passes")) else "FAIL"
        spp_p = "PASS" if (spp and spp.get("passes")) else "FAIL"

        # Find RC result for this genome
        rc_match = next((r for r in rc_results if str(r["genome_id"])[:12] == gid), None)
        rc_p = "PASS" if (rc_match and rc_match.get("passes")) else "FAIL"
        if rc_match is None:
            rc_p = "SKIP"

        all_pass = all([
            wfm and wfm.get("passes"),
            mc and mc.get("passes"),
            spp and spp.get("passes"),
            rc_match and rc_match.get("passes"),
        ])
        verdict = "ALPHA" if all_pass else "REJECT"
        if all_pass:
            n_full_pass += 1

        logger.info(f"  {gid:14s} | {wfm_p:6s} | {mc_p:6s} | {spp_p:6s} | {rc_p:7s} | {verdict}")

        # Track elimination reason
        if not all_pass:
            if not (wfm and wfm.get("passes")):
                reason = f"WFM: stability={wfm.get('stability_ratio', 0):.2f} (need >1.5), mean_sortino={wfm.get('mean_sortino', 0):.3f}"
            elif not (mc and mc.get("passes")):
                reason = f"MC: p5_sortino={mc.get('p5_sortino', 0):.3f} (need >0)"
            elif not (spp and spp.get("passes")):
                reason = f"SPP: robustness={spp.get('robustness_score', 0):.2f} (need >=0.60)"
            elif rc_match and not rc_match.get("passes"):
                reason = f"Reality Check: p_value={rc_match.get('p_value', 1.0):.3f} (need <0.05)"
            else:
                reason = "Skipped later stages"
            elimination_reasons.append((gid, reason))

    logger.info("")
    logger.info(f"  RESULT: {n_full_pass}/{len(validation_results)} genomes passed ALL 4 tests")

    if n_full_pass > 0:
        logger.info("  >>> ALPHA DETECTED — System shows statistically significant edge <<<")
    else:
        logger.info("  >>> NO ALPHA — All genomes eliminated during validation <<<")
        logger.info("")
        logger.info("  Elimination details:")
        for gid, reason in elimination_reasons:
            logger.info(f"    {gid}: {reason}")

    # ── Write results to file for STATUS.md update ────────────────────────
    results_file = os.path.join(os.path.dirname(__file__), "pipeline_results.txt")
    with open(results_file, "w", encoding="utf-8") as f:
        f.write(f"Pipeline Run: {datetime.now(timezone.utc).isoformat()}\n")
        f.write(f"Symbol: {SYMBOL} | TF: {TIMEFRAME} | Days: {DAYS}\n")
        f.write(f"Pop: {POPULATION_SIZE} | Gen: {GENERATIONS}\n")
        f.write(f"Total time: {fmt_time(total_elapsed)}\n")
        f.write(f"Evolution time: {fmt_time(t_evo_elapsed)}\n")
        f.write(f"Validation time: {fmt_time(t_val_elapsed)}\n\n")

        f.write(f"Evolution best fitness: {evo_st.best_fitness:.4f}\n")
        if getattr(evo_st, "early_stopped", False):
            f.write("NOTE: Early stopped (DSR < 0.5)\n")
        f.write(f"\nTop {len(top_genomes)} genomes:\n")
        for i, g in enumerate(top_genomes):
            f.write(f"  #{i+1} | {g.get('genome_id', '?')[:16]} | fitness={g.get('fitness',0):.4f} | sharpe={g.get('sharpe',0):.3f} | sortino={g.get('sortino',0):.3f} | trades={g.get('n_trades',0)} | dsr={g.get('dsr',0):.3f}\n")

        f.write(f"\nValidation Pipeline:\n")
        f.write(f"  Initial: {val_st.candidates_initial} | Survivors: {val_st.candidates_remaining}\n")
        for vr in validation_results:
            gid = str(vr.get("genome_id", "?"))[:16]
            f.write(f"\n  Genome {gid}:\n")
            wfm = vr.get("wf_matrix", {})
            mc = vr.get("mc_execution", {})
            spp = vr.get("spp", {})
            if wfm:
                f.write(f"    WFM: {'PASS' if wfm.get('passes') else 'FAIL'} | stability={wfm.get('stability_ratio',0):.2f} | mean_sortino={wfm.get('mean_sortino',0):.3f} | std={wfm.get('std_sortino',0):.3f}\n")
            if mc:
                f.write(f"    MC:  {'PASS' if mc.get('passes') else 'FAIL'} | p5={mc.get('p5_sortino',0):.3f} | mean={mc.get('mean_sortino',0):.3f} | degradation={mc.get('degradation_pct',0):.1f}%\n")
            if spp:
                f.write(f"    SPP: {'PASS' if spp.get('passes') else 'FAIL'} | robustness={spp.get('robustness_score',0):.2f} | sensitive={spp.get('sensitive_params', [])}\n")

        f.write(f"\nReality Check:\n")
        for rc in rc_results:
            gid = str(rc.get("genome_id", "?"))[:16]
            f.write(f"  {gid}: {'PASS' if rc.get('passes') else 'FAIL'} | p_value={rc.get('p_value',1.0):.3f} | observed_sortino={rc.get('observed_sortino',0):.3f} | null_mean={rc.get('null_mean',0):.3f}\n")

        f.write(f"\nFINAL: {n_full_pass}/{len(validation_results)} passed ALL 4 tests\n")
        if elimination_reasons:
            f.write("\nElimination reasons:\n")
            for gid, reason in elimination_reasons:
                f.write(f"  {gid}: {reason}\n")

    logger.info(f"\n  Results saved to: {results_file}")
    logger.info("=" * 70)

    return 0 if n_full_pass > 0 else 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
