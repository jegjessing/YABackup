# Install YABackup @VERSION@ for the current user (no admin rights needed).
#   app       %LOCALAPPDATA%\Programs\YABackup
#   shortcut  Start Menu\Programs\YABackup.lnk (and optionally on the desktop)
param(
    [switch]$DesktopShortcut,
    [switch]$NoDesktopPrompt,
    [switch]$NoLaunch
)
$ErrorActionPreference = 'Stop'

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$source = Join-Path $here 'YABackup'
$target = Join-Path $env:LOCALAPPDATA 'Programs\YABackup'
$exe = Join-Path $target 'YABackup.exe'

if (-not (Test-Path (Join-Path $source 'YABackup.exe'))) {
    Write-Error "$source\YABackup.exe not found; run this from the unpacked zip."
}

# A running copy keeps its files locked; stop it first.
Get-Process -Name 'YABackup' -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 500

Write-Host "Installing YABackup @VERSION@ to $target"
if (Test-Path $target) { Remove-Item -Recurse -Force $target }
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
Copy-Item -Recurse -Path $source -Destination $target

function New-Shortcut([string]$Path) {
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($Path)
    $link.TargetPath = $exe
    $link.WorkingDirectory = $target
    $link.IconLocation = "$exe,0"
    $link.Description = 'YABackup - backups with restic'
    $link.Save()
}

$startMenu = Join-Path ([Environment]::GetFolderPath('Programs')) 'YABackup.lnk'
New-Shortcut $startMenu
Write-Host "Start Menu shortcut: $startMenu"

if (-not $DesktopShortcut -and -not $NoDesktopPrompt) {
    $answer = Read-Host 'Also put a shortcut on the desktop? [y/N]'
    $DesktopShortcut = $answer -match '^(y|yes|j|ja)$'
}
if ($DesktopShortcut) {
    $desktop = Join-Path ([Environment]::GetFolderPath('Desktop')) 'YABackup.lnk'
    New-Shortcut $desktop
    Write-Host "Desktop shortcut: $desktop"
}

Write-Host 'Done.'
if (-not $NoLaunch) { Start-Process -FilePath $exe }
