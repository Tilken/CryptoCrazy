@echo off
REM Script para instalar todas as dependências do Quant Factory

echo ============================================================
echo QUANT FACTORY - Instalacao de Dependencias
echo ============================================================
echo.

REM Verifica se estamos no diretório correto
if not exist "requirements.txt" (
    echo [ERRO] Arquivo requirements.txt nao encontrado!
    echo Execute este script do diretorio CryptoQuant
    pause
    exit /b 1
)

echo [1/3] Instalando dependencias do requirements.txt...
echo.

REM Tenta primeiro com requirements.txt, se falhar usa versao limpa
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo [AVISO] Erro de encoding no requirements.txt, tentando versao limpa...
    if exist requirements_clean.txt (
        python -m pip install -r requirements_clean.txt
    ) else (
        echo Instalando dependencias manualmente...
        python -m pip install polars pyarrow numpy vectorbt numba deap nolds scipy scikit-learn pyportfolioopt pandas python-dateutil pytz streamlit plotly
    )
    if errorlevel 1 (
        echo [ERRO] Falha ao instalar dependencias
        pause
        exit /b 1
    )
)

echo.
echo [2/3] Instalando pacote CryptoQuant em modo desenvolvimento...
echo.
python -m pip install -e .
if errorlevel 1 (
    echo [ERRO] Falha ao instalar pacote CryptoQuant
    pause
    exit /b 1
)

echo.
echo [3/3] Verificando instalacao...
echo.
python -c "import CryptoQuant; print('[OK] CryptoQuant importado')" 2>nul
python -c "import polars; print('[OK] Polars importado')" 2>nul
python -c "import streamlit; print('[OK] Streamlit importado')" 2>nul
python -c "import plotly; print('[OK] Plotly importado')" 2>nul
python -c "import vectorbt; print('[OK] VectorBT importado')" 2>nul

echo.
echo ============================================================
echo [OK] INSTALACAO CONCLUIDA!
echo ============================================================
echo.
echo Agora voce pode executar:
echo   streamlit run app.py
echo.
echo Ou use o script:
echo   run_app.bat
echo.
pause
