@echo off
chcp 65001 >nul
cd /d "%~dp0"
python capturar_futgg.py
if exist "%~dp0panel_futgg.html" start "" "%~dp0panel_futgg.html"
pause
