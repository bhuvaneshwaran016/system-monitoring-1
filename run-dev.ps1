# Run both backend and frontend servers
# Usage: .\run-dev.ps1

Write-Host "================================================" -ForegroundColor Cyan
Write-Host "Starting System Monitoring - Dev Environment" -ForegroundColor Cyan
Write-Host "================================================" -ForegroundColor Cyan
Write-Host ""

# Paths
$backendPath = "$PSScriptRoot\backend"
$frontendPath = "$PSScriptRoot\frontend"

# Backend startup
Write-Host "Starting Backend Server..." -ForegroundColor Green
$backendJob = Start-Job -ScriptBlock {
    param($path)
    Push-Location $path
    $env:PYTHONPATH = (Get-Item .).FullName
    # Run without --reload to avoid Windows resource exhaustion
    & python -m uvicorn monitoring_project.asgi:application --host 127.0.0.1 --port 8000 --reload
} -ArgumentList $backendPath -Name "backend"

Write-Host "Backend starting on http://127.0.0.1:8000" -ForegroundColor Green

# Give backend a moment to start
Start-Sleep -Seconds 3

# Frontend startup
Write-Host "Starting Frontend Server..." -ForegroundColor Green
$frontendJob = Start-Job -ScriptBlock {
    param($path)
    Push-Location $path
    & npm run dev
} -ArgumentList $frontendPath -Name "frontend"

Write-Host "Frontend starting on http://127.0.0.1:5173" -ForegroundColor Green
Write-Host ""
Write-Host "================================================" -ForegroundColor Cyan
Write-Host "Servers Running:" -ForegroundColor Cyan
Write-Host "  Frontend: http://127.0.0.1:5173" -ForegroundColor Yellow
Write-Host "  Backend:  http://127.0.0.1:8000" -ForegroundColor Yellow
Write-Host "  WebSocket: ws://127.0.0.1:8000/ws/class/{sessionId}/" -ForegroundColor Yellow
Write-Host ""
Write-Host "Press Ctrl+C to stop all servers" -ForegroundColor Cyan
Write-Host "================================================" -ForegroundColor Cyan
Write-Host ""

# Wait for jobs
$jobs = @($backendJob, $frontendJob)
while ($true) {
    $running = $jobs | Where-Object { $_.State -eq 'Running' }
    if ($running.Count -eq 0) {
        Write-Host "All servers stopped." -ForegroundColor Red
        break
    }
    Start-Sleep -Seconds 1
}
