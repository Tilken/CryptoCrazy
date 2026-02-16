@echo off
cd /d "%~dp0\api"
pip install -r ../requirements.txt
python app.py
pause
