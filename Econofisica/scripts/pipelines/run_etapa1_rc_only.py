"""
Reality Check standalone — só RC (SPP foi MUITO lento em 365d, pulando).

Usa 30 permutações por genoma para balancear velocidade e resolução p-value (p≥0.033 detectável).
Log a CADA permutação (não só a cada 25) para diagnosticar qualquer travamento.

ETA: 30 perms × ~30-60s eval × 3 genomas = 45-90min.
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
logger = logging.getLogger("etapa1_rc")

GENOMES_JSON = "results/genomes_66f87cf3_1778698609.json"
N_PERMS = 30
CAPITAL = 1000.0
POSITION_SIZE = 100.0


def run_rc_with_progress(genome, df_15m, df_4h, n_perms=N_PERMS):
    """RC inline com log a cada permutação."""
    import numpy as np
    from backend.evolution.fitness import _evaluate_single_window_fast, _evaluate_single_window
    from backend.evolution.validation.reality_check import _permute_ohlcv

    n = len(df_15m)
    split_idx = int(n * 0.70)

    # Baseline
    t0 = time.time()
    try:
        real_result = _evaluate_single_window_fast(
            genome, df_15m,
            start_idx=split_idx, end_idx=n,
            capital=CAPITAL, position_size=POSITION_SIZE,
            macro_df=df_4h,
        )
    except Exception:
        real_result = _evaluate_single_window(
            genome, df_15m,
            start_idx=split_idx, end_idx=n,
            capital=CAPITAL, position_size=POSITION_SIZE,
            macro_df=df_4h,
        )
    obs_sortino = real_result.sortino
    logger.info(f"  baseline OOS: sortino={obs_sortino:.3f} trades={real_result.n_trades} ({int(time.time()-t0)}s)")

    nulls = []
    for i in range(n_perms):
        t_p = time.time()
        df_perm = _permute_ohlcv(df_15m, seed=42 + i)
        try:
            perm_result = _evaluate_single_window_fast(
                genome, df_perm,
                start_idx=split_idx, end_idx=n,
                capital=CAPITAL, position_size=POSITION_SIZE,
                macro_df=None,
            )
        except Exception as e:
            logger.warning(f"  perm {i+1} fallback Python: {e}")
            perm_result = _evaluate_single_window(
                genome, df_perm,
                start_idx=split_idx, end_idx=n,
                capital=CAPITAL, position_size=POSITION_SIZE,
            )
        nulls.append(perm_result.sortino)
        dt = time.time() - t_p
        if (i + 1) % 5 == 0:
            logger.info(f"  perm {i+1}/{n_perms} sortino={perm_result.sortino:.2f} dt={dt:.0f}s")

    null_arr = np.array(nulls)
    p_value = float(np.mean(null_arr >= obs_sortino))
    percentile = float(np.mean(null_arr < obs_sortino) * 100)
    return {
        "observed_sortino": round(obs_sortino, 4),
        "null_mean": round(float(null_arr.mean()), 4),
        "null_std": round(float(null_arr.std()), 4),
        "null_distribution": [round(s, 4) for s in nulls],
        "p_value": round(p_value, 4),
        "passes": p_value < 0.05,
        "percentile": round(percentile, 1),
        "n_permutations": n_perms,
        "n_trades_baseline": real_result.n_trades,
    }


async def main():
    t_start = time.time()
    print("=" * 70)
    print(f"  ETAPA 1 — Reality Check (top-3 run 66f87cf3, n_perms={N_PERMS})")
    print("=" * 70)
    sys.stdout.flush()

    with open(GENOMES_JSON) as f:
        d = json.load(f)
    symbol = d["symbol"]
    days = d["days"]
    top = d["top_genomes"]
    logger.info(f"Carregado {len(top)} genomas | {symbol} {days}d")

    from backend.evolution.core.genome import StrategyGenome
    from backend.core.data.central import get_klines_central, TIMEFRAME_MINUTES

    logger.info(f"Carregando dados {symbol} {days}d...")
    df_5m = await get_klines_central(symbol, "5m", days, ensure_download=False)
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
        logger.info(f"=== RC {i+1}/{len(top)}: {gid_short} ===")
        t_g = time.time()
        rc = run_rc_with_progress(gnm, df_15m, df_4h)
        logger.info(
            f"RC {gid_short}: obs={rc['observed_sortino']:.2f} "
            f"null_mean={rc['null_mean']:.2f} p={rc['p_value']:.4f} "
            f"passes={rc['passes']} ({int(time.time()-t_g)}s)"
        )
        results.append({
            "genome_id": g_inner["genome_id"],
            "db_fitness": g.get("fitness"),
            "db_sharpe": g.get("sharpe"),
            "db_trades": g.get("n_trades"),
            "reality_check": rc,
        })
        # Persist intermediário (incremental, sobreve se RC seguinte travar)
        out_path = f"results/etapa1_rc_only_{int(t_start)}.json"
        with open(out_path, "w") as f:
            json.dump({
                "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "evo_task_id": "66f87cf3",
                "symbol": symbol, "days": days,
                "n_perms": N_PERMS,
                "total_time_seconds": int(time.time() - t_start),
                "results": results,
            }, f, indent=2, default=str)
        logger.info(f"  → salvo parcial em {out_path}")

    print("\n" + "=" * 70)
    print("  RESUMO RC")
    print("=" * 70)
    for r in results:
        gid = r["genome_id"][:8]
        rc = r["reality_check"]
        verdict = "PASS (alpha estatístico)" if rc['passes'] else "FAIL (sem significância)"
        print(f"\n  {gid}: {verdict}")
        print(f"    Observado Sortino: {rc['observed_sortino']:.3f} ({rc['n_trades_baseline']} trades)")
        print(f"    Null distribution: mean={rc['null_mean']:.2f} std={rc['null_std']:.2f}")
        print(f"    p-value: {rc['p_value']:.4f} | percentil: {rc['percentile']:.0f}%")
    print(f"\n  Tempo total: {int(time.time() - t_start)}s")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())
