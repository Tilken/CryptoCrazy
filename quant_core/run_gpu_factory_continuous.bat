@echo off
setlocal
title quant_core - Fabrica Composicional Continua em GPU (35 Moedas | 10.000+ Estrategias)
cd /d "%~dp0"
set "PYTHONPATH=%~dp0src"
set "PYTHONUNBUFFERED=1"

echo ================================================================================
echo   quant_core - Fabrica Composicional Continua em GPU (RTX 3070 Ti + 12 Threads)
echo   Universo: 35 Moedas Liquidas Binance (1d 6.5 anos + 4h 3 anos)
echo   Modo: CONTINUO (salva checkpoints em dashboard_latest.html a cada ~15s)
echo   Pressione Ctrl+C a qualquer momento para parar mantendo todos os resultados!
echo ================================================================================
echo.

python -m quant_core.research.gpu_factory --exchange binance --timeframes "1d,4h" --continuous --bootstrap 500

echo.
pause
endlocal
