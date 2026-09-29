# Meta-wrapper 2026-05-24:
#   Etapa 1: BTC re-validation (exercitar timeout SPP 7200s do commit 6c0b560).
#   Etapa 2: Sequência ETH -> SOL -> BNB -> XRP -> ADA (evolução + validação).
#
# ETA total estimado: 1-2h (BTC reval) + 5 * ~12h (sequência) = ~62h.
$ErrorActionPreference = "Continue"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $repoRoot
New-Item -ItemType Directory -Force -Path "logs"    | Out-Null
New-Item -ItemType Directory -Force -Path "results" | Out-Null

$py = Join-Path $repoRoot ".venv\Scripts\python.exe"

# ── Etapa 1: BTC re-validation ────────────────────────────────────────────────
$tsStart = Get-Date -Format "yyyyMMdd_HHmmss"
$btcLog  = "logs\btc_revalidation_${tsStart}.log"
Write-Output ("=== [{0}] BTC re-validation start -> {1}" -f (Get-Date -Format "o"), $btcLog)
& $py -u "scripts\pipelines\run_btc_revalidation.py" *>&1 | Out-File -Encoding utf8 $btcLog
$rcBtc = $LASTEXITCODE
Write-Output ("=== [{0}] BTC re-validation finished rc={1}" -f (Get-Date -Format "o"), $rcBtc)

# ── Etapa 2: Sequência ETH -> ADA ─────────────────────────────────────────────
$symbols = @("ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT")
foreach ($sym in $symbols) {
    $ts  = Get-Date -Format "yyyyMMdd_HHmmss"
    $log = "logs\multi_coin_${sym}_${ts}.log"
    Write-Output ("=== [{0}] Starting {1} -> {2}" -f (Get-Date -Format "o"), $sym, $log)
    & $py -u "scripts\pipelines\run_multi_coin.py" $sym *>&1 | Out-File -Encoding utf8 $log
    $rc = $LASTEXITCODE
    Write-Output ("=== [{0}] {1} finished rc={2}" -f (Get-Date -Format "o"), $sym, $rc)
    if ($rc -ne 0) {
        Write-Output ("=== {0} FAILED -- continuing with next symbol" -f $sym)
    }
}

Write-Output ("=== [{0}] All done (BTC reval + ETH->ADA sequence)" -f (Get-Date -Format "o"))
