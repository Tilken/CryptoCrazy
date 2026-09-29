@echo off
setlocal EnableDelayedExpansion
title Econofisica - Full Stack

REM Ao dar duplo clique: abre janela que permanece aberta
if not "%1"=="_run" (
    start "Econofisica - Full Stack" cmd /k "%~f0" _run %*
    exit /b 0
)

cd /d "%~dp0"
if not exist "backend\api\app.py" (
    echo Erro: execute este .bat na raiz do projeto Econofisica.
    goto :end
)

echo ============================================
echo  Econofisica Trading System - Full Stack
echo ============================================
echo Diretorio: %CD%
echo.

REM ── Backend (.venv + uvicorn) ──────────────────────────

if not exist ".venv\Scripts\python.exe" (
    echo Criando ambiente virtual...
    python -m venv .venv
    if not exist ".venv\Scripts\python.exe" (
        echo Erro: nao foi possivel criar .venv.
        goto :end
    )
)

set "PYTHON_EXE=%CD%\.venv\Scripts\python.exe"
set "PYTHONPATH=%CD%"

"%PYTHON_EXE%" -c "import fastapi" >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo Instalando dependencias do backend...
    "%PYTHON_EXE%" -m pip install -r "backend\requirements.txt"
    if %ERRORLEVEL% NEQ 0 (
        echo Erro: falha ao instalar dependencias do backend.
        goto :end
    )
)

echo [Backend] Iniciando na porta 8002...
start "Econofisica - Backend" cmd /c "cd /d "%CD%" && set PYTHONPATH=%CD% && "%PYTHON_EXE%" -m uvicorn backend.api.app:app --host 0.0.0.0 --port 8002"

REM ── Frontend (npm + vite) ──────────────────────────────

if not exist "frontend\node_modules" (
    echo Instalando dependencias do frontend...
    cd frontend
    call npm install
    cd ..
    if not exist "frontend\node_modules" (
        echo Erro: falha ao instalar dependencias do frontend.
        goto :end
    )
)

echo [Frontend] Iniciando na porta 5173...
start "Econofisica - Frontend" cmd /c "cd /d "%CD%\frontend" && npm run dev"

echo.
echo ============================================
echo  Tudo rodando!
echo.
echo  Backend:  http://localhost:8002
echo  API Docs: http://localhost:8002/docs
echo  Frontend: http://localhost:5173
echo.
echo  Para parar: feche as janelas do backend
echo  e frontend, ou CTRL+C em cada uma.
echo ============================================

:end
echo.
echo Pressione qualquer tecla para fechar este launcher...
pause >nul
