@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo   ACTUALIZAR SOLO PRECIOS DE TUS LISTAS (FUTBIN -> WEB)
echo ============================================================
echo Mantiene EXACTAMENTE tus 95 cartas de cada lista y solo
echo actualiza sus precios (1 lista cada 20 min, 0 tokens de IA).
echo.
python generar_listas_op.py --espera-min 20
pause
