param([switch]$NoBrowser)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$backendPath = Join-Path $projectRoot "backend"
$frontendPath = Join-Path $projectRoot "frontend"
$pythonPath = Join-Path $backendPath ".venv\Scripts\python.exe"
$envFile = Join-Path $projectRoot ".env"

if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw "Backend environment is missing. Run scripts/setup.ps1 first."
}

if (-not (Test-Path -LiteralPath (Join-Path $frontendPath "node_modules"))) {
    throw "Frontend dependencies are missing. Run scripts/setup.ps1 first."
}

if (Test-Path -LiteralPath $envFile) {
    foreach ($line in Get-Content -LiteralPath $envFile) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith("#") -or -not $trimmed.Contains("=")) {
            continue
        }

        $parts = $trimmed.Split("=", 2)
        [Environment]::SetEnvironmentVariable($parts[0].Trim(), $parts[1].Trim(), "Process")
    }
}

$nodePath = (Get-Command node.exe -ErrorAction Stop).Source
$managePath = Join-Path $backendPath "manage.py"
$vitePath = Join-Path $frontendPath "node_modules\vite\bin\vite.js"
if (-not (Test-Path -LiteralPath $vitePath)) {
    throw "Vite is missing. Run scripts/setup.ps1 first."
}

$activePorts = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
foreach ($listener in $activePorts) {
    if ($listener.Port -in 5173, 8000) {
        throw "Port $($listener.Port) is in use. Close its owner before starting the project."
    }
}

# Absolute entry points let stop.ps1 distinguish different checkouts.
try {
    $backend = Start-Process -FilePath $pythonPath -ArgumentList (
        '"{0}" runserver 127.0.0.1:8000' -f $managePath
    ) -WorkingDirectory $backendPath -WindowStyle Hidden -PassThru
    $frontend = Start-Process -FilePath $nodePath -ArgumentList (
        '"{0}" --host 127.0.0.1 --port 5173 --strictPort' -f $vitePath
    ) -WorkingDirectory $frontendPath -WindowStyle Hidden -PassThru

    # Vite can rewrite the command line shown by Windows. Keep its process
    # identity in the local dependency directory, including the creation time.
    $identity = "{0}:{1}" -f $frontend.Id, $frontend.StartTime.ToUniversalTime().Ticks
    Set-Content -LiteralPath (Join-Path $frontendPath "node_modules\.insight-vite") -Value $identity -Encoding Ascii

    $deadline = [DateTime]::UtcNow.AddSeconds(45)
    do {
        if ($backend.HasExited -or $frontend.HasExited) {
            throw "A project service exited during startup. Check the environment and ports."
        }
        try {
            $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/health/" -TimeoutSec 2
            $page = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:5173/" -TimeoutSec 2
            if ($health.status -eq "ok" -and $page.Content -match "Bili Danmaku Insight") {
                break
            }
        }
        catch {
            # Django may still be importing the application.
        }
        if ([DateTime]::UtcNow -ge $deadline) {
            throw "Services did not become ready within 45 seconds."
        }
        Start-Sleep -Milliseconds 400
    } while ($true)
}
catch {
    & (Join-Path $PSScriptRoot "stop.ps1")
    throw
}

if (-not $NoBrowser) {
    Start-Process "http://127.0.0.1:5173"
}
Write-Host "Backend and frontend are ready on ports 8000 and 5173."
