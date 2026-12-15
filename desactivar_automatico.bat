@echo off
chcp 65001 >nul
powershell -NoProfile -Command "Unregister-ScheduledTask -TaskName 'MercadoFC27_FutGG_8h' -Confirm:$false -ErrorAction SilentlyContinue; Write-Host 'Tarea automatica desactivada.' -ForegroundColor Yellow"
pause
