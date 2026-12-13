# ============================================================
#  OpenScaler - profile launcher (built-in PowerShell)
#  Example: scale-game.ps1 -Exe game.exe -Framegen interp2x -Filter lanczos
#  Also shows how PowerShell can drive the Python CLI - the
#  "Windows track uses Batch and PowerShell" layer of the stack.
# ============================================================
param(
    [Parameter(Mandatory = $true)][string]$Exe,
    [string]$Title,
    [ValidateSet("off","dup2x","blend2x","interp2x")][string]$Framegen = "off",
    [ValidateSet("nearest","bilinear","bicubic","lanczos")][string]$Filter = "lanczos",
    [ValidateSet("stretch","aspect","integer","center")][string]$Mode = "aspect",
    [int]$OutFps = 60,
    [int]$CaptureFps = 60
)

Set-Location -Path $PSScriptRoot\..
$py = if (Get-Command py -ErrorAction SilentlyContinue) { "py -3" } else { "python" }

$argsList = @("main.py", "--attach", $Exe, "--filter", $Filter,
              "--mode", $Mode, "--framegen", $Framegen,
              "--out-fps", $OutFps, "--capture-fps", $CaptureFps)
if ($Title) { $argsList += @("--title", $Title) }

Write-Host "[OpenScaler] launching: $Exe  ($Framegen / $Filter / $Mode @ ${OutFps}fps)" -ForegroundColor Cyan
Start-Process -FilePath ($py.Split(" ")[0]) -ArgumentList ($py.Split(" ")[1..99] + $argsList) -NoNewWindow -Wait
