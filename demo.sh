#!/bin/sh
# One command for the demo: starts both servers, waits until the API answers, resets today's day,
# pauses the live simulator, pre-computes the recovery plans and opens the app.
#   ./demo.sh          start everything
#   ./demo.sh --no-open  do not open the browser
cd "$(dirname "$0")"
[ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt; }
[ -d frontend/node_modules ] || (cd frontend && npm ci)
trap 'kill 0' EXIT INT TERM

.venv/bin/python -m uvicorn backend.app.main:app --port 8000 >/tmp/autoflow-api.log 2>&1 &
(cd frontend && npm run dev -- --port 5173 --strictPort >/tmp/autoflow-ui.log 2>&1) &

printf "Waiting for the API"
i=0
until curl -fs http://localhost:8000/api/state >/dev/null 2>&1; do
  i=$((i + 1)); [ $i -gt 90 ] && { echo " failed. See /tmp/autoflow-api.log"; exit 1; }
  printf "."; sleep 1
done
echo " ready"

curl -fs -X POST http://localhost:8000/api/simulator/pause >/dev/null 2>&1 && echo "Live simulator paused"
curl -fs -X POST http://localhost:8000/api/reset -H 'content-type: application/json' -d '{}' >/dev/null && echo "Day reset"
echo "Pre-computing recovery plans (about 20-30 s)..."
curl -fs -X POST http://localhost:8000/api/recovery/plan -H 'content-type: application/json' -d '{}' >/dev/null && echo "Plans ready"

echo "\nAutoFlow is ready:  http://localhost:5173/"
[ "$1" = "--no-open" ] || { command -v open >/dev/null && open http://localhost:5173/; }
wait
