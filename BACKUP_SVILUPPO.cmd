@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0BACKUP_SVILUPPO.ps1" %*
exit /b %errorlevel%
