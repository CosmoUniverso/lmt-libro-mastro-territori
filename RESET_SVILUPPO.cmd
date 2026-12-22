@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0RESET_SVILUPPO.ps1" %*
exit /b %errorlevel%
