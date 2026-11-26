# Starts DevPulse locally. Ports 8001/3001 because another local project uses 8000/3000.
Set-Location $PSScriptRoot
docker compose up -d --wait
if ($LASTEXITCODE -ne 0) { Write-Host "Docker is not ready. Open Docker Desktop, wait for it, run this again." -ForegroundColor Red; exit 1 }
Set-Location backend
uv run alembic upgrade head
if ($LASTEXITCODE -ne 0) { Write-Host "Database migration failed (see above)." -ForegroundColor Red; Set-Location ..; exit 1 }
Start-Process powershell -ArgumentList '-NoExit', '-Command', 'uv run uvicorn app.main:app --port 8001'
Set-Location ..\frontend
$env:NEXT_PUBLIC_API_URL = 'http://localhost:8001'
# npm.cmd, not npm: the PowerShell shim can swallow the "--"
Start-Process powershell -ArgumentList '-NoExit', '-Command', 'npm.cmd run dev -- -p 3001'
Set-Location ..
Write-Host "Open http://localhost:3001"
