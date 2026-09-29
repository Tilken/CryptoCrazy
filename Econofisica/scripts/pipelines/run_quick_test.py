"""
Sprint C: Quick Validation Test (Anti-Overfitting Calibration Check)
====================================================================

Runs a fast evolution (pop=20, gen=10, 365d) to verify Sprint A/B fixes work:
  1. avg trades >= 40 (was ~17)
  2. top-3 genomes are different (was identical)
  3. fitness < 0.70 / Sharpe < 5 (was 0.52 / 16.8)
  4. WFM stability > 0 (was 0.00)

Usage:
    .venv/Scripts/python.exe run_quick_test.py
"""
import asyncio
import logging
import sys
import os
import time
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("quick_test")

# ── Config ────────────────────────────────────────────────────────────────────
SYMBOL = "BTCUSDT"
TIMEFRAME = "1h"
DAYS = 365
POPULATION_SIZE = 20
GENERATIONS = 10
CAPITAL = 1000.0
POSITION_SIZE = 100.0
POLL_INTERVAL = 15  # seconds


def fmt_time(seconds: float) -> str:
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else f"{m}m{s:02d}s"


async def main():
    t_start = time.time()
    print("=" * 70)
    print("  SPRINT C: QUICK VALIDATION TEST")
    print(f"  {SYMBOL} | {DAYS}d | pop={POPULATION_SIZE} | gen={GENERATIONS}")
    print("=" * 70)
    sys.stdout.flush()

    # ── Step 1: Load data ──────────────────────────────────────────────────
    logger.info("Loading data from cache...")
    from backend.core.data.central import get_klines_central
    df_5m = await get_klines_central(SYMBOL, "5m", DAYS, ensure_download=False)
    if df_5m is None or len(df_5m) < 5000:
        logger.error(f"Insufficient data: {len(df_5m) if df_5m is not None else 0} candles")
        sys.exit(1)
    logger.info(f"Data loaded: {len(df_5m)} candles (~{len(df_5m)/288:.0f} days)")

    # ── Step 2: Evolution with WF ─────────────────────────────────────────
    logger.info("Starting evolution with walk-forward (5 windows)...")
    from backend.evolution.core.engine import run_evolution, get_evolution_status, get_best_genomes
    from backend.evolution.validation.walk_forward import WalkForwardConfig

    evo_task_id = str(uuid.uuid4())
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

    # Poll progress
    while not evo_task.done():
        await asyncio.sleep(POLL_INTERVAL)
        st = get_evolution_status(evo_task_id)
        if st:
            elapsed = fmt_time(time.time() - t_start)
            logger.info(
                f"  Gen {st.generation}/{st.total_generations} | "
                f"Best fitness: {st.best_fitness:.4f} | "
                f"Avg: {st.avg_fitness:.4f} | Elapsed: {elapsed}"
            )
        sys.stdout.flush()

    await evo_task
    t_evo = time.time() - t_start

    # ── Step 3: Collect results ───────────────────────────────────────────
    st = get_evolution_status(evo_task_id)
    if not st or st.status != "done":
        logger.error(f"Evolution failed: {st.error if st else 'no status'}")
        sys.exit(1)

    top_genomes = get_best_genomes(evo_task_id, top_n=3)
    if not top_genomes:
        logger.error("No genomes found!")
        sys.exit(1)

    logger.info(f"Evolution done in {fmt_time(t_evo)}")

    # ── Step 3.5: Persist top genomes BEFORE validation (recovery safeguard) ──
    # Lição do run e071c1aa (2026-05-12): MC travou e genomas só estavam em
    # memória → 6h+ de evolução perdidas. Agora serializa em JSON antes.
    try:
        import json
        os.makedirs("results", exist_ok=True)
        recovery_path = os.path.join("results", f"genomes_{evo_task_id[:8]}_{int(time.time())}.json")
        with open(recovery_path, "w") as f:
            json.dump({
                "evo_task_id": evo_task_id,
                "symbol": SYMBOL,
                "days": DAYS,
                "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "top_genomes": top_genomes[:3],
            }, f, indent=2, default=str)
        logger.info(f"Top genomes persisted to {recovery_path}")
    except Exception as e:
        logger.warning(f"Failed to persist top genomes: {e}")

    # ── Step 4: Run WFM validation on top-3 ──────────────────────────────
    logger.info("Running WFM validation (5x5 grid)...")
    from backend.evolution.validation.robustness import run_validation_pipeline, get_validation_status
    from backend.evolution.core.genome import StrategyGenome

    val_task_id = str(uuid.uuid4())
    genome_dicts = [g["genome"] for g in top_genomes[:3]]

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
    while not val_task.done():
        await asyncio.sleep(10)
        vst = get_validation_status(val_task_id)
        if vst:
            logger.info(f"  Validation: {vst.phase} | Remaining: {vst.candidates_remaining}")
        sys.stdout.flush()
    await val_task

    vst = get_validation_status(val_task_id)

    # ── Step 5: Evaluate criteria ─────────────────────────────────────────
    print("\n" + "=" * 70)
    print("  RESULTS")
    print("=" * 70)

    # Criteria 1: avg trades >= 40
    trades_list = [g.get("n_trades", 0) for g in top_genomes[:3]]
    avg_trades = sum(trades_list) / len(trades_list) if trades_list else 0
    c1_pass = avg_trades >= 40
    print(f"\n  [{'PASS' if c1_pass else 'FAIL'}] Criterion 1: avg trades >= 40")
    print(f"         Trades per genome: {trades_list}")
    print(f"         Average: {avg_trades:.1f}")

    # Criteria 2: top-3 genomes different
    fitness_set = set(g.get("fitness", 0) for g in top_genomes[:3])
    sharpe_set = set(g.get("sharpe", 0) for g in top_genomes[:3])
    c2_pass = len(fitness_set) > 1 or len(sharpe_set) > 1
    print(f"\n  [{'PASS' if c2_pass else 'FAIL'}] Criterion 2: top-3 genomes different")
    print(f"         Fitness values: {[g.get('fitness', 0) for g in top_genomes[:3]]}")
    print(f"         Sharpe values: {[g.get('sharpe', 0) for g in top_genomes[:3]]}")

    # Criteria 3: fitness < 0.70 / sharpe < 5
    best_fitness = top_genomes[0].get("fitness", 0)
    best_sharpe = top_genomes[0].get("sharpe", 0)
    c3_pass = best_fitness < 0.70 and best_sharpe < 5.0
    print(f"\n  [{'PASS' if c3_pass else 'FAIL'}] Criterion 3: fitness < 0.70 / Sharpe < 5")
    print(f"         Best fitness: {best_fitness:.4f}")
    print(f"         Best Sharpe: {best_sharpe:.4f}")

    # Criteria 4: WFM stability > 0
    wfm_stability = 0.0
    if vst and vst.results:
        for gres in vst.results:  # List[dict]
            wfm = gres.get("wf_matrix", {})
            if wfm:
                s = wfm.get("stability_ratio", 0)
                if s > wfm_stability:
                    wfm_stability = s
    c4_pass = wfm_stability > 0
    print(f"\n  [{'PASS' if c4_pass else 'FAIL'}] Criterion 4: WFM stability > 0")
    print(f"         Best WFM stability: {wfm_stability:.4f}")

    # ── Summary ───────────────────────────────────────────────────────────
    passed = sum([c1_pass, c2_pass, c3_pass, c4_pass])
    total_time = fmt_time(time.time() - t_start)

    print(f"\n{'=' * 70}")
    print(f"  SUMMARY: {passed}/4 criteria passed | Time: {total_time}")
    if passed == 4:
        print("  VERDICT: ALL PASS — Ready for full pipeline run!")
    elif passed >= 2:
        print("  VERDICT: PARTIAL — Calibration improving, needs tuning")
    else:
        print("  VERDICT: FAIL — Overfitting still dominates")
    print(f"{'=' * 70}")

    # Write results to file
    with open("quick_test_results.txt", "w") as f:
        f.write(f"Sprint C Quick Test Results\n")
        f.write(f"Date: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Config: {SYMBOL} | {DAYS}d | pop={POPULATION_SIZE} | gen={GENERATIONS}\n")
        f.write(f"WF: 5 windows, mean aggregation, 2-phase\n")
        f.write(f"Time: {total_time}\n\n")
        f.write(f"Criterion 1 (trades>=40): {'PASS' if c1_pass else 'FAIL'} — avg={avg_trades:.1f}\n")
        f.write(f"Criterion 2 (diversity): {'PASS' if c2_pass else 'FAIL'} — fitness={list(fitness_set)}\n")
        f.write(f"Criterion 3 (no overfit): {'PASS' if c3_pass else 'FAIL'} — fit={best_fitness:.4f} sharpe={best_sharpe:.4f}\n")
        f.write(f"Criterion 4 (WFM>0): {'PASS' if c4_pass else 'FAIL'} — stability={wfm_stability:.4f}\n")
        f.write(f"\nVerdict: {passed}/4 passed\n")

        f.write(f"\nTop 3 Genomes:\n")
        for i, g in enumerate(top_genomes[:3]):
            f.write(f"  #{i+1}: fitness={g.get('fitness'):.4f} sharpe={g.get('sharpe'):.4f} "
                    f"sortino={g.get('sortino', 0):.4f} trades={g.get('n_trades')} "
                    f"dsr={g.get('dsr', 0):.4f}\n")

    logger.info(f"Results saved to quick_test_results.txt")
    sys.stdout.flush()
    sys.exit(0 if passed == 4 else 1)


if __name__ == "__main__":
    asyncio.run(main())
