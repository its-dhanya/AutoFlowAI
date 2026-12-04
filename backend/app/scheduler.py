"""Module D: technician + bay scheduling with OR-Tools CP-SAT, plus an independent constraint validator
and a naive FIFO baseline.

Scaling design:
- Each job picks a technician and a bay *type*. Bays of one type are interchangeable, so the model only
  limits how many jobs of each type run at once; concrete bays are assigned afterwards (_assign_bays).
- Off-shift time is modelled as fixed blocked intervals on each technician, so one model covers any number
  of days, split shifts and absences.
- Multi-day data is planned one day at a time; jobs that do not fit roll over to the next day.
- Two phases per day: first fit in as many jobs as possible, then minimise lateness with that many fixed.
- Search starts from the best of several greedy schedules, or from the approved plan on a replan
  (`prev`, which also adds a stability penalty so replans move as few jobs as possible).
- If the solver finds nothing in time, the greedy schedule is returned instead (status GREEDY_FALLBACK).
- deterministic=True gives identical output for identical input, at some cost in plan quality.
"""
import time
from ortools.sat.python import cp_model

HORIZON = 720  # minimum horizon; grows automatically for multi-day data
W = {1: 1, 2: 3, 3: 6}
DETERMINISTIC = False  # True: same input always gives the same plan (slightly worse plans at scale)
DET_PER_SECOND = 0.12
REDUNDANT_CAPACITY = True
LOOKAHEAD = True  # each day's solve also sees the next day's shifts
LIN_LEVEL = 1  # CP-SAT default; level 0 and 2 were within run-to-run noise in bench/_grid.py
MODE = "single"  # "single": one objective with a realistic deferral cost; "phased": maximise jobs, then lateness
DEFER_COST = 100 * 6 * 1440  # a deferred job ~ finishing a day late at the highest urgency weight
PHASE1_SHARE = 0.5  # phase 1 stops early when it proves its answer, leaving the rest to phase 2
MIN_PHASE_S = 0.3  # never give a solver phase less than this, even if the greedy start used up the budget  # deterministic work units per wall-clock second with interleaved search (measured)


def shifts(t):
    """Working windows of a technician, as [(start, end)], cut short by `available_until` (absence)."""
    base = t.get("shifts") or [(t["start"], t["end"])]
    cut = t.get("available_until")
    out = []
    for s, e in base:
        if cut is not None:
            e = min(e, cut)
        if e > s:
            out.append((s, e))
    return out


def _tech_window(t):
    """Overall first-start / last-end of a technician (kept for KPI code)."""
    sh = shifts(t)
    return (sh[0][0], sh[-1][1]) if sh else (t.get("start", 0), t.get("start", 0))


def _fits(sh, s, d):
    return any(a <= s and s + d <= b for a, b in sh)


def _earliest_fit(sh, earliest, d):
    for a, b in sh:
        s = max(a, earliest)
        if s + d <= b:
            return s
    return None


def eligible_techs(ro, techs):
    return [tid for tid, t in techs.items()
            if ro["skill"] in t["skills"] and any(b - a >= ro["duration"] for a, b in shifts(t))]


def eligible_bays(ro, bays):
    return [bid for bid, b in bays.items() if b["type"] in ro["bay_types"]]


def eligible(ro, techs, bays):
    """(tech, bay) pairs that could do this job. Used by the baseline."""
    return [(t, b) for t in eligible_techs(ro, techs) for b in eligible_bays(ro, bays)]


def _horizon(ros, techs, ready):
    h = max([HORIZON] + [r["promised"] for r in ros] + [e for t in techs.values() for _, e in shifts(t)])
    h = max([h] + [v + 1 for v in ready.values() if v is not None])
    return h


DAY = 1440


def _solve_core(ros, techs, bays, ready, prev=None, time_limit=5.0, workers=8, deterministic=None, seed=7):
    """One optimisation run with a given random seed. Schedule jobs. Data spanning one day is solved as one model; multi-day data is solved day by day
    (rolling horizon): each day's jobs are optimised, and anything that cannot fit rolls over to the next day."""
    days = sorted({v // DAY for v in ready.values() if v is not None} |
                  {s // DAY for t in techs.values() for s, _ in shifts(t)})
    if len(days) <= 1:
        return _solve_window(ros, techs, bays, ready, prev, time_limit, workers, deterministic, seed=seed)
    t0 = time.time()
    by = {r["id"]: r for r in ros}
    sched, pending, statuses = {}, [], []
    det = DETERMINISTIC if deterministic is None else deterministic

    def day_techs(d, ahead=False):
        keep = (d, d + 1) if ahead else (d,)
        return {tid: {**t, "shifts": [(a, b) for a, b in shifts(t) if a // DAY in keep], "available_until": None}
                for tid, t in techs.items()}

    def day_jobs(d):
        return [r for r in ros if ready.get(r["id"]) is not None and ready[r["id"]] // DAY == d]

    # Spend the time where it matters: a quick greedy pass rates how hard each day is, and each day gets a
    # share of the budget in proportion (with a floor). In clock mode, time a day does not use carries forward.
    hard = []
    for d in days:
        js = day_jobs(d)
        g = greedy(js, day_techs(d), bays, {r["id"]: max(ready[r["id"]], d * DAY) for r in js})
        dfr, wl = _greedy_score(g, js) if js else (0, 0)
        hard.append(1 + wl + dfr * 2000)
    weight = [0.25 / len(days) + 0.75 * h / sum(hard) for h in hard]
    carried = {}  # jobs from yesterday's window that spill into today: placement already fixed
    for k, d in enumerate(days):
        last = k == len(days) - 1
        todays = pending + [by[i] for i in carried] + day_jobs(d)
        budget = time_limit * weight[k] if det else \
            max(MIN_PHASE_S * 2, (time_limit - (time.time() - t0)) * weight[k] / sum(weight[k:]))
        # Look-ahead: today's solve also sees tomorrow's shifts, so a job that cannot fit today is placed
        # early tomorrow at its true lateness cost, instead of being deferred blind.
        res = _solve_window(todays, day_techs(d, ahead=LOOKAHEAD and not last), bays,
                            {r["id"]: max(ready[r["id"]], d * DAY) for r in todays},
                            prev, budget, workers, deterministic, fixed=carried, seed=seed)
        statuses.append(res["status"])
        pending, nxt = [], {}
        for i, v in res["schedule"].items():
            if v["deferred"] and not last:
                pending.append(by[i])
            elif not last and not v["deferred"] and i not in carried and v["start"] >= (d + 1) * DAY:
                nxt[i] = {"tech": v["tech"], "bay_type": bays[v["bay"]]["type"], "start": v["start"]}
            else:
                sched[i] = v
        carried = nxt
    for r in ros:  # parts never arrive
        sched.setdefault(r["id"], {"deferred": True, "tech": None, "bay": None, "start": None, "end": None, "late": 0})
    st = "OPTIMAL" if all(x == "OPTIMAL" for x in statuses) else "FEASIBLE"
    return {"status": st, "optimal": st == "OPTIMAL", "schedule": sched, "solve_ms": int((time.time() - t0) * 1000),
            "objective": None, "bound": None, "days": len(days)}


# Portfolio of seeds: measured and rejected (bench/reliability_results.txt). Best-of-3 sequential (5 s each) and
# 3 parallel seeds sharing the 8 cores were both worse than one 15 s run: CP-SAT's 8 workers already race
# different strategies, so extra seeds only take time from it. Kept switchable for future experiments.
PORTFOLIO = 1             # independent full solves with different seeds; the best plan is kept (1 = off)
PORTFOLIO_PARALLEL = False  # run the seeds at the same time (workers split) instead of one after another
MIN_PORTFOLIO_S = 8.0     # shorter budgets (quick replans) run once: splitting them would starve every run
SEEDS = (7, 8, 9, 10, 11)
FLOOR_TRIES = 4           # the safety-net greedy plan uses only the 4 fixed orderings (~0.35 s on 250 orders, vs 1.8 s
                          # for 20): it exists to catch a starved solve, and every second it takes comes out of the search


def annotate_deferrals(sched, ros, techs, bays, ready):
    """Say *why* each job is not on this plan. Most are not failures: a job that is ready and doable but does not
    fit before the planning horizon closes simply carries over to the next working period, as in a real workshop."""
    by = {r["id"]: r for r in ros}
    days = len({s // DAY for t in techs.values() for s, _ in shifts(t)})
    carry = "Carried to tomorrow" if days <= 1 else "Carried to next week" if days >= 5 else "Carried to next working day"
    for i, v in sched.items():
        if not v.get("deferred") or i not in by:
            continue
        if ready.get(i) is None:
            v["reason"], v["label"] = "waiting_parts", "Waiting on parts"
        elif not eligible_techs(by[i], techs) or not eligible_bays(by[i], bays):
            v["reason"], v["label"] = "no_qualified", "No qualified technician or bay"
        else:
            v["reason"], v["label"] = "carried_over", carry
    return sched


def plan_cost(sched, ros):
    """The scheduler's own objective on a finished plan: deferrals at DEFER_COST each plus weighted lateness."""
    by = {r["id"]: r for r in ros}
    dfr = sum(1 for v in sched.values() if v["deferred"])
    wl = sum(W[by[k]["urgency"]] * v["late"] for k, v in sched.items() if not v["deferred"])
    return dfr * DEFER_COST + wl


def _greedy_plan(ros, techs, bays, ready, tries=20):
    by = {r["id"]: r for r in ros}
    out = {}
    for k, h in best_greedy(ros, techs, bays, ready, tries=tries).items():
        if h["deferred"]:
            out[k] = {"deferred": True, "tech": None, "bay": None, "start": None, "end": None, "late": 0}
        else:
            e = h["start"] + by[k]["duration"]
            out[k] = {"deferred": False, "tech": h["tech"], "bay": h["bay"], "start": h["start"], "end": e,
                      "late": max(0, e - by[k]["promised"])}
    return out


def solve(ros, techs, bays, ready, prev=None, time_limit=5.0, workers=8, deterministic=None):
    """Best plan we can find in `time_limit` seconds.

    On top of one CP-SAT run (_solve_core):
      1. Floor: a full plan is never worse than the multi-start greedy plan; if the search ends up behind it
         (e.g. a day timed out on a starved budget), the greedy plan is returned instead.
      2. Portfolio (off by default, see PORTFOLIO): several seeded runs, cheapest plan kept.
    """
    t0 = time.time()
    det = DETERMINISTIC if deterministic is None else deterministic
    k = PORTFOLIO if (not det and prev is None and time_limit >= MIN_PORTFOLIO_S) else 1
    floor = not det and prev is None
    # The greedy floor is built first and its time comes out of the budget (it takes ~1.8 s on a 250-order week;
    # built afterwards it made every plan overrun its time limit by that much).
    g = _greedy_plan(ros, techs, bays, ready, tries=FLOOR_TRIES) if floor else None
    t1 = time.time()   # the remaining budget below is measured from here
    time_limit = max(MIN_PHASE_S * 2, time_limit - (t1 - t0))
    repair = REPAIR and not det and prev is None and time_limit * REPAIR_SHARE >= REPAIR_MIN_S
    core_limit = time_limit * (1 - REPAIR_SHARE) if repair else time_limit
    if k <= 1:
        res = _solve_core(ros, techs, bays, ready, prev, core_limit, workers, deterministic)
    else:
        share = time_limit / k
        if PORTFOLIO_PARALLEL:
            from concurrent.futures import ThreadPoolExecutor
            w = max(2, workers // k)
            with ThreadPoolExecutor(k) as ex:
                futs = [ex.submit(_solve_core, ros, techs, bays, ready, prev, time_limit * 0.9, w, deterministic, SEEDS[j])
                        for j in range(k)]
                runs = [f.result() for f in futs]
        else:
            runs = []
            for j in range(k):
                left = time_limit - (time.time() - t1)
                runs.append(_solve_core(ros, techs, bays, ready, prev, max(MIN_PHASE_S * 2, min(share, left / (k - j))),
                                        workers, deterministic, SEEDS[j]))
        res = min(runs, key=lambda r: plan_cost(r["schedule"], ros))
        res["portfolio"] = [plan_cost(r["schedule"], ros) for r in runs]
    # Greedy floor. Not for replans (prev given): their objective also rewards keeping jobs where they were,
    # which plan_cost does not see, so swapping in a greedy plan could reshuffle the whole floor after one delay.
    if floor:
        if plan_cost(g, ros) < plan_cost(res["schedule"], ros):
            res = {**res, "status": "GREEDY_FALLBACK", "optimal": False, "schedule": g}
        left = time_limit - (time.time() - t1)
        if repair and left >= REPAIR_MIN_S and not res.get("optimal"):
            before = plan_cost(res["schedule"], ros)
            sched, n = _repair(ros, techs, bays, ready, res["schedule"], left, workers)
            res = {**res, "schedule": sched, "repair": {"cost_before": before, "cost_after": plan_cost(sched, ros),
                                                        "improvements": n}}
    annotate_deferrals(res["schedule"], ros, techs, bays, ready)
    res["solve_ms"] = int((time.time() - t0) * 1000)
    return res


# Repair pass (large-neighbourhood search). The rolling horizon decides one day at a time, so the last day often
# ends with deferred jobs while the technicians who could do them are busy with work someone else could take, or
# with work that could have been done the day before. Repair frees a small neighbourhood around a deferred (or very
# late) job - the technicians who could do it, plus a few others, over a time window - re-optimises just that piece
# with everything else pinned, and keeps the result only if the whole plan got cheaper. Every step is a full,
# valid plan, so stopping at any moment is safe.
REPAIR = False        # measured and rejected at 15 s (bench/reliability_results.txt): the time it takes from the
                      # rolling solve costs more than it wins back. Kept switchable.
REPAIR_SHARE = 0.4    # share of the budget held back from the rolling solve for repair
REPAIR_MIN_S = 1.0    # below this there is no time for a useful neighbourhood
REPAIR_STEP_S = 1.0   # time per neighbourhood solve
REPAIR_EXTRA_TECHS = 3
REPAIR_WIDE = 0.5     # share of neighbourhoods that are "wide" (all technicians, short window) vs "deep"


def _repair(ros, techs, bays, ready, sched, budget, workers=8, seed=5):
    import random
    t0 = time.time()
    rnd = random.Random(seed)
    by = {r["id"]: r for r in ros}
    bay_type = {b: v["type"] for b, v in bays.items()}
    cur, cost, wins = dict(sched), plan_cost(sched, ros), 0
    H = _horizon(ros, techs, ready)
    while time.time() - t0 < budget - 0.2:
        targets = [i for i, v in cur.items() if v["deferred"] and ready.get(i) is not None and eligible_techs(by[i], techs)]
        late = sorted((W[by[i]["urgency"]] * v["late"], i) for i, v in cur.items() if not v["deferred"] and v["late"] > 0)
        if targets and (not late or rnd.random() < 0.8):
            j = rnd.choice(targets)
        elif late:
            j = rnd.choice(late[-5:])[1]   # one of the five costliest late jobs
        else:
            break
        ro = by[j]
        at = ready[j] if cur[j]["deferred"] else cur[j]["start"]
        if rnd.random() < REPAIR_WIDE:
            # wide: every technician over a short window, so work can move off the skilled technicians
            hub = set(techs)
            lo = max(0, at - rnd.choice((DAY // 4, DAY // 2)))
            hi = min(H, at + DAY // 2)
        else:
            # deep: the technicians who could do it (plus a few) over a long window, so work can move a day earlier
            hub = set(eligible_techs(ro, techs))
            others = [t for t in techs if t not in hub]
            hub |= set(rnd.sample(others, min(REPAIR_EXTRA_TECHS, len(others))))
            lo = max(0, at - rnd.choice((0, DAY // 2, DAY)))
            hi = min(H, lo + 2 * DAY)
        free = {i for i, v in cur.items() if v["deferred"] or (v["tech"] in hub and v["end"] > lo and v["start"] < hi)}
        fixed = {i: {"tech": v["tech"], "bay_type": bay_type[v["bay"]], "start": v["start"]}
                 for i, v in cur.items() if i not in free and not v["deferred"]}
        # jobs not in the neighbourhood that are deferred stay free too (they are candidates for any gap)
        hint = {i: ({"deferred": True} if v["deferred"] else
                    {"deferred": False, "start": v["start"], "tech": v["tech"], "bay": v["bay"]}) for i, v in cur.items()}
        step = min(REPAIR_STEP_S, budget - (time.time() - t0) - 0.1)
        if step < MIN_PHASE_S:
            break
        res = _solve_window(ros, techs, bays, ready, None, step, workers, False, fixed=fixed,
                            seed=rnd.randrange(1 << 20), hint=hint)
        if res["status"] in ("OPTIMAL", "FEASIBLE"):
            c = plan_cost(res["schedule"], ros)
            if c < cost:
                cur, cost, wins = res["schedule"], c, wins + 1
    return cur, wins



def _solve_window(ros, techs, bays, ready, prev=None, time_limit=5.0, workers=8, deterministic=None, fixed=None, seed=7,
                  hint=None):
    """ready: {ro_id: minute parts are ready, or None if parts are unobtainable}.
    prev: previous schedule {ro: {tech, bay, start, deferred}} -> warm start + stability penalty.
    hint: starting plan {ro: {deferred, start, tech, bay}}; default is the multi-start greedy plan."""
    t0 = time.time()
    H = _horizon(ros, techs, ready)
    m = cp_model.CpModel()
    S, D, L, X, Y, obj = {}, {}, {}, {}, {}, []
    hint = hint if hint is not None else best_greedy(ros, techs, bays, ready)
    tech_iv = {t: [] for t in techs}
    # Bays of the same type are interchangeable, so the model only picks a bay *type* per job and limits how
    # many jobs of each type run at once. Concrete bays are assigned afterwards (always possible for intervals),
    # which removes the symmetric "Lift 1 vs Lift 2" choices that slow the search.
    cap = {}
    for b in bays.values():
        cap[b["type"]] = cap.get(b["type"], 0) + 1
    type_iv = {ty: [] for ty in cap}
    bay_type = {bid: b["type"] for bid, b in bays.items()}

    # Off-shift time is blocked on every technician, including after the last shift (up to H + longest job,
    # so no job can start near the horizon and run past the end of the final shift).
    end = H + max([r["duration"] for r in ros] + [1])
    for tid, t in techs.items():
        cur = 0
        for a, b in shifts(t) + [(end, end)]:
            if a > cur:
                tech_iv[tid].append(m.NewFixedSizeIntervalVar(cur, a - cur, f"off_{tid}_{cur}"))
            cur = max(cur, b)

    for ro in ros:
        i, d, r = ro["id"], ro["duration"], ready.get(ro["id"])
        D[i] = m.NewBoolVar(f"def_{i}")
        tl = eligible_techs(ro, techs) if r is not None else []
        bl = [ty for ty in ro["bay_types"] if ty in cap] if r is not None else []
        fx = (fixed or {}).get(i)
        if fx:  # placed by the previous day's look-ahead: keep it exactly where it is
            tl, bl, r = [fx["tech"]], [fx["bay_type"]], fx["start"]
        if not tl or not bl:
            m.Add(D[i] == 1)
            tl, bl = [], []
        # Tight start window: never before the parts are ready, never so late the job cannot finish.
        lo = r if r is not None else 0
        S[i] = m.NewIntVar(lo, lo if fx else max(lo, H - d), f"s_{i}")
        if fx:
            m.Add(D[i] == 0)
        m.Add(S[i] == lo).OnlyEnforceIf(D[i])
        X[i] = {}
        for tid in tl:
            x = m.NewBoolVar(f"x_{i}_{tid}")
            tech_iv[tid].append(m.NewOptionalFixedSizeIntervalVar(S[i], d, x, f"ti_{i}_{tid}"))
            X[i][tid] = x
        Y[i] = {}
        for ty in bl:
            y = m.NewBoolVar(f"y_{i}_{ty}")
            type_iv[ty].append(m.NewOptionalFixedSizeIntervalVar(S[i], d, y, f"bi_{i}_{ty}"))
            Y[i][ty] = y
        m.AddExactlyOne(list(X[i].values()) + [D[i]])
        m.AddExactlyOne(list(Y[i].values()) + [D[i]])
        L[i] = m.NewIntVar(0, H, f"late_{i}")
        # Exact lateness = max(0, finish - promised); exact definitions propagate better than a one-sided bound.
        # For a deferred job S is pinned to its ready time, so its value is a constant and does not steer the search.
        m.AddMaxEquality(L[i], [0, S[i] + d - ro["promised"]])
        obj += [100 * W[ro["urgency"]] * L[i], S[i]]

        p = (prev or {}).get(i)
        h = hint.get(i)
        if not (p and not p.get("deferred")) and h and h["deferred"]:
            m.AddHint(D[i], 1); m.AddHint(S[i], lo)   # a deferred job's start is pinned to lo; 0 made the hint infeasible
            for x in X[i].values(): m.AddHint(x, 0)
            for y in Y[i].values(): m.AddHint(y, 0)
        if not (p and not p.get("deferred")) and h and not h["deferred"]:
            # no previous plan for this job: start the search from the greedy baseline's placement
            m.AddHint(S[i], h["start"]); m.AddHint(D[i], 0)
            for tid, x in X[i].items(): m.AddHint(x, int(tid == h["tech"]))
            for ty, y in Y[i].items(): m.AddHint(y, int(ty == bay_type[h["bay"]]))
        if p and not p.get("deferred"):
            # stability: penalise moving the job in time or to another technician / bay
            dv = m.NewIntVar(0, H, f"dv_{i}")
            m.AddAbsEquality(dv, S[i] - p["start"])
            obj.append(2 * dv)
            if p["tech"] in X[i]:
                obj.append(50 * (1 - X[i][p["tech"]]))
                m.AddHint(X[i][p["tech"]], 1)
            pty = bay_type.get(p["bay"])
            if pty in Y[i]:
                obj.append(50 * (1 - Y[i][pty]))
                m.AddHint(Y[i][pty], 1)
            m.AddHint(S[i], p["start"])
            m.AddHint(D[i], 0)

    for ivs in tech_iv.values():
        if len(ivs) > 1:
            m.AddNoOverlap(ivs)
    if REDUNDANT_CAPACITY and techs:
        # Redundant global view: at any moment, jobs running <= technicians on shift. Implied by the
        # per-technician rules, but stating it lets the solver prune bad schedules much earlier.
        pts = sorted({0, end} | {x for t in techs.values() for ab in shifts(t) for x in ab if x < end})
        top = len(techs)
        fixed, dem = [], []
        for a_, b_ in zip(pts, pts[1:]):
            on = sum(1 for t in techs.values() if any(sa <= a_ and b_ <= sb for sa, sb in shifts(t)))
            if top - on > 0:
                fixed.append(m.NewFixedSizeIntervalVar(a_, b_ - a_, f"cap_{a_}")); dem.append(top - on)
        jobs = [m.NewOptionalFixedSizeIntervalVar(S[r["id"]], r["duration"], D[r["id"]].Not(), f"all_{r['id']}")
                for r in ros if X[r["id"]]]
        m.AddCumulative(fixed + jobs, dem + [1] * len(jobs), top)
    for ty, ivs in type_iv.items():
        if len(ivs) > cap[ty]:
            m.AddCumulative(ivs, [1] * len(ivs), cap[ty])
    def run(budget):
        sv = cp_model.CpSolver()
        sv.parameters.max_time_in_seconds = max(MIN_PHASE_S, budget)
        sv.parameters.num_workers = workers
        sv.parameters.random_seed = seed
        sv.parameters.linearization_level = LIN_LEVEL
        if DETERMINISTIC if deterministic is None else deterministic:
            # Same input -> same plan: workers take turns on a fixed work budget instead of racing the clock.
            # The wall-clock limit above stays as a safety cap.
            sv.parameters.interleave_search = True
            sv.parameters.max_time_in_seconds = 30.0  # safety net only; the work budget is the real limit
            sv.parameters.max_deterministic_time = max(0.05, budget * DET_PER_SECOND)
        return sv, sv.Solve(m)

    def rehint(sv):
        m.ClearHints()
        for i in S:
            m.AddHint(S[i], sv.Value(S[i])); m.AddHint(D[i], sv.Value(D[i]))
            for x in X[i].values(): m.AddHint(x, sv.Value(x))
            for y in Y[i].values(): m.AddHint(y, sv.Value(y))

    # Phase 1: fit in as many jobs as possible. Phase 2: keep that many and minimise lateness and disruption.
    # Lexicographic phases search far better than one objective with a huge deferral penalty.
    dsum = sum(D.values())
    if MODE == "single":
        # One objective: a deferral costs what it really costs - the job finishing about a day late at the
        # highest urgency weight - so the search can trade it off against lateness from the greedy start.
        m.Minimize(sum(obj) + DEFER_COST * dsum)
        sv, st = run(time_limit - (0 if (DETERMINISTIC if deterministic is None else deterministic) else time.time() - t0))
        return _extract(sv, st, ros, X, Y, S, D, bays, prev, hint, t0)
    m.Minimize(dsum)
    sv, st = run(time_limit * PHASE1_SHARE - (0 if (DETERMINISTIC if deterministic is None else deterministic) else time.time() - t0))
    phase1_optimal = st == cp_model.OPTIMAL
    if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        m.Add(dsum <= int(sv.Value(dsum)))
        rehint(sv)
        m.ClearObjective()
        m.Minimize(sum(obj))
        det = DETERMINISTIC if deterministic is None else deterministic
        sv2, st2 = run(time_limit * (1 - PHASE1_SHARE) if det else time_limit - (time.time() - t0))
        if st2 in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            sv, st = sv2, (st2 if phase1_optimal or st2 != cp_model.OPTIMAL else cp_model.FEASIBLE)
    return _extract(sv, st, ros, X, Y, S, D, bays, prev, hint, t0)

def _extract(sv, st, ros, X, Y, S, D, bays, prev, hint, t0):
    ok = st in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    sched = {}
    if not ok:
        # The solver found nothing in time: fall back to the greedy schedule, which is always valid,
        # instead of deferring every job.
        by = {r["id"]: r for r in ros}
        for i, h in hint.items():
            if h["deferred"]:
                sched[i] = {"deferred": True, "tech": None, "bay": None, "start": None, "end": None, "late": 0}
            else:
                e = h["start"] + by[i]["duration"]
                sched[i] = {"deferred": False, "tech": h["tech"], "bay": h["bay"], "start": h["start"], "end": e,
                            "late": max(0, e - by[i]["promised"])}
        return {"status": "GREEDY_FALLBACK", "optimal": False, "schedule": sched,
                "solve_ms": int((time.time() - t0) * 1000), "objective": None, "bound": None}
    if ok:
        for ro in ros:
            i = ro["id"]
            if sv.Value(D[i]):
                sched[i] = {"deferred": True, "tech": None, "bay": None, "start": None, "end": None, "late": 0}
                continue
            tid = next(t for t, x in X[i].items() if sv.Value(x))
            ty = next(t for t, y in Y[i].items() if sv.Value(y))
            s = sv.Value(S[i])
            sched[i] = {"deferred": False, "tech": tid, "bay": None, "bay_type": ty, "start": s,
                        "end": s + ro["duration"], "late": max(0, s + ro["duration"] - ro["promised"])}
        _assign_bays(sched, bays, prev)
    return {"status": sv.StatusName(st), "optimal": st == cp_model.OPTIMAL, "schedule": sched,
            "solve_ms": int((time.time() - t0) * 1000), "objective": sv.ObjectiveValue() if ok else None,
            "bound": sv.BestObjectiveBound() if ok else None}


def _assign_bays(sched, bays, prev=None):
    """Give each scheduled job a concrete bay of its chosen type. Jobs are taken in start order and get their
    previous bay when it is free (stability), otherwise the lowest-numbered free bay. Because the solver kept
    at most `count` jobs of a type running at once, a free bay always exists."""
    free = {}
    for bid, b in sorted(bays.items()):
        free.setdefault(b["type"], {})[bid] = 0
    for i, v in sorted(((i, v) for i, v in sched.items() if not v["deferred"]), key=lambda x: (x[1]["start"], x[0])):
        pool = free[v.pop("bay_type")]
        want = ((prev or {}).get(i) or {}).get("bay")
        bid = want if want in pool and pool[want] <= v["start"] else \
            next(b for b, t in pool.items() if t <= v["start"])
        pool[bid] = v["end"]
        v["bay"] = bid


def _greedy_score(g, ros):
    by = {r["id"]: r for r in ros}
    dfr = sum(1 for v in g.values() if v["deferred"])
    wl = sum(W[by[k]["urgency"]] * max(0, v["start"] + by[k]["duration"] - by[k]["promised"])
             for k, v in g.items() if not v["deferred"])
    return dfr, wl


def best_greedy(ros, techs, bays, ready, tries=20, seed=11):
    """Multi-start greedy: try several job orders (urgency, slack, long-jobs-first, plus seeded random
    perturbations of slack) and keep the best by (deferred jobs, weighted lateness). Deterministic for a seed."""
    import random
    rnd = random.Random(seed)
    slack = {r["id"]: r["promised"] - (ready.get(r["id"]) or 0) - r["duration"] for r in ros}
    orders = [lambda r: (-r["urgency"], r["promised"], r["id"]),
              lambda r: (slack[r["id"]], r["id"]),
              lambda r: (-r["duration"], slack[r["id"]], r["id"]),
              lambda r: (slack[r["id"]] / W[r["urgency"]], r["id"])]
    best, k = None, 0
    while k < max(tries, len(orders)):
        if k < len(orders):
            key = orders[k]
        else:
            noise = {r["id"]: rnd.uniform(-1, 1) * (60 + r["duration"]) for r in ros}
            key = (lambda nz: (lambda r: (slack[r["id"]] + nz[r["id"]]) / W[r["urgency"]]))(noise)
        g = greedy(ros, techs, bays, ready, key)
        sc = _greedy_score(g, ros)
        if best is None or sc < best[0]:
            best = (sc, g)
        k += 1
    return best[1]


def greedy(ros, techs, bays, ready, key=None):
    """Priority-aware greedy schedule used as the solver's starting point: most urgent and earliest-promised
    jobs first, each placed where it finishes earliest, filling gaps in technician and bay calendars."""
    busy_t = {t: [] for t in techs}
    busy_b = {b: [] for b in bays}

    def free_from(busy, s, d):  # earliest start >= s that does not overlap any (a, b) in busy
        for a, b in sorted(busy):
            if s + d <= a: break
            if s < b: s = b
        return s

    out = {}
    for ro in sorted(ros, key=key or (lambda r: (-r["urgency"], r["promised"], r["id"]))):
        r, d, best = ready.get(ro["id"]), ro["duration"], None
        for tid in (eligible_techs(ro, techs) if r is not None else []):
            sh = shifts(techs[tid])
            for bid in eligible_bays(ro, bays):
                s = r
                agreed = False
                for _ in range(50):  # alternate until tech shift, tech calendar and bay calendar agree
                    s0 = s
                    s = _earliest_fit(sh, s, d)
                    if s is None: break
                    s = free_from(busy_b[bid], free_from(busy_t[tid], s, d), d)
                    if s == s0:
                        agreed = True
                        break
                # Only a start all three calendars agree on is safe: if the loop ran out first, the last
                # candidate may still overlap a technician booking.
                if agreed and _fits(sh, s, d) and (best is None or s < best[0]):
                    best = (s, tid, bid)
        if best is None:
            out[ro["id"]] = {"deferred": True}
            continue
        s, tid, bid = best
        busy_t[tid].append((s, s + d)); busy_b[bid].append((s, s + d))
        out[ro["id"]] = {"deferred": False, "start": s, "tech": tid, "bay": bid}
    return out


def fifo_baseline(ros, techs, bays, ready):
    """Naive baseline: jobs in RO-number order, each placed on the first tech/bay that finishes it earliest
    (append-only, no look-ahead, no priority)."""
    tf = {t: 0 for t in techs}
    bf = {b: 0 for b in bays}
    sched = {}
    for ro in sorted(ros, key=lambda r: r["id"]):
        r, d, best = ready.get(ro["id"]), ro["duration"], None
        for tid, bid in (eligible(ro, techs, bays) if r is not None else []):
            s = _earliest_fit(shifts(techs[tid]), max(r, tf[tid], bf[bid]), d)
            if s is not None and (best is None or s + d < best[0]):
                best = (s + d, s, tid, bid)
        if best is None:
            sched[ro["id"]] = {"deferred": True, "tech": None, "bay": None, "start": None, "end": None, "late": 0}
            continue
        e, s, tid, bid = best
        tf[tid] = bf[bid] = e
        sched[ro["id"]] = {"deferred": False, "tech": tid, "bay": bid, "start": s, "end": e,
                           "late": max(0, e - ro["promised"])}
    return annotate_deferrals(sched, ros, techs, bays, ready)


def validate(sched, ros, techs, bays, ready):
    """Independent check that does not trust the solver. Returns list of violations (empty = feasible)."""
    v, by = [], {r["id"]: r for r in ros}
    items = [(i, s) for i, s in sched.items() if not s["deferred"]]
    for i, s in items:
        ro, t = by[i], techs[s["tech"]]
        if ro["skill"] not in t["skills"]: v.append(f"{i}: tech {s['tech']} lacks skill {ro['skill']}")
        if bays[s["bay"]]["type"] not in ro["bay_types"]: v.append(f"{i}: bay {s['bay']} wrong type")
        if s["end"] - s["start"] != ro["duration"]: v.append(f"{i}: wrong duration")
        if not _fits(shifts(t), s["start"], ro["duration"]): v.append(f"{i}: outside shift of {s['tech']}")
        if ready.get(i) is None or s["start"] < ready[i]: v.append(f"{i}: starts before parts ready")
    for key in ("tech", "bay"):
        groups = {}
        for i, s in items:
            groups.setdefault(s[key], []).append((s["start"], s["end"], i))
        for res, lst in groups.items():
            lst.sort()
            for (s1, e1, a), (s2, e2, b) in zip(lst, lst[1:]):
                if s2 < e1:
                    v.append(f"{key} {res} double-booked: {a} / {b}")
    return v
