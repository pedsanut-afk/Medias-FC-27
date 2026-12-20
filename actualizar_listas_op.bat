@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Actualizando las 6 listas de 95 cartas desde FUTBIN (precios reales + popularidad)...
echo.
python generar_listas_op.py
echo.
echo Listo. En ~45 segundos veras los precios actualizados en tu web online.
pause
