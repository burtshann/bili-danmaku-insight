$ErrorActionPreference = "Stop"

function Assert-SetupExit {
    param([string]$Step)
    if ($LASTEXITCODE -ne 0) {
        throw "$Step failed with exit code $LASTEXITCODE."
    }
}

$projectRoot = Split-Path -Parent $PSScriptRoot
$backendPath = Join-Path $projectRoot "backend"
$frontendPath = Join-Path $projectRoot "frontend"
$virtualEnvironment = Join-Path $backendPath ".venv"
$pythonPath = Join-Path $virtualEnvironment "Scripts\python.exe"
$envExample = Join-Path $projectRoot ".env.example"
$envFile = Join-Path $projectRoot ".env"

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python was not found in PATH. Install Python 3.11 or later first."
}

if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
    throw "npm was not found in PATH. Install Node.js 20.17 or later first."
}

if (-not (Test-Path -LiteralPath $pythonPath)) {
    python -m venv $virtualEnvironment
    Assert-SetupExit "Virtual environment creation"
}

& $pythonPath -m pip install --upgrade pip
Assert-SetupExit "pip upgrade"
& $pythonPath -m pip install -r (Join-Path $backendPath "requirements-dev.txt")
Assert-SetupExit "Backend dependency installation"
& $pythonPath (Join-Path $backendPath "manage.py") migrate
Assert-SetupExit "Database migration"

Push-Location $frontendPath
try {
    npm.cmd ci
    Assert-SetupExit "Frontend dependency installation"
}
finally {
    Pop-Location
}

if (-not (Test-Path -LiteralPath $envFile)) {
    Copy-Item -LiteralPath $envExample -Destination $envFile
}

Write-Host "Setup complete. Run start_project.bat to launch the application."
