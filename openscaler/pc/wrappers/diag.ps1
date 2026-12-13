# ============================================================
#  OpenScaler - diagnostics (built-in PowerShell, zero installs)
#  Lists visible windows, GPU info and display info so you can
#  pick a capture target and check the machine is game-ready.
# ============================================================
Set-Location -Path $PSScriptRoot\..

Write-Host "=== OpenScaler diagnostics ===" -ForegroundColor Cyan

Write-Host "`n-- Windows (top-level, titled) --"
$py = if (Get-Command py -ErrorAction SilentlyContinue) { "py -3" } else { "python" }
Invoke-Expression "$py main.py --list-windows"

Write-Host "`n-- GPU adapters --"
Get-CimInstance Win32_VideoController |
    Select-Object Name, DriverVersion, @{n="VRAM_GB";e={[math]::Round($_.AdapterRAM/1GB,1)}} |
    Format-Table -AutoSize

Write-Host "-- Display --"
Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.Screen]::AllScreens |
    ForEach-Object { "{0}  {1}x{2}  primary={3}" -f $_.DeviceName, $_.Bounds.Width, $_.Bounds.Height, $_.Primary }

Write-Host "-- Python --"
Invoke-Expression "$py --version"
