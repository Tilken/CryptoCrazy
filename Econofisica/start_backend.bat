@echo off
setlocal EnableDelayedExpansion
title Econofisica - Backend

REM Ao dar duplo clique: abre janela que permanece aberta
if not "%1"=="_run" (
    start "Econofisica - Backend" cmd /k "%~f0" _run %*
    exit /b 0
)

REM Garantir que estamos na pasta do .bat
cd /d "%~dp0"
if not exist "backend\api\app.py" (
    echo Erro: execute este .bat na raiz do projeto.
    echo Diretorio: %CD%
    goto :end
)

echo ============================================
echo  Econofisica Trading System - Backend
echo ============================================
echo Diretorio: %CD%
echo.

REM Verifica se o ambiente virtual existe
if exist ".venv\Scripts\python.exe" goto :env_ok

echo Criando ambiente virtual...
where python >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo Erro: Python nao encontrado no PATH. Instale o Python.
    goto :end
)

python -m venv .venv
if not exist ".venv\Scripts\python.exe" (
    echo Erro: nao foi possivel criar .venv.
    goto :end
)
echo Ambiente virtual criado.

:env_ok
set "PYTHON_EXE=%CD%\.venv\Scripts\python.exe"
set "PYTHONPATH=%CD%"

echo Verificando ambiente...
"%PYTHON_EXE%" -c "import fastapi" >nul 2>&1
if %ERRORLEVEL% EQU 0 goto :backend_check

echo Instalando dependencias (isso pode demorar na primeira vez)...
"%PYTHON_EXE%" -m pip install -r "backend\requirements.txt"
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Erro: Falha ao instalar dependencias.
    goto :end
)

:backend_check
echo Verificando modulo backend...
"%PYTHON_EXE%" -c "import backend.api.app"
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Erro: modulo backend nao pode ser importado.
    goto :end
)

echo.
echo Iniciando servidor na porta 8002...
echo Documentacao: http://localhost:8002/docs
echo Para parar: CTRL+C ou feche esta janela
echo ============================================

REM Sem --reload: evolucoes longas nao sao interrompidas.
REM O --reload monitorava .db, .log e OneDrive sync, causando restart.
REM Para dev com auto-reload, use: start_backend.bat _run dev
if "%2"=="dev" (
    echo [MODO DEV] Auto-reload ativo (apenas backend/)
    "%PYTHON_EXE%" -m uvicorn backend.api.app:app --host 0.0.0.0 --port 8002 --reload --reload-dir backend
) else (
    echo [MODO PRODUCAO] Sem auto-reload (estavel para evolucoes)
    "%PYTHON_EXE%" -m uvicorn backend.api.app:app --host 0.0.0.0 --port 8002
)

:end
echo.
echo Pressione qualquer tecla para fechar...
pause >nul
