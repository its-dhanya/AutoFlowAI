# AutoFlowAI — ideation-round demo

Working vertical slice of the 15-day plan: shortage detection → compatible-part search → source ranking →
CP-SAT technician/bay scheduling → manager approval → disruption replanning, with baseline-vs-optimized KPIs.

## Phase 6.1: PostgreSQL read APIs

The new read endpoints use the existing Cloud SQL SQLAlchemy session and imported source tables. Start FastAPI
on port 8000, then run `npm run dev` from `frontend/`; Vite proxies `/api` and `/health` to that backend.
Override the proxy target with `VITE_DEV_API_PROXY_TARGET` in the frontend environment when FastAPI runs elsewhere.

| Endpoint | Contract |
|---|---|
| `GET /api/dashboard?dealer_id=D1` | Dealer counts, inventory health, upcoming disruption counts, and historical KPIs |
| `GET /api/repair-orders?dealer_id=D1&page=1&page_size=20&urgency=3&q=brake` | Filtered repair orders with `items` and `pagination` |
| `GET /api/inventory?dealer_id=D1&part_id=BP-100` | Inventory rows with available quantity (`on_hand - reserved - damaged`) |
| `GET /api/parts/search?oem=BP-100&ro=RO-1003` | Compatible network offers and excluded candidates; approved alternatives require repair-order vehicle fitment |

Pagination uses `page >= 1` and `1 <= page_size <= 100`. Invalid parameters return HTTP 422 with
`{"detail":[{"loc":["query","page"],"msg":"...","type":"..."}],"code":"validation_error"}`. Unknown dealers,
parts, or repair orders return HTTP 404 with `{"detail":"...","code":"not_found"}`; database failures return
HTTP 503 without leaking connection details.

This slice is read-only. The older `/api/state` and recovery/approval/disruption endpoints still use the in-memory
demo state. When part search omits `ro`, it uses the existing D1 home-dealer convention and does not offer
interchange candidates whose vehicle fitment cannot be verified.

Dashboard historical on-time rate is calculated from `history_orders.completed_min <= promised_min`; late
orders and total lateness use the imported `late_min` column, and average turnaround is
`completed_min - arrival_min`. Technician and bay utilization are returned as `null` because imported source
tables contain no committed schedule. Technician availability is not inferred: upcoming absence disruptions
are reported separately. A part search with an order applies the summed duration of matching same-date
upcoming part-delay disruptions to the transfer ETA; this is a conservative estimate and does not model
disruption start-time overlap with an individual shipment.

## Run
```
./run.sh            # creates .venv, installs deps, serves http://localhost:8000
.venv/bin/python -m pytest tests/    # backend test suite
```

## Layout (maps to the 8 modules)
| File | Module |
|---|---|
| `backend/app/data.py` | in-memory state for the legacy demo and recovery workflow |
| `backend/app/db/repositories/` | PostgreSQL-backed read queries for dashboard, orders, inventory and parts |
| `backend/app/shortage.py` | A. shortage detection, severity, shared shortages, low stock |
| `backend/app/parts.py` | B. structured fitment + approved-interchange matching, network search |
| `backend/app/sourcing.py` | C. exact subset search; fastest / cheapest / balanced; explanations; rejection reasons |
| `backend/app/scheduler.py` | D. OR-Tools CP-SAT (skills, shifts, bay types, parts-ready, no overlap, lateness + stability objective), independent validator, FIFO baseline |
| `backend/app/orchestrator.py` | E/F. recovery plan, approval, 3 disruptions, diffing |
| `backend/app/kpi.py` | H. KPI calculations |
| `frontend/` | legacy HTML/JS demo and React + Vite + TypeScript application under `frontend/src/` |

## Demo script
1. Control Tower: 3 blocked ROs, BP-100 shared shortage (critical), ALT-200 (high).
2. Recovery Center → Generate: compare fastest / lowest cost / best trade-off, Gantt, rejection reasons, baseline vs optimized.
3. Approve "balanced", then trigger each disruption; show "what changed" and approve the replan.

## Assumptions / limits (state these honestly)
- Synthetic data, one home dealership, one day, times in minutes from 08:00.
- Baseline is our own naive rule (see Recovery Center footnote); improvements are simulated, not real-world.
- Sourcing is exact over compatible offers; transfer fee is flat per shipment.
- The legacy scheduler and recovery/approval workflow still use in-memory state; database read APIs do not
  persist schedules, reservations, approvals, or replans.
- Not built yet: LLM assistant and persistent multi-day scheduling/recovery.

## Scheduler benchmark

```bash
.venv/bin/python -m bench.bench_scheduler
```

Solves 10–200 synthetic repair orders (`bench/gen.py`, placeholder until the calibrated dataset lands) with a
5-second limit and compares against the first-come-first-served baseline. Multi-day data is planned one day
at a time; unfinished jobs roll over to the next day. Pass `deterministic=True` to `scheduler.solve` when
identical output matters (tests, recorded demos).

## Plan quality

```bash
.venv/bin/python -m bench.quality
```

Compares first-come-first-served, a priority greedy (roughly a sensible service advisor) and the solver at 5 s,
30 s and 60 s on 3 random datasets per size. Latest results: `bench/quality_results.txt`.
On 7 of 9 datasets the solver reaches zero late jobs at every time limit. On the 2 hardest (100 and 150
orders, dataset 1) results vary a lot between runs, even at 60 s, which is the main open issue.
Full plans use 30 s and disruption replans 5 s (`orchestrator.PLAN_SECONDS` / `REPLAN_SECONDS`).
