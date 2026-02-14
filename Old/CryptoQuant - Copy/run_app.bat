@echo off
REM Quant Factory - Iniciar Aplicacao NiceGUI
REM
REM Este script inicia a aplicacao web NiceGUI
REM A aplicacao sera aberta automaticamente no navegador em http://localhost:8080

echo ============================================================
echo QUANT FACTORY - Iniciando Aplicacao
echo ============================================================
echo.

REM Verifica se Python esta instalado
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERRO] Python nao encontrado!
    echo Instale Python 3.10 ou 3.11 primeiro.
    pause
    exit /b 1
)

REM Verifica se o pacote esta instalado
python -c "import CryptoQuant" >nul 2>&1
if errorlevel 1 (
    echo [AVISO] Pacote CryptoQuant nao encontrado.
    echo Instalando em modo desenvolvimento...
    pip install -e .
    if errorlevel 1 (
        echo [ERRO] Falha ao instalar pacote!
        pause
        exit /b 1
    )
)

REM Verifica se NiceGUI esta instalado
python -c "import nicegui" >nul 2>&1
if errorlevel 1 (
    echo [AVISO] NiceGUI nao encontrado.
    echo Instalando NiceGUI...
    pip install nicegui
    if errorlevel 1 (
        echo [ERRO] Falha ao instalar NiceGUI!
        pause
        exit /b 1
    )
)

echo [OK] Iniciando aplicacao...
echo.
echo A aplicacao sera aberta em http://localhost:8080
echo Pressione Ctrl+C para parar o servidor
echo.

REM Executa a aplicacao
python app.py

pause
