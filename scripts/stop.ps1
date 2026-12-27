$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$managePath = [regex]::Escape((Join-Path $projectRoot "backend\manage.py"))
$vitePath = [regex]::Escape((Join-Path $projectRoot "frontend\node_modules\vite\bin\vite.js"))

# Match the entry point and arguments supplied by start.ps1, including
# Django's auto-reload child. A listening port alone never proves ownership.
$services = Get-CimInstance -ClassName Win32_Process -Filter "Name='python.exe' OR Name='node.exe'" |
    Where-Object {
        ($_.Name -eq "python.exe" -and
            $_.CommandLine -match ('\s"?' + $managePath + '"?\s+runserver 127\.0\.0\.1:8000$')) -or
        ($_.Name -eq "node.exe" -and
            $_.CommandLine -match ('\s"?' + $vitePath + '"?\s+--host 127\.0\.0\.1 --port 5173 --strictPort$'))
    }

if (-not $services) {
    Write-Host "No development services found for this checkout."
    return
}

foreach ($service in ($services | Sort-Object CreationDate)) {
    $process = Get-Process -Id $service.ProcessId -ErrorAction SilentlyContinue
    if (-not $process) {
        continue
    }
    if ([Math]::Abs(($process.StartTime - $service.CreationDate).TotalMilliseconds) -gt 1) {
        continue
    }
    Stop-Process -InputObject $process -Force
    Write-Host "Stopped project process $($service.ProcessId)."
}
