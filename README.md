# AutoFlowAI — ideation-round demo

Working vertical slice of the 15-day plan: shortage detection → compatible-part search → source ranking →
CP-SAT technician/bay scheduling → manager approval → disruption replanning, with baseline-vs-optimized KPIs.

## Run the demo

```bash
./demo.sh
```

Starts the API (8000) and the React app (5173), waits until the API answers, resets today's day, pauses the live
simulator, pre-computes the recovery plans and opens http://localhost:5173/. `./run.sh` starts the same servers
without the reset. The first plan takes about 20-30 s; `demo.sh` and the app (on first load) compute it ahead of time.

## How it works

1. **Detect** blocked jobs: orders whose parts the dealer's own stock cannot cover.
2. **Source** the missing parts from other dealers and the warehouse (fitment checked, approved alternates considered)
   under three policies: fastest, cheapest, best trade-off (schedule-aware, prices lateness).
3. **Schedule** technicians and bays with OR-tools CP-SAT, with a greedy floor so a plan always exists.
4. **Verify** every plan independently with Z3 (about 1,000 rules) before it can be approved.
5. **Approve** to reserve the stock; **replan** when a transfer is delayed, a source's stock disappears or a
   technician leaves, and review exactly which jobs move.

The React app follows that flow: Control Tower, Recovery Center (shortages, compare and approve, schedule and replan),
Analytics (before/after impact), plus Repair Orders, Parts Intelligence, Dealer Network (all five dealers' shortages
against each other's spare stock, `GET /api/network`), the AI assistant and guided demo scenarios.

## Evidence

- `bench/disruption_robustness.py` applies random disruptions (delayed transfer, stock unavailable, technician
  leaves) to an approved plan and checks each replan against the constraint checker and Z3.
  Latest runs: 150 of 150 replans valid and Z3-verified: 50 on D1 (seed 7, `bench/disruption_results.txt`) and 100 across
  D1-D5 (20 each, seeds 11 and 23, `bench/disruption_results_all_dealers.txt`). Dataset CSVs, day 0, no database.
- `bench/reliability.py` measures run-to-run scheduler stability (`bench/reliability_results.txt`).
- `pytest tests` covers the planner, sourcing, verification, the read APIs, the simulator and the network view.

## Known limits

Approvals and replans are held in memory (persistence to Postgres is planned); recovery plans one dealer at a time;
results are simulated comparisons of the same day planned with and without AutoFlow, not forecasts.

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

## Phase 1: Live repair-order simulator

The simulator writes generated orders to the existing `repair_orders` and `ro_parts`
tables. It uses the shared SQLAlchemy session factory, existing dealership/vehicle/
part/fitment records, and service templates from seeded repair orders. It does not
change inventory, assign resources, or alter existing rows. No migration is needed.

Set `LIVE_SIMULATOR_INTERVAL_SECONDS` in `.env` to a positive interval in seconds
(default `30`, maximum `86400`). Start FastAPI as usual:

```powershell
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --reload --port 8000
```

Generate one order with a stable idempotency key (reuse the same key if retrying):

```powershell
Invoke-RestMethod -Method Post `
  -Uri http://localhost:8000/api/simulator/orders `
  -Headers @{"Idempotency-Key" = "demo-order-20261204-001"}
```

Start and pause continuous generation through the API. The optional interval
overrides the environment value for this server process; omitting it uses the
environment setting.

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/simulator/start `
  -ContentType "application/json" -Body '{"interval_seconds":30}'
Invoke-RestMethod -Method Get -Uri http://localhost:8000/api/simulator/status
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/simulator/pause
```

The API worker runs outside request handlers. A single order is inserted together
with all its part lines in one transaction. The required `Idempotency-Key` maps to
a stable `LIVE-` order ID, so request retries return the existing order instead of
inserting another. Continuous generation uses a new unique key for each order.
Generation and insertion outcomes are logged by the backend.

CLI alternative (Ctrl+C pauses the CLI worker):

```powershell
.venv\Scripts\python.exe -m backend.app.simulator.cli once
.venv\Scripts\python.exe -m backend.app.simulator.cli once --idempotency-key demo-cli-001
.venv\Scripts\python.exe -m backend.app.simulator.cli run --interval-seconds 30
```

Example generated order and its `ro_parts` row (values are illustrative):

```text
repair_orders:
  ro_id=LIVE-<stable-id>, dealer_id=D3, vehicle_id=V0001
  job="Front brake pads", skill="brakes", duration_min=120
  bay_types="lift", urgency_1to3=3, reason="Breakdown (road call)"
  date=2026-12-04, day_index=0, arrival_min=135, promised_min=300

ro_parts:
  ro_id=LIVE-<same-stable-id>, part_id=BP-BRE-OE, qty=2
```

Confirm live records in PostgreSQL:

```sql
SELECT ro_id, dealer_id, vehicle_id, job, urgency_1to3, date,
       arrival_min, promised_min
FROM repair_orders
WHERE ro_id LIKE 'LIVE-%'
ORDER BY date DESC, arrival_min DESC;

SELECT ro.ro_id, ro.dealer_id, ro.vehicle_id, ro.job,
       rp.part_id, p.name AS part_name, rp.qty
FROM repair_orders AS ro
LEFT JOIN ro_parts AS rp ON rp.ro_id = ro.ro_id
LEFT JOIN parts AS p ON p.part_id = rp.part_id
WHERE ro.ro_id LIKE 'LIVE-%'
ORDER BY ro.date DESC, ro.arrival_min DESC, rp.part_id;
```

The existing React Repair Orders page reads the same tables via
`GET /api/repair-orders`. After generating an order, reload the page, enter the
returned `dealer_id` in its Dealer ID filter, apply it, and search for the returned
`LIVE-...` ID. The page does not auto-refresh. Focused simulator tests use isolated
SQLite databases:

```powershell
.venv\Scripts\python.exe -m pytest tests\test_live_simulator.py -q
```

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

## Running the demo
```bash
./run.sh          # API on :8000 and the React app on :5173
```
Open **http://localhost:5173/**. (The backend's own root redirects there; the original screens are at
`localhost:8000/legacy`.) Plans are generated in the background after startup, so the first Generate click is instant.

## Demo script
The **Demo scenarios** page (`/demo`, or `POST /api/scenarios/{primary|transfer_delay|competing}/run`) runs the
three scenarios from the plan through the real planner and re-checks each result independently (no double-booked
technician or bay, skills, bay types, shifts, parts ready, stock accounting, Z3). A run resets today's floor.
1. **Critical parts shortage:** Control Tower shows blocked orders; Recovery Center → Generate compares fastest /
   lowest cost / best trade-off with the before/after table; approve the Best trade-off plan.
2. **Transfer delay:** after approving, "Something went wrong?" → a transfer is delayed → review what changed → approve.
3. **Competing orders:** several orders short of the same part (OIL-NEX-AM on the dataset day) and competing for
   technicians; units go to the higher-priority order first and the schedule has no clashes.
4. **AI Assistant:** ask about blocked orders, why a source was chosen, who can do a job; each reply lists the tools used.

## Assumptions / limits (state these honestly)
- Synthetic data, one day, times in minutes from 08:00. Recovery plans one dealer at a time (switch with the Dealer
  picker or `POST /api/reset {"dealer": "D2"}`); switching discards the approved plan.
- Baseline is our own naive rule (see Recovery Center footnote); improvements are simulated, not real-world.
- Sourcing is exact over compatible offers; transfer fee is flat per shipment.
- The legacy scheduler and recovery/approval workflow still use in-memory state; database read APIs do not
  persist schedules, reservations, approvals, or replans.
- Recovery runs on the database (or the dataset CSVs); approvals, reservations and replans are held in memory and
  are not written back.
- Not built yet: persistent multi-day scheduling/recovery.

## AI assistant (Module G)
The "Ask AI" chat in the corner of every page of the React app, `POST /api/assistant {question, history}`. A language model answers by calling eight
read-only backend tools (blocked orders, order detail, why a source was chosen, sourcing options for an order,
qualified technicians, network stock, KPIs, a transfer-delay what-if run on a copy). Every reply lists the tool calls
it made. The system prompt forbids stating anything a tool did not return.

Pick a provider in `.env`: free Gemini (`LLM_PROVIDER=gemini`, `LLM_API_KEY=` from aistudio.google.com/apikey), any
OpenAI-compatible service (`LLM_PROVIDER=openai`, `LLM_API_KEY`, `LLM_BASE_URL`), or Anthropic (`ANTHROPIC_API_KEY`).
`ASSISTANT_MODEL` overrides the default model. Without a key the same tools are driven by a
keyword router ("offline mode"): it covers the example questions but not free-form language, and the page says so.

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

## Formal verification (Microsoft Z3)

The optimiser (OR-Tools CP-SAT) finds a plan; [`backend/app/verify.py`](backend/app/verify.py) independently *proves* it legal with
Z3, a different engine and encoding. Every plan returned by `/api/recovery/plan` and every disruption replan carries a
`verification` block, and `approve` refuses a plan Z3 cannot verify.

| Check | What Z3 proves | If it fails |
|---|---|---|
| Schedule rules | skill match, bay type, duration, inside shift, parts ready, no technician/bay double-booking | unsat core names the exact rule and job, e.g. `skill\|RO-1003` |
| Sourcing rules | stock exists at the source, part fits the vehicle, interchange is OEM-approved, units cover the shortage, ETAs match the transfer table, no job starts before its part arrives | names the rule, e.g. `stock\|D3\|BP-100` |
| Deferral audit | for each deferred job, no free slot exists without moving other jobs | returns the slot (tech, bay, start) as a witness |

Cost: ~15 ms on the demo, ~1.4 s for a 252-order week (4,469 rules). Tests: `tests/test_verify.py` tampers with plans and checks
Z3 names the broken rule. Z3's Python API is not thread-safe, so verification is serialised with a lock.
