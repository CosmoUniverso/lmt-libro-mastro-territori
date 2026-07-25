#!/usr/bin/env bash
set -euo pipefail
export ENVIRONMENT="${ENVIRONMENT:-development}"
exec uvicorn app.main:app --host "${LMT_DEV_HOST:-127.0.0.1}" --port "${LMT_PORT:-8000}" --reload
