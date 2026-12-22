@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0WINDOWS\VERIFICA_FILE.ps1"
set CODE=%ERRORLEVEL%
echo.
if "%CODE%"=="0" echo Controllo integrita completato.
if not "%CODE%"=="0" echo Controllo integrita NON superato.
pause
exit /b %CODE%
