@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0STATO_SVILUPPO.ps1" %*
exit /b %errorlevel%
