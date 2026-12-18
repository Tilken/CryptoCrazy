@echo off
setlocal
title quant_core - Dashboard Quant Local (http://127.0.0.1:8050)
cd /d "%~dp0"
set "PYTHONPATH=%~dp0src"
set "PYTHONUNBUFFERED=1"

REM Encerra qualquer instancia antiga do servidor na porta 8050 para carregar sempre o codigo mais recente
for /f "tokens=5" %%p in ('netstat -aon ^| findstr ":8050 " ^| findstr "LISTENING"') do (
    echo Encerrando instancia anterior do servidor ^(PID %%p^)...
    taskkill /F /PID %%p >nul 2>&1
)

echo ========================================================================
echo   quant_core - Iniciando Dashboard Local + Motor de Pesquisa GPU
echo   URL: http://127.0.0.1:8050/dashboard_latest.html
echo ========================================================================
echo.

python -m quant_core.reporting.server --port 8050 --open

if errorlevel 1 (
    echo.
    echo [ERRO] Falha ao iniciar o servidor. Verifique se o Python esta no PATH.
    pause
)
endlocal
