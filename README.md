# AutoFlow AI: service recovery for car workshops

> **Prototype round submission.** A working prototype on a synthetic five-dealer dataset, not a production deployment.

**Team Ctrl + Her:** Dhanya Venkatesh (optimisation and AI), Bhasvati Srishti (backend and PostgreSQL),
Arulmozhi John (React frontend).

A customer's car is on the lift, the technician is ready, and the part isn't there. AutoFlow AI finds every job
that is blocked on parts, sources the missing parts from other dealers and the central warehouse, schedules
technicians and bays around when those parts actually arrive, proves the plan is legal, and replans in seconds
when something goes wrong during the day. A manager approves every plan.

- **Detect** blocked repair orders and rank the shortages.
- **Source** each missing part under three policies: fastest, cheapest and a schedule-aware best trade-off.
- **Schedule** technicians and bays with OR-Tools CP-SAT, with a greedy plan as a safety net.
- **Verify** every plan independently with Microsoft Z3 (about 1,000 rules per plan) before it can be approved.
- **Replan** when a transfer is delayed, a source's stock disappears or a technician leaves, and show exactly
  which jobs move.

---

## Contents

1. [Quick start](#quick-start)
2. [Features](#features)
3. [Architecture](#architecture)
4. [How a recovery works](#how-a-recovery-works)
5. [Configuration](#configuration)
6. [Database setup (optional)](#database-setup-optional)
7. [Tests and benchmarks](#tests-and-benchmarks)
8. [API reference](#api-reference)
9. [Project layout](#project-layout)
10. [Assumptions and limits](#assumptions-and-limits)

---

## Quick start

**Prerequisites:** Python 3.11 or newer, Node.js 20.19 or newer (or 22.12+), and `curl`. No database or API key is needed: without
one, AutoFlow plans from the dataset CSVs in `data/generated/` and the assistant runs in offline mode.

### macOS / Linux

```bash
git clone https://github.com/its-dhanya/AutoFlowAI.git
cd AutoFlowAI
./demo.sh
```

`demo.sh` creates `.venv`, installs the Python and npm dependencies on first run, starts the API on port 8000 and
the React app on port 5173, resets the day, pre-computes the recovery plans (20-50 s) and opens
**http://localhost:5173/**. Stop everything with Ctrl+C.

`./run.sh` starts the same two servers without the reset and pre-computation (the API reloads on code changes).

### Windows (PowerShell)

```powershell
git clone https://github.com/its-dhanya/AutoFlowAI.git
cd AutoFlowAI
python -m venv .venv
.venv\Scripts\pip install -r backend\requirements.txt
cd frontend; npm ci; cd ..

# terminal 1: API
.venv\Scripts\python -m uvicorn backend.app.main:app --port 8000
# terminal 2: React app
cd frontend; npm run dev -- --port 5173 --strictPort
```

Then open **http://localhost:5173/**. Opening http://localhost:8000/ redirects there too.

### A two-minute tour

1. **Control Tower:** today's floor for the selected dealer, with the jobs blocked on parts.
2. **Recovery Center → Shortages:** the missing parts, by severity. Click **Generate recovery plans**.
3. **Compare & approve:** fastest, lowest cost and best trade-off side by side, against a first-come, first-served
   baseline. Expand *Why this source* on any part, drag the price-of-lateness slider, then **Approve**.
4. **Schedule & replan:** the approved Gantt chart. Click **Delay a transfer by 2 h** to see the replan: which source
   changed, which jobs moved, and the new plan re-verified. Approve or dismiss it.
5. **Analytics:** the day with and without AutoFlow. **Dealer Network:** who can supply whom across all five dealers.
6. **Ask AI** (bottom-right on every page): ask why a source was chosen, or what happens if a transfer is late.

---

## Features

| Area | What it does |
|---|---|
| Control Tower | Live view of a dealer's day: orders, blocked jobs, technician load, a repair-order simulator |
| Shortage detection | Finds orders the dealer's own stock cannot cover; severity, shared shortages, low stock |
| Compatible parts | Exact fitment plus OEM-approved interchange parts, checked against the vehicle |
| Three sourcing policies | Fastest, cheapest, and best trade-off, which prices each source mix by its real cost once scheduled |
| Explanations | Every sourcing decision lists why, and which faster or cheaper options were ruled out |
| Price of lateness | A slider re-prices the evaluated source mixes and shows where the choice switches |
| Scheduling | CP-SAT over skills, shifts, bay types, parts-ready times and no double-booking; greedy floor |
| Formal verification | Z3 proves each plan against about 1,000 rules and names the broken rule if one fails |
| Approval and reservations | Approving reserves the stock at the source dealers; saved to PostgreSQL when a database is used |
| Disruption replanning | Transfer delayed, stock unavailable or technician absent; minimal changes, re-verified, approve or dismiss |
| Analytics | Before/after impact, history trends, a parts heatmap |
| Dealer Network | Map of which dealers can fill which shortages, with the approved transfers and arrival times |
| AI assistant | Chat in the corner of every page; answers only from backend tools, lists every tool it called |
| Demo scenarios | Three scripted scenarios run through the real planner and re-checked independently |

---

## Architecture

```mermaid
flowchart LR
    subgraph Browser["React app (Vite, TypeScript) :5173"]
        CT[Control Tower]
        RC[Recovery Center]
        AN[Analytics]
        NW[Dealer Network]
        RO[Repair Orders / Parts]
        AI[Ask AI dock]
    end

    subgraph API["FastAPI backend :8000"]
        ORC[orchestrator.py<br/>plan, approve, disrupt, replan]
        SH[shortage.py<br/>detect blocked jobs]
        PA[parts.py<br/>fitment + interchange]
        SO[sourcing.py<br/>fastest / cheapest / balanced]
        SC[scheduler.py<br/>OR-Tools CP-SAT + greedy floor]
        VE[verify.py<br/>Microsoft Z3 proofs]
        KP[kpi.py<br/>KPIs and baseline]
        AS[assistant.py<br/>tool-calling LLM]
        RD[read API + simulator<br/>dashboard, orders, inventory]
    end

    subgraph Data["Data sources"]
        PG[(PostgreSQL / Cloud SQL)]
        CSV[(Dataset CSVs<br/>data/generated)]
    end

    LLM{{LLM provider<br/>Gemini / OpenAI-compatible / Anthropic<br/>optional}}

    Browser -- "/api via Vite proxy" --> API
    ORC --> SH --> PA --> SO --> SC --> VE
    ORC --> KP
    AS --> ORC
    AS -.-> LLM
    ORC <--> PG
    ORC <--> CSV
    RD <--> PG
```

The backend reads one dealer-day at a time from PostgreSQL, or from the dataset CSVs when no database is configured
(`backend/app/sources.py`). Approvals, reservations and replans are saved to PostgreSQL when the database is the
source; otherwise they live in memory.

---

## How a recovery works

```mermaid
flowchart TD
    A[Repair orders for the day] --> B{Parts in local stock?}
    B -- yes --> S
    B -- no --> C[Shortage detection<br/>severity, shared parts]
    C --> D[Find compatible parts<br/>fitment, approved interchange]
    D --> E[Source under 3 policies]
    E --> E1[Fastest]
    E --> E2[Cheapest]
    E --> E3[Best trade-off<br/>screen 400 source mixes,<br/>fully schedule the best]
    E1 & E2 & E3 --> S[Schedule technicians and bays<br/>CP-SAT, parts-ready times]
    S --> V{Z3 verification<br/>about 1,000 rules}
    V -- fails --> X[Plan refused,<br/>broken rule named]
    V -- passes --> M[Manager compares and approves]
    M --> R[Stock reserved at source dealers]
    R --> Q{Disruption?<br/>transfer delay, stock gone,<br/>technician absent}
    Q -- no --> Done[Day runs to plan]
    Q -- yes --> P[Replan: re-source, keep jobs<br/>where they were when possible]
    P --> V2{Z3 verification}
    V2 --> M2[Approve or dismiss the replan]
    M2 --> R
```

**Best trade-off.** For each source mix it computes *parts + transfer fees + ₹20 per urgency-weighted late minute*,
and finishing more cars today always ranks first. It screens a fixed 400 mixes with a quick schedule (about 10 ms
each, so the same data always gives the same shortlist), then runs a full solve on the best few and on each pure
policy. When the cheapest mix is genuinely best it says so, and the price slider shows the price at which a faster
mix would win.

---

## Configuration

Copy `.env.example` to `.env` and fill in what you need. Every setting is optional; `.env` is git-ignored.

| Variable | Purpose |
|---|---|
| `INSTANCE_CONNECTION_NAME`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_IP_TYPE` | Cloud SQL connection (Cloud SQL Python Connector, pg8000) |
| `DATABASE_URL` | Any SQLAlchemy URL instead, e.g. `postgresql+pg8000://user:pass@localhost/autoflow` |
| `AUTOFLOW_DATA` | `db`, `dataset` or `demo`. Default: `db` when a database is configured, else `dataset` |
| `AUTOFLOW_DAY` | Which dataset day to plan (default `0`) |
| `AUTOFLOW_RECOVERY_PERSISTENCE` | `0` keeps approvals and replans in memory only, even on the database (default `1`) |
| `LIVE_SIMULATOR_INTERVAL_SECONDS` | Interval for the live repair-order simulator (default `30`) |
| `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_BASE_URL` | Assistant model: `gemini` (free key at aistudio.google.com/apikey) or any OpenAI-compatible service |
| `ANTHROPIC_API_KEY` | Use Anthropic for the assistant instead |
| `ASSISTANT_MODEL` | Override the assistant's default model |
| `VITE_DEV_API_PROXY_TARGET` | Frontend only: where Vite proxies `/api` (default `http://127.0.0.1:8000`) |

Without an LLM key the assistant drives the same backend tools with a keyword router ("offline mode"). It covers
the suggested questions, but not free-form language, and the chat says so.

---

## Database setup (optional)

The app runs without a database. To use PostgreSQL (local or Cloud SQL):

```bash
# 1. Point .env at the database (see Configuration), then create the schema
cd backend && ../.venv/bin/alembic upgrade head && cd ..

# 2. Load the generated dataset (validate first, then import)
.venv/bin/python -m backend.app.db.ingestion.cli --dry-run
.venv/bin/python -m backend.app.db.ingestion.cli --execute

# 3. Check the connection
curl http://localhost:8000/health/db
```

If the app connects as a different database user from the one that ran the migrations, grant it access to the
recovery tables, or approvals will fail with a 503:

```sql
GRANT SELECT, INSERT, UPDATE ON recovery_approvals, recovery_replans TO <app_user>;
GRANT USAGE, SELECT ON SEQUENCE recovery_approvals_approval_id_seq, recovery_replans_replan_id_seq TO <app_user>;
```

---

## Tests and benchmarks

```bash
.venv/bin/python -m pytest tests -q        # 156 tests, about 8-10 minutes (database tests use SQLite)
cd frontend && npx tsc -b && npm run lint   # type-check and lint the React app
```

| Command | What it shows | Latest result |
|---|---|---|
| `.venv/bin/python -m bench.disruption_robustness 50 7 D1` | Random disruptions on an approved plan; each replan checked by the scheduler's validator and Z3 | 150 of 150 replans valid and verified across D1-D5 (`bench/disruption_results*.txt`) |
| `.venv/bin/python -m bench.quality` | First-come-first-served vs a priority greedy vs the solver at 5/30/60 s | `bench/quality_results.txt` |
| `.venv/bin/python -m bench.reliability` | Run-to-run stability of the scheduler | `bench/reliability_results.txt` |
| `.venv/bin/python -m bench.bench_scheduler` | Solve time for 10-200 synthetic orders | printed |

---

## API reference

The full interactive reference is at **http://localhost:8000/docs** while the API runs. The main endpoints:

| Method and path | Purpose |
|---|---|
| `GET /api/state` | Today's dealer-day: orders, technicians, bays, approved plan, pending replan |
| `POST /api/reset` | Reset the day; `{"dealer": "D2"}` switches dealer (saved plans are kept) |
| `POST /api/recovery/plan` | Generate the three recovery plans with KPIs, explanations and Z3 verification |
| `POST /api/recovery/approve` | Approve a plan (`{"policy": "balanced"}`) and reserve its stock |
| `GET /api/recovery/history` | Approved plans for this dealer-day |
| `POST /api/disruption` | Apply a disruption (`transfer_delay`, `part_unavailable`, `technician_absent`) and propose a replan |
| `POST /api/disruption/approve` / `dismiss` | Accept or reject the pending replan |
| `GET /api/network` | Every dealer's shortages against every other dealer's spare stock |
| `POST /api/assistant` | Ask the assistant (`{question, history}`); the reply lists the tool calls made |
| `GET /api/scenarios`, `POST /api/scenarios/{id}/run` | Scripted demo scenarios, re-checked independently |
| `GET /api/dashboard`, `/api/repair-orders`, `/api/inventory`, `/api/parts/search`, `/api/analytics/trends` | Read APIs over PostgreSQL |
| `POST /api/simulator/orders`, `/start`, `/pause`; `GET /api/simulator/status` | Live repair-order simulator (writes new orders to PostgreSQL) |

Read APIs return 422 with field details for bad parameters, 404 for unknown dealers, parts or orders, and 503
without connection details if the database is down.

---

## Project layout

```
backend/app/
  main.py            FastAPI app and routes
  orchestrator.py    recovery plan, schedule-aware sourcing, approval, disruptions, replanning
  shortage.py        A. shortage detection, severity, shared shortages
  parts.py           B. fitment and approved-interchange matching
  sourcing.py        C. fastest / cheapest / balanced sourcing with explanations
  scheduler.py       D. OR-Tools CP-SAT scheduling, validator, first-come-first-served baseline
  verify.py          Z3 verification of schedules and sourcing
  kpi.py             KPIs and before/after comparison
  assistant.py       tool-calling assistant (and offline keyword router)
  scenarios.py       scripted demo scenarios
  sources.py         data source selection: PostgreSQL, dataset CSVs or demo
  db/                SQLAlchemy models, repositories, CSV ingestion, recovery persistence
  api/, services/, schemas/, simulator/   read APIs and the live simulator
backend/alembic/     database migrations
frontend/src/        React app: pages/, components/, services/api.ts, types/
data/generated/      synthetic five-dealer dataset (CSVs); data/tools/ generator and loaders
bench/               robustness, quality and reliability benchmarks with saved results
tests/               pytest suite
demo/                demo recorder (record_react.mjs) and subtitles
deck/                pitch deck and its build scripts
demo.sh, run.sh      one-command start scripts
```

---

## Assumptions and limits

- **Synthetic data.** Five dealers and a central warehouse, generated and calibrated in `data/tools/`. Times are
  minutes from 08:00.
- **One dealer-day at a time.** Switch dealers with the picker or `POST /api/reset {"dealer": "D2"}`.
- **Simulated impact.** Before/after numbers compare the same day planned with and without AutoFlow. The baseline
  is our own naive rule (call dealers in order, first come first served), not measured real-world data.
- **Time-limited solving.** Full plans get 30 s and replans 5 s, so close calls can differ slightly between runs.
- **Simplified costs.** The transfer fee is flat per shipment, and lateness is priced at ₹20 per urgency-weighted
  minute (adjustable in the UI).
- **Persistence.** Approvals and replans are saved only when PostgreSQL is the data source. With the dataset
  CSVs they are in memory and reset when the API restarts.
- **Assistant.** It answers only from tool results. Offline mode understands the suggested questions, not free text.
