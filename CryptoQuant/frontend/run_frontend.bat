@echo off
REM ============================================================================
REM CryptoQuant Frontend - React Development Server
REM Porta 3000
REM ============================================================================

title CryptoQuant Frontend

echo.
echo ========================================
echo   CryptoQuant Frontend
echo   React Development Server
echo ========================================
echo.

REM Vai para diretorio do bat
cd /d "%~dp0"

echo Diretorio: %CD%
echo.
echo Iniciando servidor React...
echo (O navegador abrira automaticamente)
echo.
echo NAO FECHE ESTA JANELA!
echo.

REM Roda npm start (que ja instala dependencias se necessario)
npm start

REM Se chegou aqui, npm start terminou
echo.
echo.
echo ========================================
echo   Servidor encerrado
echo ========================================
echo.
pause
