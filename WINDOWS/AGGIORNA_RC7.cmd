@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0AGGIORNA_RC7.ps1"
if errorlevel 1 pause
