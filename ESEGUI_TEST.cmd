@echo off
    cd /d "%~dp0"
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0WINDOWS\ESEGUI_TEST.ps1"
    set "RC=%ERRORLEVEL%"
    echo.
    if not "%RC%"=="0" echo OPERAZIONE TERMINATA CON ERRORE: %RC%
    pause
    exit /b %RC%
