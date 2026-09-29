"""
Sprint D: Full Portfolio Evolution (BTCUSDT + ETHUSDT)
======================================================

Config: 2 symbols, 365d, pop=30, gen=40, WF 5 windows, gen_switch 25/75

Usage:
    .venv/Scripts/python.exe run_portfolio_d.py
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
logger = logging.getLogger("pipeline")

# ── Config ────────────────────────────────────────────────────────────────────
SYMBOLS = ["BTCUSDT", "ETHUSDT"]
TIMEFRAME = "1h"
DAYS = 365
POPULATION_SIZE = 30
GENERATIONS = 40
CAPITAL = 1000.0
POSITION_SIZE = 100.0
N_TOP_GENOMES = 3
N_PERMUTATIONS = 100
POLL_INTERVAL = 30


def fmt_time(seconds: float) -> str:
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else f"{m}m{s:02d}s"


async def main():
    t_start = time.time()
    print("=" * 70)
    print("  SPRINT D: FULL PORTFOLIO EVOLUTION")
    print(f"  Symbols: {SYMBOLS}")
    print(f"  {DAYS}d | pop={POPULATION_SIZE} | gen={GENERATIONS} | WF 5 windows")
    print("=" * 70)
    sys.stdout.flush()

    from backend.evolution.portfolio.engine import (
        run_portfolio_evolution, get_portfolio_status
    )
    from backend.evolution.validation.walk_forward import WalkForwardConfig

    task_id = str(uuid.uuid4())
    wf_config = WalkForwardConfig(n_windows=5, aggregation="mean")

    logger.info(f"Starting portfolio evolution: {SYMBOLS}")
    logger.info(f"  pop={POPULATION_SIZE}, gen={GENERATIONS}, days={DAYS}")

    evo_task = asyncio.create_task(
        run_portfolio_evolution(
            task_id=task_id,
            symbols=SYMBOLS,
            timeframe=TIMEFRAME,
            days=DAYS,
            population_size=POPULATION_SIZE,
            generations=GENERATIONS,
            capital=CAPITAL,
            position_size=POSITION_SIZE,
            wf_config=wf_config,
        )
    )

    while not evo_task.done():
        await asyncio.sleep(POLL_INTERVAL)
        st = get_portfolio_status(task_id)
        if st:
            elapsed = fmt_time(time.time() - t_start)
            sym_info = " | ".join(
                f"{s}:{st.symbol_status.get(s, '?')}(f={st.symbol_best_fitness.get(s, -999):.4f})"
                for s in SYMBOLS
            )
            logger.info(f"  [{st.status}] {sym_info} | Elapsed: {elapsed}")
        sys.stdout.flush()

    await evo_task

    st = get_portfolio_status(task_id)
    total_time = fmt_time(time.time() - t_start)

    print("\n" + "=" * 70)
    print("  PORTFOLIO EVOLUTION RESULTS")
    print("=" * 70)

    if st:
        print(f"\n  Status: {st.status}")
        print(f"  Time: {total_time}")

        if st.error:
            print(f"  Error: {st.error}")

        print(f"\n  Per-Symbol Results:")
        for s in SYMBOLS:
            status_s = st.symbol_status.get(s, "unknown")
            fitness_s = st.symbol_best_fitness.get(s, -999)
            genomes_s = st.best_genomes_per_symbol.get(s, [])
            print(f"    {s}: {status_s} | best_fitness={fitness_s:.4f}")
            for i, g in enumerate(genomes_s[:3]):
                gd = g.get("genome", {}) if isinstance(g, dict) else {}
                print(f"      #{i+1}: fitness={g.get('fitness', 0):.4f} "
                      f"sharpe={g.get('sharpe', 0):.4f} "
                      f"trades={g.get('n_trades', 0)}")

        if st.portfolio_result:
            pr = st.portfolio_result
            print(f"\n  Best Portfolio Method: {pr.get('method_label', '?')}")
            print(f"    Sharpe: {pr.get('portfolio_sharpe', 0):.4f}")
            print(f"    Return: {pr.get('portfolio_return', 0):.4f}")
            print(f"    Volatility: {pr.get('portfolio_volatility', 0):.4f}")
            print(f"    Max DD: {pr.get('max_drawdown', 0):.4f}")
            print(f"    Diversification: {pr.get('diversification', 0):.4f}")
            print(f"    Weights: {pr.get('weights', {})}")

        if st.comparison:
            print(f"\n  Method Comparison:")
            for method, res in st.comparison.items():
                print(f"    {res.get('method_label', method)}: "
                      f"sharpe={res.get('portfolio_sharpe', 0):.4f} "
                      f"return={res.get('portfolio_return', 0):.4f} "
                      f"dd={res.get('max_drawdown', 0):.4f}")

    print(f"\n{'=' * 70}")
    sys.stdout.flush()

    # Save results
    with open("portfolio_d_results.txt", "w") as f:
        f.write(f"Sprint D Portfolio Results\n")
        f.write(f"Date: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Symbols: {SYMBOLS}\n")
        f.write(f"Config: {DAYS}d, pop={POPULATION_SIZE}, gen={GENERATIONS}\n")
        f.write(f"WF: 5 windows, mean, gen_switch=25%\n")
        f.write(f"Time: {total_time}\n\n")
        if st:
            f.write(f"Status: {st.status}\n")
            if st.error:
                f.write(f"Error: {st.error}\n")
            for s in SYMBOLS:
                f.write(f"\n{s}: {st.symbol_status.get(s, '?')}\n")
                f.write(f"  Best fitness: {st.symbol_best_fitness.get(s, -999):.4f}\n")
                for i, g in enumerate(st.best_genomes_per_symbol.get(s, [])[:3]):
                    f.write(f"  #{i+1}: fitness={g.get('fitness', 0):.4f} "
                            f"sharpe={g.get('sharpe', 0):.4f} "
                            f"trades={g.get('n_trades', 0)}\n")
            if st.portfolio_result:
                pr = st.portfolio_result
                f.write(f"\nPortfolio: {pr.get('method_label', '?')}\n")
                f.write(f"  Sharpe: {pr.get('portfolio_sharpe', 0):.4f}\n")
                f.write(f"  Return: {pr.get('portfolio_return', 0):.4f}\n")
                f.write(f"  Weights: {pr.get('weights', {})}\n")

    logger.info("Results saved to portfolio_d_results.txt")
    sys.exit(0 if st and st.status == "done" else 1)


if __name__ == "__main__":
    asyncio.run(main())
