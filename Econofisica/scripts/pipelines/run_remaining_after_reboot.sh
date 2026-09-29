#!/usr/bin/env bash
# Resume the multi-coin sequence after a system reboot. ETH and XRP already
# finished (genomes_eth_3cf51dbd_*.json + genomes_xrp_3f13eb50_*.json present
# in results/), so we only relaunch the four that did not complete:
#   BTC: was at Gen 13/15 when shut down
#   SOL: barely started (Phase 1 explore)
#   BNB: never ran in the post-fix pipeline (log is from pre-reset)
#   ADA: was at Phase 2 Gen 2/15
set -u
cd "$(dirname "$0")/../.." || exit 1
mkdir -p logs results

PY=./.venv/Scripts/python.exe
SYMBOLS=(BTCUSDT SOLUSDT BNBUSDT ADAUSDT)

for SYM in "${SYMBOLS[@]}"; do
  LOG="logs/multi_coin_${SYM}_$(date +%Y%m%d_%H%M%S).log"
  echo "=== [$(date -Iseconds)] Resume $SYM -> $LOG"
  "$PY" -u scripts/pipelines/run_multi_coin.py "$SYM" > "$LOG" 2>&1
  RC=$?
  echo "=== [$(date -Iseconds)] $SYM finished rc=$RC"
done

echo "=== [$(date -Iseconds)] All remaining symbols done"
