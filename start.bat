@echo off
rem Start from source (run "pip install -r requirements.txt" first)
chcp 65001 >nul
cd /d "%~dp0"
python run.py %*
pause
