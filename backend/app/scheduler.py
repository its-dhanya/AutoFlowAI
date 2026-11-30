"""Module D: technician + bay scheduling with OR-Tools CP-SAT, plus an independent constraint validator
and a naive FIFO baseline.

Scaling design:
- Each job picks a technician and a bay as two separate choices sharing one start time, instead of one choice
  per (technician, bay) pair. That keeps the model at (techs + bays) options per job, not (techs x bays).
- Off-shift time is modelled as fixed blocked intervals on each technician, so one model covers any number
  of days, split shifts and absences.
- A previous schedule can be passed as `prev`: it is used both as a solver hint (warm start) and as a
  stability penalty, so replans move as few jobs as possible.
"""
import time
from ortools.sat.python import cp_model

HORIZON = 720  # minimum horizon; grows automatically for multi-day data
W = {1: 1, 2: 3, 3: 6}
DEFER_PENALTY = 1_000_000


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


def solve(ros, techs, bays, ready, prev=None, time_limit=10.0, workers=8):
    """Schedule jobs. Data spanning one day is solved as one model; multi-day data is solved day by day
    (rolling horizon): each day's jobs are optimised, and anything that cannot fit rolls over to the next day."""
    days = sorted({v // DAY for v in ready.values() if v is not None} |
                  {s // DAY for t in techs.values() for s, _ in shifts(t)})
    if len(days) <= 1:
        return _solve_window(ros, techs, bays, ready, prev, time_limit, workers)
    t0 = time.time()
    by = {r["id"]: r for r in ros}
    sched, pending, statuses = {}, [], []
    per_day = time_limit / len(days)
    for k, d in enumerate(days):
        last = k == len(days) - 1
        todays = pending + [r for r in ros if ready.get(r["id"]) is not None and ready[r["id"]] // DAY == d]
        win_techs = {tid: {**t, "shifts": [(a, b) for a, b in shifts(t) if a // DAY == d], "available_until": None}
                     for tid, t in techs.items()}
        res = _solve_window(todays, win_techs, bays, {r["id"]: max(ready[r["id"]], d * DAY) for r in todays},
                            prev, per_day, workers)
        statuses.append(res["status"])
        pending = []
        for i, v in res["schedule"].items():
            if v["deferred"] and not last:
                pending.append(by[i])
            else:
                sched[i] = v
    for r in ros:  # parts never arrive
        sched.setdefault(r["id"], {"deferred": True, "tech": None, "bay": None, "start": None, "end": None, "late": 0})
    st = "OPTIMAL" if all(x == "OPTIMAL" for x in statuses) else "FEASIBLE"
    return {"status": st, "optimal": st == "OPTIMAL", "schedule": sched, "solve_ms": int((time.time() - t0) * 1000),
            "objective": None, "bound": None, "days": len(days)}


def _solve_window(ros, techs, bays, ready, prev=None, time_limit=10.0, workers=8):
    """ready: {ro_id: minute parts are ready, or None if parts are unobtainable}.
    prev: previous schedule {ro: {tech, bay, start, deferred}} -> warm start + stability penalty."""
    t0 = time.time()
    H = _horizon(ros, techs, ready)
    m = cp_model.CpModel()
    S, D, L, X, Y, obj = {}, {}, {}, {}, {}, []
    hint = greedy(ros, techs, bays, ready)
    tech_iv = {t: [] for t in techs}
    bay_iv = {b: [] for b in bays}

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
        bl = eligible_bays(ro, bays) if r is not None else []
        if not tl or not bl:
            m.Add(D[i] == 1)
            tl, bl = [], []
        S[i] = m.NewIntVar(0, H, f"s_{i}")
        m.Add(S[i] == 0).OnlyEnforceIf(D[i])
        if r is not None:
            m.Add(S[i] >= r).OnlyEnforceIf(D[i].Not())
        X[i] = {}
        for tid in tl:
            x = m.NewBoolVar(f"x_{i}_{tid}")
            tech_iv[tid].append(m.NewOptionalFixedSizeIntervalVar(S[i], d, x, f"ti_{i}_{tid}"))
            X[i][tid] = x
        Y[i] = {}
        for bid in bl:
            y = m.NewBoolVar(f"y_{i}_{bid}")
            bay_iv[bid].append(m.NewOptionalFixedSizeIntervalVar(S[i], d, y, f"bi_{i}_{bid}"))
            Y[i][bid] = y
        m.AddExactlyOne(list(X[i].values()) + [D[i]])
        m.AddExactlyOne(list(Y[i].values()) + [D[i]])
        L[i] = m.NewIntVar(0, H, f"late_{i}")
        m.Add(L[i] >= S[i] + d - ro["promised"]).OnlyEnforceIf(D[i].Not())
        obj += [100 * W[ro["urgency"]] * L[i], DEFER_PENALTY * D[i], S[i]]

        p = (prev or {}).get(i)
        h = hint.get(i)
        if not (p and not p.get("deferred")) and h and not h["deferred"]:
            # no previous plan for this job: start the search from the greedy baseline's placement
            m.AddHint(S[i], h["start"]); m.AddHint(D[i], 0)
            for tid, x in X[i].items(): m.AddHint(x, int(tid == h["tech"]))
            for bid, y in Y[i].items(): m.AddHint(y, int(bid == h["bay"]))
        if p and not p.get("deferred"):
            # stability: penalise moving the job in time or to another technician / bay
            dv = m.NewIntVar(0, H, f"dv_{i}")
            m.AddAbsEquality(dv, S[i] - p["start"])
            obj.append(2 * dv)
            if p["tech"] in X[i]:
                obj.append(50 * (1 - X[i][p["tech"]]))
                m.AddHint(X[i][p["tech"]], 1)
            if p["bay"] in Y[i]:
                obj.append(50 * (1 - Y[i][p["bay"]]))
                m.AddHint(Y[i][p["bay"]], 1)
            m.AddHint(S[i], p["start"])
            m.AddHint(D[i], 0)

    for ivs in list(tech_iv.values()) + list(bay_iv.values()):
        if len(ivs) > 1:
            m.AddNoOverlap(ivs)
    m.Minimize(sum(obj))

    sv = cp_model.CpSolver()
    sv.parameters.max_time_in_seconds = time_limit
    sv.parameters.num_workers = workers
    sv.parameters.random_seed = 7
    st = sv.Solve(m)
    ok = st in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    sched = {}
    if ok:
        for ro in ros:
            i = ro["id"]
            if sv.Value(D[i]):
                sched[i] = {"deferred": True, "tech": None, "bay": None, "start": None, "end": None, "late": 0}
                continue
            tid = next(t for t, x in X[i].items() if sv.Value(x))
            bid = next(b for b, y in Y[i].items() if sv.Value(y))
            s = sv.Value(S[i])
            sched[i] = {"deferred": False, "tech": tid, "bay": bid, "start": s, "end": s + ro["duration"],
                        "late": max(0, s + ro["duration"] - ro["promised"])}
    return {"status": sv.StatusName(st), "optimal": st == cp_model.OPTIMAL, "schedule": sched,
            "solve_ms": int((time.time() - t0) * 1000), "objective": sv.ObjectiveValue() if ok else None,
            "bound": sv.BestObjectiveBound() if ok else None}


def greedy(ros, techs, bays, ready):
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
    for ro in sorted(ros, key=lambda r: (-r["urgency"], r["promised"], r["id"])):
        r, d, best = ready.get(ro["id"]), ro["duration"], None
        for tid in (eligible_techs(ro, techs) if r is not None else []):
            sh = shifts(techs[tid])
            for bid in eligible_bays(ro, bays):
                s = r
                for _ in range(50):  # alternate until tech shift, tech calendar and bay calendar agree
                    s0 = s
                    s = _earliest_fit(sh, s, d)
                    if s is None: break
                    s = free_from(busy_b[bid], free_from(busy_t[tid], s, d), d)
                    if s == s0: break
                if s is not None and _fits(sh, s, d) and (best is None or s < best[0]):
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
    return sched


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
