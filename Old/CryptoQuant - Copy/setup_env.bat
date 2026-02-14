@echo off
REM Script de setup automatizado para Windows (Conda)
REM Cria ambiente Python 3.11 e instala todas as dependências

echo ============================================================
echo QUANT FACTORY - Setup Automatizado
echo ============================================================
echo.

REM Verifica se conda está disponível
where conda >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo ERRO: Conda nao encontrado. Instale Anaconda ou Miniconda primeiro.
    pause
    exit /b 1
)

echo [1/5] Criando ambiente conda com Python 3.11...
conda create -n quant_factory python=3.11 -y
if %ERRORLEVEL% NEQ 0 (
    echo ERRO: Falha ao criar ambiente conda
    pause
    exit /b 1
)

echo.
echo [2/5] Ativando ambiente...
call conda activate quant_factory
if %ERRORLEVEL% NEQ 0 (
    echo ERRO: Falha ao ativar ambiente
    pause
    exit /b 1
)

echo.
echo [3/5] Navegando para diretorio do projeto...
cd /d "%~dp0"

echo.
echo [4/5] Instalando dependencias...
pip install -r requirements.txt
if %ERRORLEVEL% NEQ 0 (
    echo ERRO: Falha ao instalar dependencias
    pause
    exit /b 1
)

echo.
echo [5/5] Instalando pacote em modo desenvolvimento...
pip install -e .
if %ERRORLEVEL% NEQ 0 (
    echo ERRO: Falha ao instalar pacote
    pause
    exit /b 1
)

echo.
echo ============================================================
echo SETUP CONCLUIDO COM SUCESSO!
echo ============================================================
echo.
echo Para usar o ambiente:
echo   conda activate quant_factory
echo   cd CryptoQuant
echo   python example_usage.py
echo.
pause
