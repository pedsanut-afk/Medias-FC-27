$ErrorActionPreference = "Stop"

$nombreTarea = "MercadoFC27_FutGG_8h"
$carpeta = Split-Path -Parent $MyInvocation.MyCommand.Path
$scriptPy = Join-Path $carpeta "capturar_futgg.py"

# Usar pythonw.exe para que no abra ventana negra en cada captura
$pythonCmd = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pythonCmd) {
    $pythonCmd = (Get-Command python.exe).Source
}

# --si-toca evita duplicados al reiniciar el PC si la franja actual ya se capturo
$accion = New-ScheduledTaskAction -Execute $pythonCmd -Argument "`"$scriptPy`" --si-toca" -WorkingDirectory $carpeta

# 3 disparadores diarios (19:00, 03:00 y 11:00) + al iniciar sesion (con 45s de margen para el Wi-Fi)
$t1 = New-ScheduledTaskTrigger -Daily -At "19:00"
$t2 = New-ScheduledTaskTrigger -Daily -At "03:00"
$t3 = New-ScheduledTaskTrigger -Daily -At "11:00"
$t4 = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$t4.Delay = "PT45S"

$config = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 5)

Register-ScheduledTask `
    -TaskName $nombreTarea `
    -Action $accion `
    -Trigger @($t1, $t2, $t3, $t4) `
    -Settings $config `
    -Description "Registra automaticamente los precios de FUTBIN cada 8 horas (19:00, 03:00 y 11:00) y al encender el PC si falto alguna franja." `
    -Force | Out-Null

Write-Host ""
Write-Host "Tarea programada '$nombreTarea' actualizada correctamente." -ForegroundColor Green
Write-Host "Disparadores: 19:00, 03:00, 11:00 + al iniciar sesion (si falto la franja anterior)."
Write-Host "Ejecutable: $pythonCmd"
Write-Host "Script: $scriptPy"
Write-Host ""
