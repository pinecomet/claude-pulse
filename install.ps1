# Claude Pulse installeren
#   powershell -ExecutionPolicy Bypass -File install.ps1 [-Autostart] [-NoClaude] [-NoShortcuts] [-InstallDir <map>]
#
#   -Autostart     Claude Pulse start mee als je Windows opstart
#   -NoClaude      geen Claude Code-hooks zetten
#   -NoShortcuts   geen snelkoppeling in het Startmenu
#   -InstallDir    andere map dan %USERPROFILE%\ClaudePulse

param(
    [switch]$Autostart,
    [switch]$NoClaude,
    [switch]$NoShortcuts,
    [string]$InstallDir = (Join-Path $env:USERPROFILE "ClaudePulse")
)

$ErrorActionPreference = "Stop"
$src = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host ""
Write-Host "  Claude Pulse installeren..." -ForegroundColor DarkYellow

# 1. Python zoeken
$python = $null
foreach ($name in @("python", "py")) {
    $cmd = Get-Command $name -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike "*WindowsApps*") { $python = $cmd.Source; break }
}
if (-not $python) {
    Write-Host "  Python niet gevonden. Installeer Python 3 van https://www.python.org/downloads/" -ForegroundColor Red
    Write-Host "  (vink 'Add python.exe to PATH' aan) en start dit script opnieuw."
    exit 1
}
& $python -c "import tkinter" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "  Python heeft geen tkinter. Installeer Python opnieuw met 'tcl/tk and IDLE' aangevinkt." -ForegroundColor Red
    exit 1
}
$pythonw = Join-Path (Split-Path $python) "pythonw.exe"
if (-not (Test-Path $pythonw)) { $pythonw = $python }

# 2. Oude Claude Pulse stoppen
Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
    Where-Object { $_.CommandLine -like "*pulse.pyw*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# 3. Bestanden kopieren
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
foreach ($f in @("pulse.pyw", "pulse_hook.py", "claude_hooks.py", "uninstall.ps1", "uninstall.bat", "README.md", "LICENSE")) {
    $p = Join-Path $src $f
    if (Test-Path $p) { Copy-Item $p $InstallDir -Force }
}
Write-Host "  Bestanden staan in $InstallDir"

# 4. Claude Code-status naar Claude Pulse
if (-not $NoClaude) {
    & $python (Join-Path $InstallDir "claude_hooks.py") install (Join-Path $InstallDir "pulse_hook.py") $python
}

# 5. Snelkoppelingen
$shell = New-Object -ComObject WScript.Shell
function New-PulseShortcut($dir) {
    if (-not $dir) { return }
    $path = Join-Path $dir "Claude Pulse.lnk"
    $lnk = $shell.CreateShortcut($path)
    $lnk.TargetPath = $pythonw
    $lnk.Arguments = '"' + (Join-Path $InstallDir "pulse.pyw") + '"'
    $lnk.WorkingDirectory = $InstallDir
    $lnk.Description = "Claude Pulse, statusbalk voor Claude Code"
    $lnk.Save()
}
if (-not $NoShortcuts) {
    New-PulseShortcut ([Environment]::GetFolderPath("Programs"))
    Write-Host "  Snelkoppeling 'Claude Pulse' staat in het Startmenu"
}
if ($Autostart) {
    New-PulseShortcut ([Environment]::GetFolderPath("Startup"))
    Write-Host "  Claude Pulse start nu mee met Windows"
}

# 6. Starten
Start-Process -FilePath $pythonw -ArgumentList ('"' + (Join-Path $InstallDir "pulse.pyw") + '"') -WorkingDirectory $InstallDir
Write-Host ""
Write-Host "  Klaar! Claude Pulse staat bovenaan in het midden van je scherm." -ForegroundColor Green
Write-Host "  Start een nieuwe Claude Code-sessie om hem te zien werken."
Write-Host ""
