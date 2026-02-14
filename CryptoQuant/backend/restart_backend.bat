@echo off
echo ========================================
echo  LIMPANDO E REINICIANDO BACKEND
echo ========================================
echo.

echo [1/5] Matando todos os processos Python...
taskkill /F /IM python.exe 2>nul
if %errorlevel% == 0 (
    echo ✓ Processos Python finalizados
) else (
    echo ! Nenhum processo Python encontrado
)
echo.

echo [2/5] Aguardando 2 segundos...
timeout /t 2 /nobreak >nul
echo.

echo [3/5] Limpando cache Python...
for /d /r . %%d in (__pycache__) do @if exist "%%d" rd /s /q "%%d"
del /s /q *.pyc 2>nul
echo ✓ Cache limpo
echo.

echo [4/5] Verificando porta 8000...
netstat -ano | findstr :8000
if %errorlevel% == 0 (
    echo ! Porta 8000 ainda em uso (esperando TIME_WAIT acabar...)
    timeout /t 3 /nobreak >nul
) else (
    echo ✓ Porta 8000 livre
)
echo.

echo [5/5] Iniciando backend...
echo ========================================
echo  PROCURE PELOS EMOJIS: 🔥🔥🔥
echo  Se nao aparecer, algo esta errado!
echo ========================================
echo.

python -m uvicorn api.app:app --reload --port 8000
