@echo off
echo ========================================
echo   UNISWAPX FILLER - Inicializacao
echo ========================================
echo.

echo [1/4] Verificando Node.js...
node --version >nul 2>&1
if errorlevel 1 (
    echo ERRO: Node.js nao encontrado!
    echo Por favor, instale Node.js de https://nodejs.org/
    pause
    exit /b 1
)
echo OK - Node.js instalado
echo.

echo [2/4] Verificando dependencias...
if not exist "node_modules" (
    echo Instalando dependencias pela primeira vez...
    call npm install
    if errorlevel 1 (
        echo ERRO: Falha ao instalar dependencias
        pause
        exit /b 1
    )
) else (
    echo OK - Dependencias ja instaladas
)
echo.

echo [3/4] Verificando arquivo .env...
if not exist ".env" (
    echo AVISO: Arquivo .env nao encontrado
    echo Criando .env de exemplo...
    (
        echo # MODO SIMULACAO - Deixe PRIVATE_KEY vazio
        echo # PRIVATE_KEY=
        echo.
        echo # RPC URL - pode usar publico
        echo ETH_RPC_URL=https://eth.llamarpc.com
        echo.
        echo # Chain ID ^(1 = Mainnet^)
        echo CHAIN_ID=1
    ) > .env
    echo OK - Arquivo .env criado
) else (
    echo OK - Arquivo .env encontrado
)
echo.

echo [4/4] Iniciando UniswapX Filler...
echo.
echo ========================================
echo   MODO SIMULACAO ATIVO
echo   (Nenhum trade real sera executado)
echo ========================================
echo.
echo Pressione Ctrl+C para parar
echo.

call npm run dev

pause
