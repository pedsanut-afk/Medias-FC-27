@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo   ACTUALIZADOR DE LISTAS VENTAS INFLADAS (FUTBIN -> WEB)
echo ============================================================
echo Actualizara las 6 listas (100K, 250K, 500K, 1M, 2M y 5M)
echo con 20 minutos de pausa entre cada lista para evitar bloqueos.
echo Cada lista se sube sola a tu web nada mas terminar.
echo (0 tokens de IA: es Python local puro)
echo.
python generar_listas_op.py --espera-min 20
pause
