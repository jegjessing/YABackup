@echo off
rem Double-click to remove YABackup for the current user.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall.ps1" %*
if errorlevel 1 (
    echo.
    echo Uninstall failed.
)
pause
