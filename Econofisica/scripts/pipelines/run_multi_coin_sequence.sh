#!/usr/bin/env bash
# Sequential multi-coin evolution: ETH -> SOL -> BNB -> XRP -> ADA.
# Each symbol: evolution (pop=40, gen=15, 365d) + validation. Logs per-symbol.
set -u
cd "$(dirname "$0")/../.." || exit 1
mkdir -p logs results

PY=./.venv/Scripts/python.exe
SYMBOLS=(BTCUSDT ETHUSDT SOLUSDT BNBUSDT XRPUSDT ADAUSDT)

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

echo "=== [$(date -Iseconds)] All symbols done"
