# Install Claude Pulse
#   powershell -ExecutionPolicy Bypass -File install.ps1 [-Autostart] [-NoClaude] [-NoShortcuts] [-InstallDir <folder>]
#
#   -Autostart     start Claude Pulse together with Windows
#   -NoClaude      do not add the Claude Code hooks
#   -NoShortcuts   no shortcut in the Start menu
#   -InstallDir    folder other than %USERPROFILE%\ClaudePulse

param(
    [switch]$Autostart,
    [switch]$NoClaude,
    [switch]$NoShortcuts,
    [string]$InstallDir = (Join-Path $env:USERPROFILE "ClaudePulse")
)

$ErrorActionPreference = "Stop"
$src = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host ""
Write-Host "  Installing Claude Pulse..." -ForegroundColor DarkYellow

# 1. Find Python
$python = $null
foreach ($name in @("python", "py")) {
    $cmd = Get-Command $name -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike "*WindowsApps*") { $python = $cmd.Source; break }
}
if (-not $python) {
    Write-Host "  Python not found. Install Python 3 from https://www.python.org/downloads/" -ForegroundColor Red
    Write-Host "  (tick 'Add python.exe to PATH') and run this script again."
    exit 1
}
& $python -c "import tkinter" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "  Python has no tkinter. Reinstall Python with 'tcl/tk and IDLE' ticked." -ForegroundColor Red
    exit 1
}
$pythonw = Join-Path (Split-Path $python) "pythonw.exe"
if (-not (Test-Path $pythonw)) { $pythonw = $python }

# 2. Stop the old Claude Pulse
Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
    Where-Object { $_.CommandLine -like "*pulse.pyw*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# 3. Copy files
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
foreach ($f in @("pulse.pyw", "translations.py", "pulse_hook.py", "claude_hooks.py", "uninstall.ps1", "uninstall.bat", "README.md", "LICENSE")) {
    $p = Join-Path $src $f
    if (Test-Path $p) { Copy-Item $p $InstallDir -Force }
}
Write-Host "  Files are in $InstallDir"

# 4. Claude Code status to Claude Pulse
if (-not $NoClaude) {
    & $python (Join-Path $InstallDir "claude_hooks.py") install (Join-Path $InstallDir "pulse_hook.py") $python
}

# 5. Shortcuts
$shell = New-Object -ComObject WScript.Shell
function New-PulseShortcut($dir) {
    if (-not $dir) { return }
    $path = Join-Path $dir "Claude Pulse.lnk"
    $lnk = $shell.CreateShortcut($path)
    $lnk.TargetPath = $pythonw
    $lnk.Arguments = '"' + (Join-Path $InstallDir "pulse.pyw") + '"'
    $lnk.WorkingDirectory = $InstallDir
    $lnk.Description = "Claude Pulse, status bar for Claude Code"
    $lnk.Save()
}
if (-not $NoShortcuts) {
    New-PulseShortcut ([Environment]::GetFolderPath("Programs"))
    Write-Host "  Shortcut 'Claude Pulse' added to the Start menu"
}
if ($Autostart) {
    New-PulseShortcut ([Environment]::GetFolderPath("Startup"))
    Write-Host "  Claude Pulse now starts with Windows"
}

# 6. Start
Start-Process -FilePath $pythonw -ArgumentList ('"' + (Join-Path $InstallDir "pulse.pyw") + '"') -WorkingDirectory $InstallDir
Write-Host ""
Write-Host "  Done! Claude Pulse is at the top centre of your screen." -ForegroundColor Green
Write-Host "  Start a new Claude Code session to see it in action."
Write-Host ""
