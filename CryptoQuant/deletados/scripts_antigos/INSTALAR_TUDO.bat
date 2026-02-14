@echo off
REM Script COMPLETO para instalar tudo e executar o app
REM Execute este script se for a primeira vez

echo ============================================================
echo QUANT FACTORY - Instalacao Completa
echo ============================================================
echo.

REM Verifica se estamos no diretório correto
if not exist "requirements.txt" (
    echo [ERRO] Arquivo requirements.txt nao encontrado!
    echo Execute este script do diretorio CryptoQuant
    pause
    exit /b 1
)

echo [PASSO 1/3] Instalando todas as dependencias...
echo.

REM Tenta primeiro com requirements.txt, se falhar usa versao limpa
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo [AVISO] Erro ao ler requirements.txt, tentando versao limpa...
    if exist requirements_clean.txt (
        python -m pip install -r requirements_clean.txt
    ) else (
        echo [ERRO] Falha ao instalar dependencias
        echo Tentando instalacao manual...
        python -m pip install polars pyarrow numpy vectorbt numba deap nolds scipy scikit-learn pyportfolioopt pandas python-dateutil pytz streamlit plotly
    )
    if errorlevel 1 (
        echo [ERRO] Falha ao instalar dependencias
        pause
        exit /b 1
    )
)

echo.
echo [PASSO 2/3] Instalando pacote CryptoQuant...
echo.
python -m pip install -e .
if errorlevel 1 (
    echo [ERRO] Falha ao instalar pacote
    pause
    exit /b 1
)

echo.
echo [PASSO 3/3] Verificando instalacao...
echo.
python -c "import CryptoQuant; print('[OK] CryptoQuant')" 2>nul || echo [ERRO] CryptoQuant
python -c "import polars; print('[OK] Polars')" 2>nul || echo [ERRO] Polars
python -c "import vectorbt; print('[OK] VectorBT')" 2>nul || echo [ERRO] VectorBT
python -c "import streamlit; print('[OK] Streamlit')" 2>nul || echo [ERRO] Streamlit
python -c "import plotly; print('[OK] Plotly')" 2>nul || echo [ERRO] Plotly

echo.
echo ============================================================
echo [OK] INSTALACAO CONCLUIDA!
echo ============================================================
echo.
echo Agora execute:
echo   run_app.bat
echo.
echo Ou diretamente:
echo   streamlit run app.py
echo.
pause
