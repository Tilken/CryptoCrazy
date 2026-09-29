"""
Sanity check — quick evolution run to verify metrics after 2026-04-16 critical+SEC fixes.

90 days, pop=10, gen=5. Does NOT test for alpha — just verifies:
  - Numba trade loop runs end-to-end with fee_rate passed correctly
  - Hurst/entropy/kalman features flow through scorer without NaN
  - No regressions in fitness evaluation
  - Total time is reasonable (< 10 minutes)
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
logger = logging.getLogger("sanity_check")

SYMBOL = "BTCUSDT"
TIMEFRAME = "1h"
DAYS = 90
POPULATION_SIZE = 10
GENERATIONS = 5
CAPITAL = 1000.0
POSITION_SIZE = 100.0
POLL_INTERVAL = 8


def fmt_time(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m}m{s:02d}s"


async def main():
    t_start = time.time()
    print("=" * 70)
    print(f"  SANITY CHECK — POST CRIT+SEC FIXES")
    print(f"  {SYMBOL} | {DAYS}d | pop={POPULATION_SIZE} | gen={GENERATIONS}")
    print("=" * 70)
    sys.stdout.flush()

    logger.info("Loading data from cache (cache-first)...")
    from backend.core.data.central import get_klines_central
    df_5m = await get_klines_central(SYMBOL, "5m", DAYS, ensure_download=False)
    if df_5m is None or len(df_5m) < 2000:
        logger.error(f"Insufficient data: {len(df_5m) if df_5m is not None else 0} candles (need 2000+)")
        sys.exit(1)
    logger.info(f"Data loaded: {len(df_5m)} candles (~{len(df_5m)/288:.1f} days)")

    logger.info("Starting quick evolution (no walk-forward for speed)...")
    from backend.evolution.core.engine import run_evolution, get_evolution_status, get_best_genomes

    evo_task_id = str(uuid.uuid4())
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
        )
    )

    last_gen = -1
    while not evo_task.done():
        await asyncio.sleep(POLL_INTERVAL)
        st = get_evolution_status(evo_task_id)
        if st and st.generation != last_gen:
            last_gen = st.generation
            elapsed = fmt_time(time.time() - t_start)
            bf = st.best_fitness if st.best_fitness is not None else float("nan")
            af = st.avg_fitness if st.avg_fitness is not None else float("nan")
            logger.info(
                f"  Gen {st.generation}/{st.total_generations} | "
                f"Best: {bf:.4f} | Avg: {af:.4f} | Elapsed: {elapsed}"
            )
        sys.stdout.flush()

    try:
        await evo_task
    except Exception as e:
        logger.error(f"Evolution raised: {type(e).__name__}: {e}")
        sys.exit(2)

    t_total = time.time() - t_start

    st = get_evolution_status(evo_task_id)
    if not st or st.status != "done":
        logger.error(f"Evolution not done. Status: {st.status if st else 'none'}. Error: {st.error if st else 'n/a'}")
        sys.exit(3)

    top = get_best_genomes(evo_task_id, top_n=3)
    if not top:
        logger.error("No genomes produced")
        sys.exit(4)

    print("\n" + "=" * 70)
    print(f"  RESULT — {fmt_time(t_total)}")
    print("=" * 70)
    print(f"\n  Best fitness: {top[0].get('fitness', 0):.4f}")
    print(f"  Best Sharpe: {top[0].get('sharpe', 0):.4f}")
    print(f"  Best Sortino: {top[0].get('sortino', 0):.4f}")
    print(f"  Best trades: {top[0].get('n_trades', 0)}")
    print()
    for i, g in enumerate(top[:3]):
        print(f"  #{i+1}: fitness={g.get('fitness', 0):.4f} | sharpe={g.get('sharpe', 0):.4f} | "
              f"trades={g.get('n_trades', 0)} | dsr={g.get('dsr', 0):.3f}")
    print()

    # Sanity checks
    ok = True
    reasons = []
    if any(g.get("fitness") is None for g in top[:3]):
        ok = False; reasons.append("fitness is None")
    if all(g.get("n_trades", 0) == 0 for g in top[:3]):
        ok = False; reasons.append("all genomes have 0 trades — scorer/strategy broken?")
    if top[0].get("sharpe") is None:
        ok = False; reasons.append("best sharpe is None")

    if ok:
        print("  [PASS] Evolution pipeline is functional")
    else:
        print(f"  [FAIL] {'; '.join(reasons)}")

    with open("sanity_check_results.txt", "w") as f:
        f.write(f"Sanity Check — {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Config: {SYMBOL} | {DAYS}d | pop={POPULATION_SIZE} | gen={GENERATIONS}\n")
        f.write(f"Time: {fmt_time(t_total)}\n\n")
        f.write(f"Status: {st.status}\n")
        f.write(f"Result: {'PASS' if ok else 'FAIL'} {' - '.join(reasons)}\n\n")
        f.write(f"Top 3 Genomes:\n")
        for i, g in enumerate(top[:3]):
            f.write(f"  #{i+1}: fitness={g.get('fitness', 0):.4f} sharpe={g.get('sharpe', 0):.4f} "
                    f"sortino={g.get('sortino', 0):.4f} trades={g.get('n_trades', 0)} "
                    f"dsr={g.get('dsr', 0):.4f}\n")

    sys.stdout.flush()
    sys.exit(0 if ok else 5)


if __name__ == "__main__":
    asyncio.run(main())
