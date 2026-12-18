@echo off
setlocal
title quant_core - GPU Discovery (RTX 3070 Ti + 12 Threads | $100 a $100k)
cd /d "%~dp0"
set "PYTHONPATH=%~dp0src"
set "PYTHONUNBUFFERED=1"

echo ================================================================================
echo   quant_core - Rodando Descoberta Massiva de Estrategias em GPU (1d + 4h)
echo   Indicadores: Keltner, VWAP, TWAP, Stop/Gain, Hurst, Tsallis, DFA, Kalman, VPIN
echo   Faixas de Capital: $100, $1.000, $10.000 e $100.000
echo ================================================================================
echo.

python -m quant_core.research.discovery_gpu --exchange binance --timeframes "1d,4h" --bootstrap 800

echo.
echo Concluido! Abra start_dashboard.bat para inspecionar os resultados no navegador.
pause
endlocal
