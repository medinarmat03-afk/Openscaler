# ============================================================
#  OpenScaler - Track 1 installer (built-in PowerShell only)
#  Installs Python via winget if missing, then pip dependencies.
#  Run:  powershell -ExecutionPolicy Bypass -File install.ps1
# ============================================================
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot\..

function Test-Python {
    try { python --version 2>$null; return $true } catch { }
    try { py -3 --version 2>$null; return $true } catch { }
    return $false
}

if (-not (Test-Python)) {
    Write-Host "[OpenScaler] Python not found - installing via winget (free)..." -ForegroundColor Yellow
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget install --id Python.Python.3.12 -e --accept-source-agreements --accept-package-agreements
    } else {
        Write-Host "No winget on this system. Install Python 3.10+ from https://python.org/downloads/" -ForegroundColor Red
        exit 1
    }
}

$py = if (Get-Command py -ErrorAction SilentlyContinue) { "py -3" } else { "python" }

Write-Host "[OpenScaler] Installing Python dependencies (all free/open source)..."
Invoke-Expression "$py -m pip install --upgrade pip"
Invoke-Expression "$py -m pip install -r pc\requirements.txt"

Write-Host ""
Write-Host "[OpenScaler] Ready. Quick start:" -ForegroundColor Green
Write-Host "   powershell -File pc\wrappers\diag.ps1          # list windows + GPU"
Write-Host "   pc\wrappers\run.bat --list-windows             # find your game"
Write-Host "   pc\wrappers\run.bat --attach game.exe          # scale it!"
