@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Iniciando modo automatico cada 8 horas (19:00, 03:00 y 11:00)...
echo Deja esta ventana abierta o usa activar_automatico.bat para que corra en segundo plano.
echo.
python capturar_futgg.py --bucle
pause
