@echo off
REM ============================================================================
REM CryptoQuant Backend - FastAPI Server
REM Porta 8000
REM ============================================================================
echo.
echo ========================================
echo   CryptoQuant Backend
echo   Starting API on port 8000...
echo ========================================
echo.

cd /d "%~dp0api"
if not exist "app.py" (
    echo [ERROR] app.py nao encontrado!
    echo Certifique-se que esta rodando de backend\run_api.bat
    pause
    exit /b 1
)

echo [OK] Iniciando servidor...
echo.
python app.py

echo.
echo Backend encerrado.
pause
