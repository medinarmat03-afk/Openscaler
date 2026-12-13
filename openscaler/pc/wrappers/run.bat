@echo off
rem ============================================================
rem  OpenScaler - Track 1 launcher (pure Batch, no extra tools)
rem  Double-click to launch with saved settings, or:
rem    run.bat --attach game.exe --framegen interp2x
rem ============================================================
setlocal EnableDelayedExpansion

cd /d "%~dp0"

rem --- find Python (py launcher first, then python) ------------
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
    echo [OpenScaler] Python not found. Run install.ps1 first,
    echo             or install Python 3.10+ from python.org ^(free^).
    pause & exit /b 1
)

rem --- install deps on first run -------------------------------
if not exist ".deps_installed" (
    echo [OpenScaler] First run: installing free dependencies...
    %PY% -m pip install --quiet -r requirements.txt
    if errorlevel 1 (
        echo [OpenScaler] pip failed. Try:  %PY% -m pip install numpy Pillow websockets
        pause & exit /b 1
    )
    echo done> .deps_installed
)

rem --- launch --------------------------------------------------
%PY% main.py %*
if errorlevel 1 pause
endlocal
