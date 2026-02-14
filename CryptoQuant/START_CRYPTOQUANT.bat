@echo off
REM ============================================================================
REM CryptoQuant - Startup Script
REM Inicia Backend (FastAPI) e Frontend (React) automaticamente
REM ============================================================================

REM Get current directory first
set "PROJECT_DIR=%~dp0"

REM Create log file
set "LOG_FILE=%PROJECT_DIR%startup_log.txt"
echo CryptoQuant Startup Log > "%LOG_FILE%"
echo Data: %date% %time% >> "%LOG_FILE%"
echo. >> "%LOG_FILE%"

echo.
echo ========================================
echo   CryptoQuant Trading System
echo   Starting Backend and Frontend...
echo ========================================
echo.
echo [INFO] Log salvo em: startup_log.txt
echo.
echo Pressione qualquer tecla para continuar...
pause >nul
echo.

echo [INFO] Diretorio do projeto: %PROJECT_DIR%
echo [INFO] Diretorio do projeto: %PROJECT_DIR% >> "%LOG_FILE%"
echo.

REM Verifica se Python está instalado
echo ========================================
echo [1/4] Verificando Python...
echo ========================================
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Python nao encontrado! Instale Python 3.10 ou 3.11
    echo Download: https://www.python.org/downloads/
    echo.
    echo Pressione qualquer tecla para sair...
    pause >nul
    exit /b 1
)
echo.
python --version
echo [OK] Python encontrado!
echo.
timeout /t 2 /nobreak >nul

REM Verifica se Node.js está instalado
echo ========================================
echo [2/4] Verificando Node.js...
echo ========================================
node --version >nul 2>&1
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Node.js nao encontrado! Instale Node.js 18+
    echo Download: https://nodejs.org/
    echo.
    echo Pressione qualquer tecla para sair...
    pause >nul
    exit /b 1
)
echo.
node --version
echo [OK] Node.js encontrado!
echo.
timeout /t 2 /nobreak >nul

REM Verifica se npm está instalado
echo ========================================
echo [3/4] Verificando npm...
echo ========================================
echo [3/4] Verificando npm... >> "%LOG_FILE%"

REM Tenta executar npm diretamente (mais confiavel)
npm --version >nul 2>&1
if %errorlevel% neq 0 (
    echo.
    echo [AVISO] npm pode nao estar acessivel neste processo
    echo [AVISO] Mas isso nao impede o sistema de rodar!
    echo.
    echo O frontend sera iniciado em nova janela que tera acesso ao npm.
    echo.
    echo [AVISO] npm check failed no processo atual >> "%LOG_FILE%"
    echo.
    timeout /t 3 /nobreak
) else (
    echo.
    npm --version
    npm --version >> "%LOG_FILE%" 2>&1
    echo [OK] npm encontrado!
    echo [OK] npm encontrado! >> "%LOG_FILE%"
    echo.
    timeout /t 2 /nobreak >nul
)

REM Verifica se os diretórios existem
echo ========================================
echo [4/4] Verificando estrutura do projeto...
echo ========================================
echo.

if not exist "%PROJECT_DIR%backend\api" (
    echo [ERROR] Pasta backend\api nao encontrada!
    echo Caminho esperado: %PROJECT_DIR%backend\api
    echo Caminho atual: %PROJECT_DIR%
    echo.
    echo Pressione qualquer tecla para sair...
    pause >nul
    exit /b 1
)
echo [OK] Backend encontrado: backend\api\

if not exist "%PROJECT_DIR%frontend" (
    echo [ERROR] Pasta frontend nao encontrada!
    echo Caminho esperado: %PROJECT_DIR%frontend
    echo Caminho atual: %PROJECT_DIR%
    echo.
    echo Pressione qualquer tecla para sair...
    pause >nul
    exit /b 1
)
echo [OK] Frontend encontrado: frontend\

if not exist "%PROJECT_DIR%backend\api\app.py" (
    echo [ERROR] Arquivo app.py nao encontrado em backend\api!
    echo Caminho esperado: %PROJECT_DIR%backend\api\app.py
    echo.
    echo Pressione qualquer tecla para sair...
    pause >nul
    exit /b 1
)
echo [OK] app.py encontrado: backend\api\app.py
echo.
timeout /t 2 /nobreak >nul

echo ========================================
echo   Tudo OK! Iniciando sistema...
echo ========================================
echo.
timeout /t 2 /nobreak >nul

echo ========================================
echo   1. Starting Backend (FastAPI)
echo   URL: http://localhost:8000
echo ========================================
echo.

REM Inicia Backend em nova janela
start "CryptoQuant Backend - NAO FECHE ESTA JANELA" cmd /k "cd /d "%PROJECT_DIR%backend\api" && echo Backend iniciando... && python app.py"

echo [OK] Backend iniciado em nova janela
echo.

REM Aguarda 5 segundos para o backend iniciar
echo Aguardando backend iniciar...
timeout /t 5 /nobreak

echo.
echo ========================================
echo   2. Starting Frontend (React)
echo   URL: http://localhost:3000
echo ========================================
echo.

REM Verifica se package.json existe
if not exist "%PROJECT_DIR%frontend\package.json" (
    echo [ERROR] package.json nao encontrado!
    echo.
    pause
    exit /b 1
)

REM Verifica se node_modules existe, se não, pergunta se deve instalar
if not exist "%PROJECT_DIR%frontend\node_modules\" (
    echo [AVISO] Dependencias do frontend nao instaladas!
    echo.
    echo Deseja instalar agora? (Pode demorar alguns minutos)
    echo.
    choice /C SN /M "Instalar dependencias (S/N)"
    if errorlevel 2 (
        echo [INFO] Pulando instalacao. Frontend pode nao funcionar!
        echo.
    ) else (
        echo.
        echo Instalando dependencias do frontend...
        cd /d "%PROJECT_DIR%frontend"
        call npm install
        if %errorlevel% neq 0 (
            echo.
            echo [ERROR] Falha ao instalar dependencias!
            echo.
            pause
            exit /b 1
        )
        echo [OK] Dependencias instaladas!
        echo.
    )
)

REM Inicia Frontend em nova janela
start "CryptoQuant Frontend - NAO FECHE ESTA JANELA" cmd /k "cd /d "%PROJECT_DIR%frontend" && echo Frontend iniciando... && npm start"

echo [OK] Frontend iniciado em nova janela
echo.

echo ========================================
echo   CRYPTOQUANT INICIADO COM SUCESSO!
echo ========================================
echo.
echo   Backend:  http://localhost:8000
echo   Frontend: http://localhost:3000
echo   API Docs: http://localhost:8000/docs
echo.
echo   Duas janelas foram abertas:
echo   1. CryptoQuant Backend (Python)
echo   2. CryptoQuant Frontend (React)
echo.
echo   NAO FECHE ESSAS JANELAS!
echo.
echo   O navegador abrira automaticamente em 10 segundos...
echo.
echo ========================================

REM Aguarda 10 segundos e abre o navegador
echo Aguardando frontend compilar...
timeout /t 10 /nobreak
start http://localhost:3000

echo.
echo ========================================
echo Sistema rodando!
echo.
echo Para parar o sistema:
echo 1. Execute STOP_CRYPTOQUANT.bat
echo 2. Ou feche as janelas do Backend e Frontend
echo.
echo ========================================
echo.
echo Pressione qualquer tecla para fechar esta janela...
echo (Backend e Frontend continuarao rodando nas outras janelas)
echo.
pause
