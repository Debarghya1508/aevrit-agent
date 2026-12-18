<#
.SYNOPSIS
    Starts AEVRIT Backend (127.0.0.1:8000) and Studio Frontend (http://localhost:5173) on Windows.
.DESCRIPTION
    Checks prerequisites without modifying system-wide settings or registry.
    Reports clear error messages if Python venv, Node.js, or frontend dependencies are missing.
#>
[CmdletBinding()]
param(
    [switch]$CheckOnly
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$FrontendDir = Join-Path $RepoRoot "frontend"
$EnvFile = Join-Path $RepoRoot ".env"

Write-Host "=== AEVRIT Local Launcher ===" -ForegroundColor Cyan

# 1. Check Python virtual environment
if (-not (Test-Path $VenvPython)) {
    Write-Host "[ERROR] Virtual environment not found at: $VenvPython" -ForegroundColor Red
    Write-Host "Create it first from repo root:" -ForegroundColor Yellow
    Write-Host '  & "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv .venv'
    Write-Host '  .\.venv\Scripts\pip.exe install -e .'
    exit 1
}

# 2. Check .env
if (-not (Test-Path $EnvFile)) {
    Write-Host "[WARN] .env not found at $EnvFile. Copy .env.example to .env and configure your settings." -ForegroundColor Yellow
}

# 3. Check Node.js / npm (local process PATH fallback only)
$NpmCmd = Get-Command "npm.cmd" -ErrorAction SilentlyContinue
if (-not $NpmCmd -and (Test-Path "C:\Program Files\nodejs\npm.cmd")) {
    $env:Path = "C:\Program Files\nodejs;" + $env:Path
    $NpmCmd = Get-Command "npm.cmd" -ErrorAction SilentlyContinue
}
if (-not $NpmCmd) {
    Write-Host "[ERROR] Node.js / npm.cmd not found on PATH or C:\Program Files\nodejs." -ForegroundColor Red
    exit 1
}

# 4. Check frontend node_modules
if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
    Write-Host "[ERROR] Frontend dependencies not installed. Run: cd frontend; npm install" -ForegroundColor Red
    exit 1
}

Write-Host "[OK] Prerequisites verified." -ForegroundColor Green
if ($CheckOnly) {
    exit 0
}

# 5. Start backend on loopback :8000
Write-Host "Starting AEVRIT Backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
$BackendProc = Start-Process -FilePath $VenvPython `
    -ArgumentList "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8000", "--workers", "1" `
    -WorkingDirectory $RepoRoot -PassThru -NoNewWindow

$Healthy = $false
for ($i = 0; $i -lt 30; $i++) {
    if ($BackendProc.HasExited) {
        Write-Host "[ERROR] Backend exited prematurely with code $($BackendProc.ExitCode)." -ForegroundColor Red
        exit 1
    }
    try {
        $Resp = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 2
        if ($Resp.ok) {
            $Healthy = $true
            break
        }
    } catch {
        Start-Sleep -Milliseconds 500
    }
}

if (-not $Healthy) {
    Write-Host "[ERROR] Backend did not become healthy on http://127.0.0.1:8000/api/health within 15s." -ForegroundColor Red
    Stop-Process -Id $BackendProc.Id -Force -ErrorAction SilentlyContinue
    exit 1
}

Write-Host "[OK] Backend healthy." -ForegroundColor Green
Write-Host "Starting AEVRIT Studio on http://localhost:5173 ..." -ForegroundColor Cyan
$FrontendProc = Start-Process -FilePath $NpmCmd.Source `
    -ArgumentList "run", "dev" `
    -WorkingDirectory $FrontendDir -PassThru -NoNewWindow

Write-Host "AEVRIT Studio: http://localhost:5173 | API: http://127.0.0.1:8000" -ForegroundColor Green
Write-Host "Press Ctrl+C to stop both services." -ForegroundColor Gray

try {
    Wait-Process -Id $BackendProc.Id, $FrontendProc.Id -ErrorAction SilentlyContinue
} finally {
    if ($BackendProc -and -not $BackendProc.HasExited) { Stop-Process -Id $BackendProc.Id -Force -ErrorAction SilentlyContinue }
    if ($FrontendProc -and -not $FrontendProc.HasExited) { Stop-Process -Id $FrontendProc.Id -Force -ErrorAction SilentlyContinue }
}
