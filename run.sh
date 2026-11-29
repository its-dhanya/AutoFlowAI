#!/bin/sh
cd "$(dirname "$0")"
[ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt; }
exec .venv/bin/python -m uvicorn backend.app.main:app --reload --port 8000
