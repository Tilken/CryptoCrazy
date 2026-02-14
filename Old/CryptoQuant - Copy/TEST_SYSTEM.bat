@echo off
REM ============================================================================
REM CryptoQuant - Test System
REM Testa todos os requisitos e mostra resultados
REM Este arquivo NAO FECHA automaticamente
REM ============================================================================

color 0A
echo.
echo ============================================================
echo   CryptoQuant - TESTE DE SISTEMA
echo ============================================================
echo.
echo Este arquivo vai testar todos os requisitos
echo e ficara ABERTO para voce ver os resultados.
echo.
echo ============================================================
echo.
pause

REM Teste 1: Python
echo.
echo ============================================================
echo TESTE 1: PYTHON
echo ============================================================
echo.
echo Testando comando: python --version
echo.
python --version
if %errorlevel% neq 0 (
    echo.
    echo [X] FALHOU - Python nao encontrado!
    echo.
) else (
    echo.
    echo [OK] Python encontrado!
    echo.
)
echo ============================================================
pause

REM Teste 2: Node.js
echo.
echo ============================================================
echo TESTE 2: NODE.JS
echo ============================================================
echo.
echo Testando comando: node --version
echo.
node --version
if %errorlevel% neq 0 (
    echo.
    echo [X] FALHOU - Node.js nao encontrado!
    echo.
) else (
    echo.
    echo [OK] Node.js encontrado!
    echo.
)
echo ============================================================
pause

REM Teste 3: npm
echo.
echo ============================================================
echo TESTE 3: NPM
echo ============================================================
echo.
echo Testando comando: where npm
echo.
where npm
if %errorlevel% neq 0 (
    echo.
    echo [X] FALHOU - npm nao encontrado no PATH!
    echo.
    echo Tentando: npm --version
    echo.
    npm --version
    if %errorlevel% neq 0 (
        echo.
        echo [X] FALHOU - npm nao funciona!
        echo.
    ) else (
        echo.
        echo [OK] npm funciona mas nao esta no PATH corretamente
        echo.
    )
) else (
    echo.
    echo [OK] npm encontrado no PATH!
    echo.
    echo Versao:
    npm --version
    echo.
)
echo ============================================================
pause

REM Teste 4: Estrutura de pastas
echo.
echo ============================================================
echo TESTE 4: ESTRUTURA DO PROJETO
echo ============================================================
echo.
set "PROJECT_DIR=%~dp0"
echo Diretorio base: %PROJECT_DIR%
echo.

echo Testando: backend\api
if exist "%PROJECT_DIR%backend\api" (
    echo [OK] backend\api existe
) else (
    echo [X] backend\api NAO EXISTE
)
echo.

echo Testando: frontend
if exist "%PROJECT_DIR%frontend" (
    echo [OK] frontend existe
) else (
    echo [X] frontend NAO EXISTE
)
echo.

echo Testando: backend\api\app.py
if exist "%PROJECT_DIR%backend\api\app.py" (
    echo [OK] app.py existe
) else (
    echo [X] app.py NAO EXISTE
)
echo.

echo Testando: frontend\package.json
if exist "%PROJECT_DIR%frontend\package.json" (
    echo [OK] package.json existe
) else (
    echo [X] package.json NAO EXISTE
)
echo.

echo Testando: frontend\node_modules
if exist "%PROJECT_DIR%frontend\node_modules\" (
    echo [OK] node_modules existe (dependencias instaladas)
) else (
    echo [!] node_modules NAO EXISTE (precisa rodar npm install)
)
echo.
echo ============================================================

REM Resultado final
echo.
echo ============================================================
echo   TESTE COMPLETO
echo ============================================================
echo.
echo Verifique os resultados acima.
echo.
echo Se algum teste falhou [X], corrija antes de iniciar o sistema.
echo.
echo Tecle qualquer coisa para FECHAR esta janela
echo ============================================================
pause >nul
