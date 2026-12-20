$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"
$Venv = Join-Path $Backend ".venv"
$Python = Join-Path $Venv "Scripts\python.exe"

if (-not (Test-Path $Python)) {
    Write-Host "Creating backend virtual environment..."
    python -m venv $Venv
    & $Python -m pip install --upgrade pip
    & $Python -m pip install -r (Join-Path $Backend "requirements-dev.txt")
}

if (-not (Test-Path (Join-Path $Backend ".env"))) {
    Copy-Item (Join-Path $Root ".env.example") (Join-Path $Backend ".env")
    Write-Host "Created backend\.env from .env.example. Set SECRET_KEY before exposing this instance."
}

Write-Host "Applying database migrations..."
Push-Location $Backend
try {
    & $Python -m alembic upgrade head
}
finally {
    Pop-Location
}

Write-Host "Starting API..."
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$Backend'; & '$Python' -m uvicorn app.main:app --reload --port 8000"

Write-Host "Starting worker..."
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$Backend'; & '$Python' -m app.worker.runner"

Write-Host "Starting scheduler..."
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$Backend'; & '$Python' -m app.scheduler.runner"

if (-not (Test-Path (Join-Path $Frontend "node_modules"))) {
    Write-Host "Installing frontend dependencies..."
    Push-Location $Frontend
    try {
        cmd /c npm install
    }
    finally {
        Pop-Location
    }
}

Write-Host "Starting frontend at http://localhost:5173 ..."
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$Frontend'; cmd /c npm run dev"

Write-Host ""
Write-Host "API:      http://localhost:8000"
Write-Host "Docs:     http://localhost:8000/docs"
Write-Host "Frontend: http://localhost:5173"
Write-Host "Create your workspace on the sign-in screen, or enable SEED_DEMO in backend\.env."
