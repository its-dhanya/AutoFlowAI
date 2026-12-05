#!/bin/sh
cd "$(dirname "$0")"
[ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt; }
# One URL for the demo: build the React app once and the backend serves it at http://localhost:8000/
[ -f frontend/dist/index.html ] || { command -v npm >/dev/null && (cd frontend && npm ci && npm run build); }
exec .venv/bin/python -m uvicorn backend.app.main:app --reload --port 8000
