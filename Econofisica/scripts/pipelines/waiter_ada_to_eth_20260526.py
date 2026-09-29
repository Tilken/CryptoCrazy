"""Waiter ADA→ETH (Felipe 2026-05-26).

Aguarda ADA evolução terminar e relança ETH v2 com mesma config (730d/TF=4h/
physics=1h/CPCV-alt). Roda como standalone background process. Resiliente a
exit do wrapper PowerShell parent (PID 4376).

Detecção de "ADA done":
- Linha "[ADAUSDT] DONE in" no log mais recente, OU
- JSON `genomes_ada_*_*.json` cuja mtime > inicio_do_waiter E status=done
  no validation block.

Lança ETH com mesmo conjunto de env vars do run_full_v2_20260525.ps1 +
prioridade BelowNormal pra não brigar com paper trading.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOGS = ROOT / "logs"
RESULTS = ROOT / "results"
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"

# Mesmas env vars do run_full_v2_20260525.ps1
ENV_V2 = {
    "ECONO_TIMEFRAME": "4h",
    "ECONO_EVOLUTION_DAYS": "730",
    "ECONO_MIN_HOLD_HOURS": "4",
    "ECONO_VALIDATION_MODE": "random",
    "ECONO_VALIDATION_FOLDS": "8",
    "ECONO_VALIDATION_PURGE_DAYS": "3",
    "ECONO_PHYSICS_TIMEFRAME": "1h",
}

POLL_INTERVAL_S = 60
START_TS = time.time()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | waiter | %(message)s",
)
log = logging.getLogger("waiter")


def _latest_ada_log() -> Path | None:
    logs = sorted(LOGS.glob("v2_multi_coin_ADAUSDT_*.log"))
    return logs[-1] if logs else None


def _ada_done_in_log(log_path: Path) -> bool:
    try:
        with log_path.open("r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if "[ADAUSDT] DONE in" in line:
                    return True
    except Exception:
        pass
    return False


def _ada_json_post_validation() -> Path | None:
    """Retorna path do JSON ADA com validation.status=done E mtime > START_TS."""
    for fn in sorted(RESULTS.glob("genomes_ada_*_*.json")):
        try:
            mtime = fn.stat().st_mtime
            if mtime < START_TS - 300:  # ignora ADA antigos (-5 min margem)
                continue
            d = json.load(fn.open("r", encoding="utf-8"))
            val = d.get("validation") or {}
            if val.get("status") == "done" and val.get("phase") == "done":
                return fn
        except Exception:
            continue
    return None


def _eth_already_relaunched() -> bool:
    """Detecta se alguém já relançou ETH após o start do waiter."""
    for fn in LOGS.glob("v2_multi_coin_ETHUSDT_*.log"):
        if fn.stat().st_mtime > START_TS - 60:
            return True
    return False


def launch_eth_low_priority() -> int:
    """Lança ETH v2 com prioridade BelowNormal. Retorna PID."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = LOGS / f"v2_multi_coin_ETHUSDT_{ts}.log"

    env = os.environ.copy()
    env.update(ENV_V2)
    env["PYTHONIOENCODING"] = "utf-8"

    log.info(f"Lançando ETH v2 → {log_path}")

    # Windows: CREATE_NEW_PROCESS_GROUP + BELOW_NORMAL_PRIORITY_CLASS
    creation_flags = 0
    try:
        import subprocess as sp
        creation_flags = sp.CREATE_NEW_PROCESS_GROUP | 0x00004000  # BELOW_NORMAL_PRIORITY_CLASS
    except Exception:
        creation_flags = 0

    cmd = [
        str(PYTHON), "-u",
        str(ROOT / "scripts" / "pipelines" / "run_multi_coin.py"),
        "ETHUSDT",
    ]
    fout = log_path.open("w", encoding="utf-8")
    proc = subprocess.Popen(
        cmd, cwd=str(ROOT), env=env, stdout=fout, stderr=subprocess.STDOUT,
        creationflags=creation_flags,
    )
    log.info(f"ETH v2 PID={proc.pid} log={log_path}")
    return proc.pid


def main():
    log.info(f"Waiter iniciado. ROOT={ROOT}")
    log.info(f"Aguardando ADA done. Poll a cada {POLL_INTERVAL_S}s.")
    log.info(f"Env vars que serão aplicados a ETH: {ENV_V2}")

    if not PYTHON.exists():
        log.error(f"Python venv não encontrado: {PYTHON}")
        sys.exit(2)

    consecutive_done = 0
    while True:
        try:
            ada_log = _latest_ada_log()
            if ada_log is None:
                log.info("Sem log ADA ainda; aguardando o wrapper...")
            else:
                done_log = _ada_done_in_log(ada_log)
                json_ok = _ada_json_post_validation()
                if done_log and json_ok:
                    consecutive_done += 1
                    log.info(f"ADA detectado DONE (log + JSON {json_ok.name}). consec={consecutive_done}")
                    if consecutive_done >= 2:  # confirma 2 ciclos pra evitar race
                        break
                else:
                    consecutive_done = 0
                    log.info(f"ADA still running. log_done={done_log} json_ok={bool(json_ok)} log_mtime={datetime.fromtimestamp(ada_log.stat().st_mtime).strftime('%H:%M:%S')}")

            if _eth_already_relaunched():
                log.warning("Outro processo já relançou ETH; saindo do waiter.")
                sys.exit(0)
        except Exception as e:
            log.exception(f"poll erro: {e}")
        time.sleep(POLL_INTERVAL_S)

    log.info("ADA confirmado done. Aguardando 30s pra wrapper finalizar gracefully...")
    time.sleep(30)

    if _eth_already_relaunched():
        log.warning("ETH já foi relançado durante a janela de cortesia; saindo.")
        sys.exit(0)

    pid = launch_eth_low_priority()
    log.info(f"ETH v2 lançado. PID={pid}. Waiter encerrando.")


if __name__ == "__main__":
    main()
