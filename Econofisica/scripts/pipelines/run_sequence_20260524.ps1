# Sequência ETH -> SOL -> BNB -> XRP -> ADA do zero (2026-05-24).
# Equivalente PowerShell do .sh — usado para lançamento via shell Windows.
$ErrorActionPreference = "Continue"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $repoRoot
New-Item -ItemType Directory -Force -Path "logs"    | Out-Null
New-Item -ItemType Directory -Force -Path "results" | Out-Null

$py = Join-Path $repoRoot ".venv\Scripts\python.exe"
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

Write-Output ("=== [{0}] Sequence ETH->ADA done" -f (Get-Date -Format "o"))
