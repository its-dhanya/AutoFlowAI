#!/bin/sh
# Backend (API) on :8000 and the React app on :5173. Open http://localhost:5173/
cd "$(dirname "$0")"
[ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt; }
[ -d frontend/node_modules ] || (cd frontend && npm ci)
trap 'kill 0' EXIT INT TERM
.venv/bin/python -m uvicorn backend.app.main:app --reload --port 8000 &
(cd frontend && npm run dev -- --port 5173 --strictPort) &
wait
