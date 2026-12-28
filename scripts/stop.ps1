$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$managePath = [regex]::Escape((Join-Path $projectRoot "backend\manage.py"))
$vitePath = [regex]::Escape((Join-Path $projectRoot "frontend\node_modules\vite\bin\vite.js"))

# Vite can change its process title after startup. Also verify the exact
# node process returned by Start-Process, guarding against reused PIDs.
$record = Join-Path $projectRoot "frontend\node_modules\.insight-vite"
if (Test-Path -LiteralPath $record) {
    $identity = Get-Content -LiteralPath $record -TotalCount 1
    if ($identity -match '^([0-9]{1,10}):([0-9]{18})$') {
        $ticks = $Matches[2]
        $node = Get-Process -Id ([int]$Matches[1]) -ErrorAction SilentlyContinue
        if ($node -and $node.ProcessName -eq "node" -and
            $node.StartTime.ToUniversalTime().Ticks.ToString() -eq $ticks) {
            Stop-Process -InputObject $node -Force
            $node.WaitForExit(5000) | Out-Null
            Write-Host "Stopped Vite process $($node.Id)."
        }
    }
    Remove-Item -LiteralPath $record
}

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
