"""
Multi-coin evolution pipeline (per-symbol, sequential).

Runs evolution (pop=40, gen=15, 365d) + WFM/MC/SPP validation for a single
symbol passed as CLI arg. Persists top-3 genomes to results/genomes_<sym>_*.json.

Usage:
    .venv/Scripts/python.exe scripts/pipelines/run_multi_coin.py ETHUSDT
"""
import asyncio
import argparse
import logging
import sys
import os
import time
import uuid
import json

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("multi_coin")

# v2 2026-05-25: TF primária 4h (era 1h); 730d janela (era 365d). MTF 1h/4h/1d.
TIMEFRAME = os.environ.get("ECONO_TIMEFRAME", "4h")
DAYS = int(os.environ.get("ECONO_EVOLUTION_DAYS", "730"))
POPULATION_SIZE = int(os.environ.get("ECONO_POP_SIZE", "40"))
GENERATIONS = int(os.environ.get("ECONO_GENERATIONS", "15"))
CAPITAL = 1000.0
POSITION_SIZE = 100.0
POLL_INTERVAL = 15


def fmt_time(seconds: float) -> str:
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else f"{m}m{s:02d}s"


async def run_for_symbol(symbol: str) -> int:
    t_start = time.time()
    print("=" * 70)
    print(f"  EVOLUTION PIPELINE — {symbol}")
    print(f"  {DAYS}d | pop={POPULATION_SIZE} | gen={GENERATIONS} | tf={TIMEFRAME}")
    print("=" * 70)
    sys.stdout.flush()

    from backend.core.data.central import get_klines_central
    df_5m = await get_klines_central(symbol, "5m", DAYS, ensure_download=True)
    if df_5m is None or len(df_5m) < 5000:
        logger.error(f"[{symbol}] Insufficient data: {len(df_5m) if df_5m is not None else 0} candles")
        return 1
    logger.info(f"[{symbol}] Data: {len(df_5m)} candles (~{len(df_5m)/288:.0f} days)")

    from backend.evolution.core.engine import run_evolution, get_evolution_status, get_best_genomes
    from backend.evolution.validation.walk_forward import WalkForwardConfig

    evo_task_id = str(uuid.uuid4())
    wf_config = WalkForwardConfig(n_windows=5, aggregation="mean")

    evo_task = asyncio.create_task(
        run_evolution(
            task_id=evo_task_id,
            df_base_5m=df_5m,
            symbol=symbol,
            timeframe=TIMEFRAME,
            population_size=POPULATION_SIZE,
            generations=GENERATIONS,
            capital=CAPITAL,
            position_size=POSITION_SIZE,
            wf_config=wf_config,
        )
    )

    while not evo_task.done():
        await asyncio.sleep(POLL_INTERVAL)
        st = get_evolution_status(evo_task_id)
        if st:
            elapsed = fmt_time(time.time() - t_start)
            # Bug B2 fix: best_fitness pode ser None durante avaliação inicial da pop
            # (Gen 0 leva ~75 min em 365d). NÃO confundir com falha — não matar processo.
            if st.best_fitness is None:
                logger.info(
                    f"[{symbol}] Gen {st.generation}/{st.total_generations} | "
                    f"Evaluating initial pop... | Avg: {st.avg_fitness:.4f} | {elapsed} "
                    f"(Gen 0 normalmente ~75min em 365d × pop=40 — não matar)"
                )
            else:
                logger.info(
                    f"[{symbol}] Gen {st.generation}/{st.total_generations} | "
                    f"Best: {st.best_fitness:.4f} | Avg: {st.avg_fitness:.4f} | {elapsed}"
                )
        sys.stdout.flush()

    await evo_task
    t_evo = time.time() - t_start

    st = get_evolution_status(evo_task_id)
    if not st or st.status != "done":
        logger.error(f"[{symbol}] Evolution failed: {st.error if st else 'no status'}")
        return 1

    top_genomes = get_best_genomes(evo_task_id, top_n=3)
    if not top_genomes:
        logger.error(f"[{symbol}] No genomes found!")
        return 1
    logger.info(f"[{symbol}] Evolution done in {fmt_time(t_evo)}")

    # ── Save 1/2: pré-validação ────────────────────────────────────────────
    # Lição do run e071c1aa (2026-05-12): top-3 genomas perdidos quando o
    # processo morreu durante validação. Solução: salvar genomas em JSON
    # ANTES de chamar validação. Re-save pós-validação acontece depois.
    os.makedirs("results", exist_ok=True)
    sym_short = symbol.replace("USDT", "").lower()
    recovery_path = os.path.join(
        "results",
        f"genomes_{sym_short}_{evo_task_id[:8]}_{int(time.time())}.json",
    )
    pre_validation_payload = {
        "evo_task_id": evo_task_id,
        "symbol": symbol,
        "days": DAYS,
        "population_size": POPULATION_SIZE,
        "generations": GENERATIONS,
        "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "save_stage": "pre_validation",
        "top_genomes": top_genomes[:3],
    }
    with open(recovery_path, "w") as f:
        json.dump(pre_validation_payload, f, indent=2, default=str)
    logger.info(f"[{symbol}] Top genomes (pré-validação) -> {recovery_path}")

    logger.info(f"[{symbol}] Starting validation (WFM/MC/SPP)...")
    from backend.evolution.validation.robustness import run_validation_pipeline, get_validation_status

    val_task_id = str(uuid.uuid4())
    genome_dicts = [g["genome"] for g in top_genomes[:3]]

    val_task = asyncio.create_task(
        run_validation_pipeline(
            task_id=val_task_id,
            genomes=genome_dicts,
            symbol=symbol,
            days=DAYS,
            capital=CAPITAL,
            position_size=POSITION_SIZE,
        )
    )
    while not val_task.done():
        await asyncio.sleep(10)
        vst = get_validation_status(val_task_id)
        if vst:
            logger.info(f"[{symbol}] Validation: {vst.phase} | Remaining: {vst.candidates_remaining}")
        sys.stdout.flush()
    await val_task
    vst = get_validation_status(val_task_id)

    # ── Save 2/2: re-save pós-validação ─────────────────────────────────────
    # Bug B3 fix (2026-05-20): antes deste fix, o JSON era salvo só pré-validação
    # E uma vez após val_task.done(). MAS val_task pode terminar prematuramente
    # por MC timeout (Bug B1) enquanto sims de fundo continuam — resultados de
    # MC/SPP que chegavam DEPOIS do save não eram persistidos. JSON final exibia
    # phase="mc_execution" mesmo quando MC tinha completado.
    #
    # Fix: (1) timeout aumentado (B1) evita timeout normalmente; (2) este re-save
    # explícito após val_task.done() captura o estado FINAL da validação,
    # incluindo phase real ("done" se tudo passou; "error" se houve timeout).
    # Se eventual race ainda existir (sims completam após este save), o
    # status.error/phase já indicam claramente que validação foi parcial.
    final_phase = vst.phase if vst else None
    final_status = vst.status if vst else None
    final_results = vst.results if vst else None
    post_validation_payload = {
        **pre_validation_payload,
        "saved_at_final": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "save_stage": "post_validation",
        "validation": {
            "task_id": val_task_id,
            "phase": final_phase,
            "status": final_status,
            "error": vst.error if vst else None,
            "results": final_results,
        },
    }
    try:
        with open(recovery_path, "w") as f:
            json.dump(post_validation_payload, f, indent=2, default=str)
        logger.info(
            f"[{symbol}] JSON re-salvo pós-validação (phase={final_phase} "
            f"status={final_status}) -> {recovery_path}"
        )
    except Exception as e:
        logger.warning(f"[{symbol}] Could not re-save post-validation JSON: {e}")

    total = fmt_time(time.time() - t_start)
    best = top_genomes[0]
    print(f"\n[{symbol}] DONE in {total}")
    print(f"  Best fitness={best.get('fitness'):.4f} sharpe={best.get('sharpe'):.4f} "
          f"sortino={best.get('sortino', 0):.4f} trades={best.get('n_trades')} "
          f"dsr={best.get('dsr', 0):.4f}")
    sys.stdout.flush()
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("symbol", help="e.g. ETHUSDT")
    args = ap.parse_args()
    rc = asyncio.run(run_for_symbol(args.symbol.upper()))
    sys.exit(rc)


if __name__ == "__main__":
    main()
