@echo off
title Econofisica: Data Collector
echo ============================================
echo  Econofisica - Data Collector (5m base)
echo ============================================
echo.
echo  Baixa dados historicos 5m de todos os
echo  simbolos pinados (ou default BTC/ETH/SOL).
echo.
echo  Opcoes:
echo    --days N          Dias de historico (default: 730)
echo    --symbols X Y Z   Simbolos especificos
echo    --skip-existing   Pular simbolos que ja tem dados
echo.

cd /d "%~dp0"
python collect_data.py %*
pause
