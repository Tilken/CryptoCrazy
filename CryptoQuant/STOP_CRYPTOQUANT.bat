@echo off
REM ============================================================================
REM CryptoQuant - Stop Script
REM Para todos os processos do Backend e Frontend
REM ============================================================================

echo.
echo ========================================
echo   CryptoQuant Trading System
echo   Stopping all processes...
echo ========================================
echo.

REM Para processos do Node.js (Frontend React)
echo [1/3] Parando Frontend (Node.js)...
taskkill /F /IM node.exe >nul 2>&1
if %errorlevel% equ 0 (
    echo [OK] Frontend parado
) else (
    echo [INFO] Frontend nao estava rodando
)

REM Para processos do Python (Backend FastAPI)
echo [2/3] Parando Backend (Python)...
taskkill /F /IM python.exe >nul 2>&1
if %errorlevel% equ 0 (
    echo [OK] Backend parado
) else (
    echo [INFO] Backend nao estava rodando
)

REM Para processos do Uvicorn (se estiver rodando separadamente)
echo [3/3] Verificando Uvicorn...
taskkill /F /IM uvicorn.exe >nul 2>&1

echo.
echo ========================================
echo   CRYPTOQUANT PARADO COM SUCESSO!
echo ========================================
echo.
echo Todos os processos foram encerrados.
echo.

pause
