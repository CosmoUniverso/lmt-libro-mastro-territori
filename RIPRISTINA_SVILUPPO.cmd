@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0RIPRISTINA_SVILUPPO.ps1" %*
exit /b %errorlevel%
