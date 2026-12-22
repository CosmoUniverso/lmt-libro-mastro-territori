@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Esegui prima INSTALLA_E_CONFIGURA.cmd
  exit /b 2
)
if "%~1"=="" (
  echo Uso: VERIFICA_REGISTRO_V2.cmd "C:\percorso\LMT_registro.json"
  exit /b 2
)
".venv\Scripts\python.exe" -m scripts.inspect_v2_offline "%~1" --max-territory 209
exit /b %ERRORLEVEL%
