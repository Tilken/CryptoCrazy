@echo off
setlocal EnableDelayedExpansion
title Econofisica - Backend

REM Ao dar duplo clique: abre janela que permanece aberta (evita "if empty" que quebra no batch)
if not "%1"=="_run" (
    start "Econofisica - Backend" cmd /k "%~f0" _run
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

if not exist ".venv\Scripts\python.exe" (
    echo Criando ambiente virtual...
    where python >nul 2>&1 && python -m venv .venv || py -m venv .venv
    if not exist ".venv\Scripts\python.exe" (
        echo Erro: nao foi possivel criar .venv. Instale Python.
        goto :end
    )
    echo Ambiente virtual criado.
)

set "PYTHON_EXE=%CD%\.venv\Scripts\python.exe"
set "PYTHONPATH=%CD%"

echo Verificando dependencias...
"%PYTHON_EXE%" -m pip install -r "backend\requirements.txt" -q
if errorlevel 1 echo Aviso: falha ao instalar dependencias.

echo Verificando modulo backend...
"%PYTHON_EXE%" -c "import backend.api.app" 2>nul
if errorlevel 1 (
    echo Erro: modulo backend nao encontrado. PYTHONPATH=%PYTHONPATH%
    goto :end
)

echo.
echo Iniciando servidor na porta 8001...
echo Documentacao: http://localhost:8001/docs
echo Para parar: CTRL+C ou feche esta janela
echo ============================================

"%PYTHON_EXE%" -m uvicorn backend.api.app:app --host 0.0.0.0 --port 8001 --reload

:end
echo.
echo Pressione qualquer tecla para fechar...
pause >nul
