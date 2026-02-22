@echo off
title Econofisica: Microstructure Collector
echo [INFO] Iniciando Coletor de Dados de Microestrutura (L2/Flow)...
echo [INFO] Pressione CTRL+C para parar.
echo.

:: Ativa o ambiente virtual
call .venv\Scripts\activate

:: Inicia o script de coleta
python backend\core\data\collector.py

pause
