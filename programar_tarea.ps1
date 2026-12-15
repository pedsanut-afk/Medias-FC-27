$ErrorActionPreference = "Stop"

$nombreTarea = "MercadoFC27_FutGG_8h"
$carpeta = Split-Path -Parent $MyInvocation.MyCommand.Path
$scriptPy = Join-Path $carpeta "capturar_futgg.py"

# Usar pythonw.exe para que no abra ventana negra en cada captura
$pythonCmd = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pythonCmd) {
    $pythonCmd = (Get-Command python.exe).Source
}

$accion = New-ScheduledTaskAction -Execute $pythonCmd -Argument "`"$scriptPy`"" -WorkingDirectory $carpeta

# 3 disparadores diarios exactos: 19:00, 03:00 y 11:00 (cada 8 horas empezando a las 19:00)
$t1 = New-ScheduledTaskTrigger -Daily -At "19:00"
$t2 = New-ScheduledTaskTrigger -Daily -At "03:00"
$t3 = New-ScheduledTaskTrigger -Daily -At "11:00"

$config = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 5)

Register-ScheduledTask `
    -TaskName $nombreTarea `
    -Action $accion `
    -Trigger @($t1, $t2, $t3) `
    -Settings $config `
    -Description "Registra automaticamente los precios de las medias (83-91) desde fut.gg cada 8 horas (19:00, 03:00 y 11:00)." `
    -Force | Out-Null

Write-Host ""
Write-Host "Tarea programada '$nombreTarea' creada correctamente." -ForegroundColor Green
Write-Host "Horario: todos los dias a las 19:00, 03:00 y 11:00 (cada 8 horas)."
Write-Host "Ejecutable: $pythonCmd"
Write-Host "Script: $scriptPy"
Write-Host ""
