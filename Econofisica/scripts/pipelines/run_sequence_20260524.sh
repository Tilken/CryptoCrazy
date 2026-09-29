#!/usr/bin/env bash
# Sequência ETH -> SOL -> BNB -> XRP -> ADA do zero (2026-05-24).
# Cada moeda: evolução pop=40, gen=15, 365d, TF principal 1h + MTF 15m/1h/4h
# (configs default em run_multi_coin.py) + validação WFM/MC/SPP.
#
# Pré-requisitos exercitados:
#   - fix B1 (timeouts MC 5400s) — commit c66db44
#   - fix B2 (best_fitness=None display)  — commit 60138b6
#   - fix B3 (re-save JSON pós-validação) — commit 60138b6
#   - fix SPP timeout 7200s — commit 6c0b560
#   - BTC re-validation já fez o smoke do timeout SPP 7200s
set -u
cd "$(dirname "$0")/../.." || exit 1
mkdir -p logs results

PY=./.venv/Scripts/python.exe
SYMBOLS=(ETHUSDT SOLUSDT BNBUSDT XRPUSDT ADAUSDT)

for SYM in "${SYMBOLS[@]}"; do
  LOG="logs/multi_coin_${SYM}_$(date +%Y%m%d_%H%M%S).log"
  echo "=== [$(date -Iseconds)] Starting $SYM -> $LOG"
  "$PY" -u scripts/pipelines/run_multi_coin.py "$SYM" > "$LOG" 2>&1
  RC=$?
  echo "=== [$(date -Iseconds)] $SYM finished rc=$RC"
  if [ "$RC" -ne 0 ]; then
    echo "=== $SYM FAILED — continuing with next symbol"
  fi
done

echo "=== [$(date -Iseconds)] Sequence ETH->ADA done"
