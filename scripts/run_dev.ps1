$ErrorActionPreference = "Stop"
python -m app.cli init-db
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
