# Uninstall Claude Pulse
#   powershell -ExecutionPolicy Bypass -File uninstall.ps1 [-InstallDir <folder>]

param([string]$InstallDir = (Join-Path $env:USERPROFILE "ClaudePulse"))

$ErrorActionPreference = "Continue"

Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
    Where-Object { $_.CommandLine -like "*pulse.pyw*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

$python = (Get-Command python -ErrorAction SilentlyContinue).Source
$hooks = Join-Path $InstallDir "claude_hooks.py"
if ($python -and (Test-Path $hooks)) { & $python $hooks uninstall }

foreach ($dir in @([Environment]::GetFolderPath("Programs"), [Environment]::GetFolderPath("Startup"))) {
    if (-not $dir) { continue }
    $lnk = Join-Path $dir "Claude Pulse.lnk"
    if (Test-Path $lnk) { Remove-Item $lnk -Force }
}

if (Test-Path $InstallDir) {
    Set-Location $env:USERPROFILE
    Remove-Item $InstallDir -Recurse -Force
}
Write-Host "Claude Pulse has been removed." -ForegroundColor DarkYellow
