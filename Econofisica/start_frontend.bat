@echo off
setlocal EnableDelayedExpansion
echo ============================================
echo  Econofisica Trading System - Frontend
echo ============================================

cd /d "%~dp0"
if not exist "frontend" (echo Pasta frontend nao encontrada. Execute este .bat na raiz do projeto. & pause & exit /b 1)
cd /d "%~dp0frontend"

REM Instala dependencias se necessario
if not exist "node_modules" (
    echo Instalando dependencias npm...
    call npm install --legacy-peer-deps
    if errorlevel 1 (echo Erro ao rodar npm install. & pause & exit /b 1)
)

where npm >nul 2>&1
if errorlevel 1 (echo npm nao encontrado. Instale Node.js e adicione ao PATH. & pause & exit /b 1)

echo.
echo Iniciando frontend (Vite) na porta 5173...
echo Acesse em: http://localhost:5173
echo.
echo Para fechar o servidor: Ctrl+C
echo.

call npm run dev

REM Se o servidor encerrar (erro ou Ctrl+C), mantem a janela aberta
pause
