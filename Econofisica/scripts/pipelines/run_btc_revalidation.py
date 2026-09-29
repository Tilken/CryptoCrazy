"""
BTC re-validation standalone.

Lê os 3 top genomas de results/genomes_btc_a0eb350f_1779339816.json (que
ficaram com validation.status=error após SPP timeout 3600s em 2026-05-21)
e re-roda WFM/MC/SPP com o timeout SPP novo de 7200s (commit 6c0b560).

Sobrescreve o JSON original com:
  - save_stage="post_validation"
  - validation.phase="done"
  - validation.status=<ok ou error final>
  - validation.results=<resultados completos>

Mantém o evo_task_id original na linhagem. O val_task_id é novo (cada
re-validação tem o seu, registrado em validation.task_id).

Usage:
    .venv/Scripts/python.exe scripts/pipelines/run_btc_revalidation.py
"""
import asyncio
import json
import logging
import os
import sys
import time
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("btc_reval")

SYMBOL = "BTCUSDT"
DAYS = 365
CAPITAL = 1000.0
POSITION_SIZE = 100.0
POLL_INTERVAL = 10
JSON_PATH = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "..",
    "results", "genomes_btc_a0eb350f_1779339816.json",
))


def fmt_time(seconds: float) -> str:
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else f"{m}m{s:02d}s"


async def main() -> int:
    t_start = time.time()

    if not os.path.exists(JSON_PATH):
        logger.error(f"JSON nao encontrado: {JSON_PATH}")
        return 1

    with open(JSON_PATH, "r") as f:
        payload = json.load(f)

    top_genomes = payload.get("top_genomes", [])
    if len(top_genomes) < 1:
        logger.error("Nenhum top_genome no JSON")
        return 1

    genome_dicts = [g["genome"] for g in top_genomes[:3]]
    logger.info(
        f"Carregados {len(genome_dicts)} genomas de {os.path.basename(JSON_PATH)} "
        f"(evo_task_id={payload.get('evo_task_id', 'unknown')[:8]})"
    )

    from backend.evolution.validation.robustness import (
        run_validation_pipeline,
        get_validation_status,
        _PHASE_TIMEOUT_SECONDS,
    )
    logger.info(
        f"Timeouts ativos: WFM={_PHASE_TIMEOUT_SECONDS['wfm']}s, "
        f"MC={_PHASE_TIMEOUT_SECONDS['mc']}s, SPP={_PHASE_TIMEOUT_SECONDS['spp']}s"
    )

    val_task_id = str(uuid.uuid4())
    print(f"VAL_TASK_ID={val_task_id}")
    sys.stdout.flush()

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
        await asyncio.sleep(POLL_INTERVAL)
        vst = get_validation_status(val_task_id)
        if vst:
            elapsed = fmt_time(time.time() - t_start)
            logger.info(
                f"[{SYMBOL}] {vst.phase} | remaining={vst.candidates_remaining}/{vst.candidates_initial} "
                f"| {elapsed}"
            )
        sys.stdout.flush()
    await val_task

    vst = get_validation_status(val_task_id)
    final_phase = vst.phase if vst else None
    final_status = vst.status if vst else None
    final_results = vst.results if vst else None
    final_error = vst.error if vst else None

    payload["saved_at_final"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    payload["save_stage"] = "post_validation"
    payload["validation"] = {
        "task_id": val_task_id,
        "phase": final_phase,
        "status": final_status,
        "error": final_error,
        "results": final_results,
    }

    try:
        with open(JSON_PATH, "w") as f:
            json.dump(payload, f, indent=2, default=str)
        logger.info(
            f"[{SYMBOL}] JSON re-salvo (phase={final_phase} status={final_status}) "
            f"-> {os.path.basename(JSON_PATH)}"
        )
    except Exception as e:
        logger.error(f"Falha ao re-salvar JSON: {e}")
        return 2

    total = fmt_time(time.time() - t_start)
    print(f"\n[{SYMBOL}] RE-VAL DONE in {total}")
    print(f"  val_task_id={val_task_id}")
    print(f"  phase={final_phase}  status={final_status}")
    if final_error:
        print(f"  error={final_error}")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
