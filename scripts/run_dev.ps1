$ErrorActionPreference = "Stop"
if (-not $env:ENVIRONMENT) { $env:ENVIRONMENT = "development" }
$hostAddress = if ($env:LMT_DEV_HOST) { $env:LMT_DEV_HOST } else { "127.0.0.1" }
$port = if ($env:LMT_PORT) { $env:LMT_PORT } else { "8000" }
python -m uvicorn app.main:app --host $hostAddress --port $port --reload
