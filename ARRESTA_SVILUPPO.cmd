@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0ARRESTA_SVILUPPO.ps1" %*
exit /b %errorlevel%
