@echo off
setlocal
title quant_core - Paper Trading Diario Deterministico (Approved Carry PM)
cd /d "%~dp0"
set "PYTHONPATH=%~dp0src"
set "PYTHONUNBUFFERED=1"

echo ========================================================================
echo   quant_core - Sync Incremental (7d) + Step Deterministico de Paper Trading
echo   Estrategia: funding_carry_pm_basket_1d_6y (APROVADA 9/9 + Holdout +6.52 SR)
echo ========================================================================
echo.

python -m quant_core.data.cli sync --exchanges binance --timeframes 1d --days 7 --include-spot --include-funding
python -m quant_core.execution.cli paper-step --run-name live_paper_carry_pm --capital 10000

echo.
pause
endlocal
