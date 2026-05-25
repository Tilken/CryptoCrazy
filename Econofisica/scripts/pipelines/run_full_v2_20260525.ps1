# v2 2026-05-25: clean-slate evolution pipeline
#   - TF=4h, DAYS=730, pop=40, gen=15
#   - Sequencia: BTC -> ETH -> SOL -> BNB -> XRP -> ADA
#   - validation_mode=random (CPCV-alt), folds=8, purge_days=3 (env)
#   - min_hold_hours=4 (paper + backtest)
#   - turnover_penalty alpha=0.002 target 360 trades/year
# ETA estimada: ~40h total (TF=4h reduz candles dramaticamente vs 1h)
$ErrorActionPreference = "Continue"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $repoRoot
New-Item -ItemType Directory -Force -Path "logs"    | Out-Null
New-Item -ItemType Directory -Force -Path "results" | Out-Null

$env:ECONO_TIMEFRAME = "4h"
$env:ECONO_EVOLUTION_DAYS = "730"
$env:ECONO_MIN_HOLD_HOURS = "4"
$env:ECONO_VALIDATION_MODE = "random"
$env:ECONO_VALIDATION_FOLDS = "8"
$env:ECONO_VALIDATION_PURGE_DAYS = "3"
$env:ECONO_PHYSICS_TIMEFRAME = "1h"  # v2 fix #2 2026-05-25: physics em 1h (4x menos bars pre-compute vs 15m)

$py = Join-Path $repoRoot ".venv\Scripts\python.exe"

$symbols = @("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT")
foreach ($sym in $symbols) {
    $ts  = Get-Date -Format "yyyyMMdd_HHmmss"
    $log = "logs\v2_multi_coin_${sym}_${ts}.log"
    Write-Output ("=== [{0}] v2 Starting {1} -> {2}" -f (Get-Date -Format "o"), $sym, $log)
    & $py -u "scripts\pipelines\run_multi_coin.py" $sym *>&1 | Out-File -Encoding utf8 $log
    $rc = $LASTEXITCODE
    Write-Output ("=== [{0}] v2 {1} finished rc={2}" -f (Get-Date -Format "o"), $sym, $rc)
    if ($rc -ne 0) {
        Write-Output ("=== {0} FAILED -- continuing with next symbol" -f $sym)
    }
}

Write-Output ("=== [{0}] v2 All done (BTC->ADA)" -f (Get-Date -Format "o"))
