<#
.SYNOPSIS
    AEVRIT Windows Preflight Diagnostic Script (Phase 1 — v3.3).
    Checks Python, Node.js, npm, Hermes, dependencies, SQLite integrity,
    disk/RAM/GPU resources, port 8000, backend health, and frontend bundle.
    Never installs software, downloads models, or modifies user data.
#>
param(
    [switch]$Json
)

$ErrorActionPreference = "Continue"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Results = @()

function Add-Check {
    param([string]$Name, [string]$Status, [string]$Detail, [string]$Remediation = "")
    $script:Results += [PSCustomObject]@{
        Check       = $Name
        Status      = $Status
        Detail      = $Detail
        Remediation = $Remediation
    }
}

# 1. Python (.venv)
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (Test-Path $VenvPython) {
    $pyVer = (& $VenvPython --version 2>&1) -join " "
    Add-Check "Python (.venv)" "PASS" $pyVer
} else {
    Add-Check "Python (.venv)" "FAIL" "Missing $VenvPython" "Run: python -m venv .venv; .\.venv\Scripts\pip install -e .[dev,desktop]"
}

# 2. Node.js & npm (auto-check standard Windows install path without mutating machine PATH)
$NodeExe = (Get-Command node -ErrorAction SilentlyContinue).Source
if (-not $NodeExe -and (Test-Path "C:\Program Files\nodejs\node.exe")) {
    $NodeExe = "C:\Program Files\nodejs\node.exe"
    $env:PATH = "C:\Program Files\nodejs;$env:PATH"
    Add-Check "Node.js PATH" "WARN" "Found at C:\Program Files\nodejs\node.exe but missing from session PATH" "Add C:\Program Files\nodejs to User/System PATH and restart shell."
}
if ($NodeExe) {
    $nodeVer = (& $NodeExe -v 2>&1) -join " "
    Add-Check "Node.js" "PASS" "$nodeVer ($NodeExe)"
} else {
    Add-Check "Node.js" "FAIL" "node.exe not found" "Install Node.js LTS from https://nodejs.org/ and add to PATH."
}

$NpmCmd = (Get-Command npm -ErrorAction SilentlyContinue).Source
if ($NpmCmd) {
    $npmVer = (& $NpmCmd -v 2>&1) -join " "
    Add-Check "npm" "PASS" "v$npmVer"
} else {
    Add-Check "npm" "FAIL" "npm not found" "Ensure Node.js installation includes npm on PATH."
}

# 3. Hermes executable
$HermesPaths = @(
    "$env:LOCALAPPDATA\hermes\bin\hermes.exe",
    "$env:USERPROFILE\.hermes\bin\hermes.exe"
)
$HermesExe = $HermesPaths | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($HermesExe) {
    Add-Check "Hermes Agent" "PASS" $HermesExe
} else {
    Add-Check "Hermes Agent" "WARN" "hermes.exe not found in default locations" "Verify HERMES_HOME in .env or install Hermes Agent."
}

# 4. Ollama (optional local LLM)
$OllamaExe = (Get-Command ollama -ErrorAction SilentlyContinue).Source
if ($OllamaExe) {
    Add-Check "Ollama (Local LLM)" "PASS" $OllamaExe
} else {
    Add-Check "Ollama (Local LLM)" "WARN" "Not installed (local quantized inference blocked)" "Optional: install Ollama if >= 4 GB free RAM is available."
}

# 5. Core Python dependencies
if (Test-Path $VenvPython) {
    $depOut = & $VenvPython -c "import fastapi, sqlalchemy, fastembed, docx, pypdf; print('OK')" 2>&1
    if ($LASTEXITCODE -eq 0) {
        Add-Check "Python Dependencies" "PASS" "fastapi, sqlalchemy, fastembed, python-docx, pypdf importable"
    } else {
        Add-Check "Python Dependencies" "FAIL" ($depOut -join " ") "Run: .\.venv\Scripts\pip install -e .[dev,desktop]"
    }
}

# 6. SQLite database integrity (read-only pragma check)
$DbPath = Join-Path $RepoRoot "data\aevrit.db"
if ((Test-Path $DbPath) -and (Test-Path $VenvPython)) {
    $dbOut = & $VenvPython -c "import sqlite3; c=sqlite3.connect(r'$DbPath'); print(c.execute('PRAGMA integrity_check').fetchone()[0]); c.close()" 2>&1
    if (($dbOut -join "") -match "^ok$") {
        $sizeMB = [math]::Round((Get-Item $DbPath).Length / 1MB, 2)
        Add-Check "Database Integrity" "PASS" "$DbPath ($sizeMB MB, integrity_check=ok)"
    } else {
        Add-Check "Database Integrity" "FAIL" ($dbOut -join " ") "Restore from latest verified backup in data\backups\."
    }
} elseif (-not (Test-Path $DbPath)) {
    Add-Check "Database Integrity" "WARN" "No live DB yet at $DbPath" "Backend will initialize schema on first launch."
}

# 7. Disk Space
$Drive = Get-PSDrive C
$FreeGB = [math]::Round($Drive.Free / 1GB, 1)
if ($FreeGB -ge 10) {
    Add-Check "Disk Space (C:)" "PASS" "$FreeGB GB free"
} else {
    Add-Check "Disk Space (C:)" "WARN" "$FreeGB GB free (< 10 GB)" "Free disk space before indexing or local model downloads."
}

# 8. System RAM
$Os = Get-CimInstance Win32_OperatingSystem
$FreeRamMB = [math]::Round($Os.FreePhysicalMemory / 1024, 0)
$TotalRamMB = [math]::Round($Os.TotalVisibleMemorySize / 1024, 0)
if ($FreeRamMB -ge 3072) {
    Add-Check "System RAM" "PASS" "$FreeRamMB MB free / $TotalRamMB MB total"
} else {
    Add-Check "System RAM" "WARN" "$FreeRamMB MB free / $TotalRamMB MB total (< 3 GB free)" "Close unused heavy apps before local LLM inference."
}

# 9. GPU Resources
try {
    $gpu = (nvidia-smi --query-gpu=name,memory.free,memory.total,driver_version --format=csv,noheader 2>&1) -join "; "
    if ($LASTEXITCODE -eq 0 -and $gpu) {
        Add-Check "GPU (CUDA)" "PASS" $gpu
    } else {
        Add-Check "GPU (CUDA)" "WARN" "nvidia-smi unavailable" "Install NVIDIA drivers for GPU acceleration."
    }
} catch {
    Add-Check "GPU (CUDA)" "WARN" "nvidia-smi not found" "Install NVIDIA drivers if using GPU inference."
}

# 10. Port 8000 & Backend Health
$Port8000 = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($Port8000) {
    try {
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 3
        Add-Check "Backend (127.0.0.1:8000)" "PASS" "Running (PID $($Port8000[0].OwningProcess), status=$($health.status))"
    } catch {
        Add-Check "Backend (127.0.0.1:8000)" "WARN" "Port 8000 occupied (PID $($Port8000[0].OwningProcess)) but /api/health unreachable" "Verify or stop conflicting process on port 8000."
    }
} else {
    Add-Check "Backend (127.0.0.1:8000)" "INFO" "Port 8000 free (backend not currently running)" "Launch AEVRIT Studio or uvicorn backend.main:app --host 127.0.0.1 --port 8000"
}

# 11. Frontend Production Bundle & Version Alignment
$DistIndex = Join-Path $RepoRoot "frontend\dist\index.html"
if (Test-Path $DistIndex) {
    $ageMin = [math]::Round(((Get-Date) - (Get-Item $DistIndex).LastWriteTime).TotalMinutes, 1)
    Add-Check "Frontend Bundle" "PASS" "$DistIndex (built $ageMin min ago)"
} else {
    Add-Check "Frontend Bundle" "FAIL" "Missing frontend\dist\index.html" "Run: cd frontend; npm run build"
}

if ($Json) {
    $Results | ConvertTo-Json -Depth 3
} else {
    Write-Host "`n=== AEVRIT Preflight Diagnostics ===" -ForegroundColor Cyan
    $Results | Format-Table -AutoSize -Wrap
    $FailCount = ($Results | Where-Object { $_.Status -eq "FAIL" }).Count
    $WarnCount = ($Results | Where-Object { $_.Status -eq "WARN" }).Count
    Write-Host "Summary: $FailCount FAIL, $WarnCount WARN`n" -ForegroundColor $(if ($FailCount -gt 0) { "Red" } elseif ($WarnCount -gt 0) { "Yellow" } else { "Green" })
    if ($FailCount -gt 0) { exit 1 }
}
