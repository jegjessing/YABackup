# Remove YABackup for the current user, with its shortcuts and scheduled
# backups (Task Scheduler folder \YABackup\). Your settings, backup history,
# saved passwords (Windows Credential Manager) and backups are NOT touched.
$ErrorActionPreference = 'Stop'

$target = Join-Path $env:LOCALAPPDATA 'Programs\YABackup'

Get-Process -Name 'YABackup' -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 500

# Scheduled backups
$tasks = @(Get-ScheduledTask -TaskPath '\YABackup\' -ErrorAction SilentlyContinue)
foreach ($task in $tasks) {
    Write-Host "Removing scheduled task $($task.TaskName)"
    Unregister-ScheduledTask -TaskPath '\YABackup\' -TaskName $task.TaskName -Confirm:$false
}
try {
    $service = New-Object -ComObject Schedule.Service
    $service.Connect()
    $service.GetFolder('\').DeleteFolder('YABackup', 0)
} catch {
    # the folder does not exist, or still holds tasks of another user
}

# Start on login (registry Run key or Startup folder), if YABackup set one
Remove-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' `
    -Name 'YABackup' -ErrorAction SilentlyContinue
$startup = Join-Path ([Environment]::GetFolderPath('Startup')) 'YABackup.lnk'
if (Test-Path $startup) { Remove-Item -Force $startup }

foreach ($folder in 'Programs', 'Desktop') {
    $link = Join-Path ([Environment]::GetFolderPath($folder)) 'YABackup.lnk'
    if (Test-Path $link) {
        Write-Host "Removing $link"
        Remove-Item -Force $link
    }
}

if (Test-Path $target) {
    Write-Host "Removing $target"
    Remove-Item -Recurse -Force $target
}

Write-Host 'YABackup is removed.'
Write-Host 'Kept: your settings, backup history, saved passwords and backups.'
Write-Host 'Delete them yourself if you want.'
