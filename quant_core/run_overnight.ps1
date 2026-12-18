# One-click overnight research runner for quant_core (Windows PowerShell 5.1)
param(
    [int]$Days = 1095,
    [int]$Workers = 6,
    [int]$Bootstrap = 500,
    [switch]$SkipSync
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$env:PYTHONPATH = Join-Path $PSScriptRoot "src"
New-Item -ItemType Directory -Force -Path (Join-Path $PSScriptRoot "data\reports") | Out-Null
$logFile = Join-Path $PSScriptRoot ("data\reports\overnight_console_" + (Get-Date -Format "yyyyMMdd_HHmmss") + ".log")

Write-Host "Logging overnight run to: $logFile"

if (-not $SkipSync) {
    Write-Host "[1/3] Syncing Binance (1h,4h,1d perp+spot+funding)..."
    python -m quant_core.data.cli sync --timeframes "1h,4h,1d" --exchanges "binance" --days $Days --include-spot --include-funding 2>&1 | Tee-Object -FilePath $logFile -Append

    Write-Host "[2/3] Syncing Bybit (4h,1d perp+funding+OI) for reconciliation & OI..."
    python -m quant_core.data.cli sync --timeframes "4h,1d" --exchanges "bybit" --days $Days --include-funding --include-oi 2>&1 | Tee-Object -FilePath $logFile -Append

    Write-Host "[2b/3] Cross-validating Binance vs Bybit..."
    python -m quant_core.data.cli reconcile --timeframe "4h" --funding 2>&1 | Tee-Object -FilePath $logFile -Append
}

Write-Host "[3/3] Starting Anti-Overfitting Research & Portfolio Discovery (RESEARCH ONLY — Holdout LOCKED)..."
python -m quant_core.research.overnight --timeframes "1h,4h,1d" --exchange binance --workers $Workers --bootstrap $Bootstrap 2>&1 | Tee-Object -FilePath $logFile -Append
