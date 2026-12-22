@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0WINDOWS\CARICA_TERRITORI_209.ps1"
set CODE=%ERRORLEVEL%
echo.
if not "%CODE%"=="0" echo IMPORTAZIONE NON COMPLETATA. Leggere l'errore.
pause
exit /b %CODE%
