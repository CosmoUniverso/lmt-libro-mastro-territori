#!/usr/bin/env bash
set -euo pipefail
python -m app.cli init-db
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
