@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0TEST_SVILUPPO.ps1" %*
exit /b %errorlevel%
