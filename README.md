# AutoFlowAI — ideation-round demo

Working vertical slice of the 15-day plan: shortage detection → compatible-part search → source ranking →
CP-SAT technician/bay scheduling → manager approval → disruption replanning, with baseline-vs-optimized KPIs.

## Run
```
./run.sh            # creates .venv, installs deps, serves http://localhost:8000
.venv/bin/python -m pytest tests/    # 6 tests
```

## Layout (maps to the 8 modules)
| File | Module |
|---|---|
| `backend/app/data.py` | synthetic data (swap for PostgreSQL repository later) |
| `backend/app/shortage.py` | A. shortage detection, severity, shared shortages, low stock |
| `backend/app/parts.py` | B. structured fitment + approved-interchange matching, network search |
| `backend/app/sourcing.py` | C. exact subset search; fastest / cheapest / balanced; explanations; rejection reasons |
| `backend/app/scheduler.py` | D. OR-Tools CP-SAT (skills, shifts, bay types, parts-ready, no overlap, lateness + stability objective), independent validator, FIFO baseline |
| `backend/app/orchestrator.py` | E/F. recovery plan, approval, 3 disruptions, diffing |
| `backend/app/kpi.py` | H. KPI calculations |
| `frontend/` | Control Tower, Repair Orders, Parts Intelligence, Recovery Center (plain HTML/JS, no build step) |

## Demo script
1. Control Tower: 3 blocked ROs, BP-100 shared shortage (critical), ALT-200 (high).
2. Recovery Center → Generate: compare fastest / lowest cost / best trade-off, Gantt, rejection reasons, baseline vs optimized.
3. Approve "balanced", then trigger each disruption; show "what changed" and approve the replan.

## Assumptions / limits (state these honestly)
- Synthetic data, one home dealership, one day, times in minutes from 08:00.
- Baseline is our own naive rule (see Recovery Center footnote); improvements are simulated, not real-world.
- Sourcing is exact over compatible offers; transfer fee is flat per shipment.
- Not built yet: LLM assistant, PostgreSQL, multi-day scheduling, historical analytics beyond the plan log.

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
