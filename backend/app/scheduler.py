"""Module D: technician + bay scheduling with OR-Tools CP-SAT, plus an independent constraint validator
and a naive FIFO baseline."""
import time
from ortools.sat.python import cp_model
from .data import DAY_END

HORIZON = 720
W = {1: 1, 2: 3, 3: 6}


def _tech_window(t):
    return t["start"], min(t["end"], t.get("available_until", t["end"]))


def eligible(ro, techs, bays):
    out = []
    for tid, t in techs.items():
        s, e = _tech_window(t)
        if ro["skill"] not in t["skills"] or e - s < ro["duration"]:
            continue
        for bid, b in bays.items():
            if b["type"] in ro["bay_types"]:
                out.append((tid, bid))
    return out


def solve(ros, techs, bays, ready, prev=None, time_limit=5.0):
    """ready: {ro_id: minute or None}. prev: previous schedule {ro: {tech,bay,start,...}} -> stability penalty."""
    t0 = time.time()
    m = cp_model.CpModel()
    pairs, S, D, L, obj = {}, {}, {}, {}, []
    tech_iv = {t: [] for t in techs}; bay_iv = {b: [] for b in bays}
    for ro in ros:
        i, d = ro["id"], ro["duration"]
        r = ready.get(i)
        S[i] = m.NewIntVar(0, HORIZON, f"s_{i}")
        D[i] = m.NewBoolVar(f"def_{i}")
        L[i] = m.NewIntVar(0, HORIZON, f"late_{i}")
        el = eligible(ro, techs, bays) if r is not None else []
        lits = []
        for tid, bid in el:
            p = m.NewBoolVar(f"p_{i}_{tid}_{bid}")
            ts, te = _tech_window(techs[tid])
            m.Add(S[i] >= max(ts, r)).OnlyEnforceIf(p)
            m.Add(S[i] + d <= te).OnlyEnforceIf(p)
            iv = m.NewOptionalIntervalVar(S[i], d, S[i] + d, p, f"iv_{i}_{tid}_{bid}")
            tech_iv[tid].append(iv); bay_iv[bid].append(iv)
            pairs[(i, tid, bid)] = p; lits.append(p)
        m.Add(sum(lits) + D[i] == 1)
        m.Add(S[i] == 0).OnlyEnforceIf(D[i])
        m.Add(L[i] >= S[i] + d - ro["promised"]).OnlyEnforceIf(D[i].Not())
        obj += [100 * W[ro["urgency"]] * L[i], 1000000 * D[i], S[i] + d]
        if prev and i in prev and not prev[i].get("deferred"):
            dv = m.NewIntVar(0, HORIZON, f"dv_{i}")
            m.AddAbsEquality(dv, S[i] - prev[i]["start"])
            same_t = sum(p for (j, tid, _), p in pairs.items() if j == i and tid == prev[i]["tech"])
            same_b = sum(p for (j, _, bid), p in pairs.items() if j == i and bid == prev[i]["bay"])
            obj += [2 * dv, 50 * (1 - same_t) if lits else 0, 50 * (1 - same_b) if lits else 0]
    for ivs in list(tech_iv.values()) + list(bay_iv.values()):
        m.AddNoOverlap(ivs)
    m.Minimize(sum(obj))
    sv = cp_model.CpSolver(); sv.parameters.max_time_in_seconds = time_limit
    sv.parameters.num_workers = 4; sv.parameters.random_seed = 7
    st = sv.Solve(m)
    ok = st in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    sched = {}
    if ok:
        for ro in ros:
            i = ro["id"]
            if sv.Value(D[i]):
                sched[i] = {"deferred": True, "tech": None, "bay": None, "start": None, "end": None, "late": 0}
                continue
            tid, bid = next((t, b) for (j, t, b), p in pairs.items() if j == i and sv.Value(p))
            s = sv.Value(S[i])
            sched[i] = {"deferred": False, "tech": tid, "bay": bid, "start": s, "end": s + ro["duration"],
                        "late": max(0, s + ro["duration"] - ro["promised"])}
    return {"status": sv.StatusName(st), "optimal": st == cp_model.OPTIMAL, "schedule": sched,
            "solve_ms": int((time.time() - t0) * 1000), "objective": sv.ObjectiveValue() if ok else None}


def fifo_baseline(ros, techs, bays, ready):
    """Naive baseline: jobs in RO-number order, each placed on the first tech/bay that finishes it earliest
    (append-only, no look-ahead, no priority)."""
    tf = {t: _tech_window(v)[0] for t, v in techs.items()}; bf = {b: 0 for b in bays}
    sched = {}
    for ro in sorted(ros, key=lambda r: r["id"]):
        r = ready.get(ro["id"]); best = None
        for tid, bid in (eligible(ro, techs, bays) if r is not None else []):
            s = max(r, tf[tid], bf[bid]); e = s + ro["duration"]
            if e <= _tech_window(techs[tid])[1] and (best is None or e < best[0]):
                best = (e, s, tid, bid)
        if best is None:
            sched[ro["id"]] = {"deferred": True, "tech": None, "bay": None, "start": None, "end": None, "late": 0}; continue
        e, s, tid, bid = best; tf[tid] = bf[bid] = e
        sched[ro["id"]] = {"deferred": False, "tech": tid, "bay": bid, "start": s, "end": e, "late": max(0, e - ro["promised"])}
    return sched


def validate(sched, ros, techs, bays, ready):
    """Independent check that does not trust the solver. Returns list of violations (empty = feasible)."""
    v, by = [], {r["id"]: r for r in ros}
    items = [(i, s) for i, s in sched.items() if not s["deferred"]]
    for i, s in items:
        ro, t = by[i], techs[s["tech"]]
        ts, te = _tech_window(t)
        if ro["skill"] not in t["skills"]: v.append(f"{i}: tech {s['tech']} lacks skill {ro['skill']}")
        if bays[s["bay"]]["type"] not in ro["bay_types"]: v.append(f"{i}: bay {s['bay']} wrong type")
        if s["start"] < ts or s["end"] > te: v.append(f"{i}: outside shift of {s['tech']}")
        if ready.get(i) is None or s["start"] < ready[i]: v.append(f"{i}: starts before parts ready")
    for key in ("tech", "bay"):
        for a in range(len(items)):
            for b in range(a + 1, len(items)):
                (i, x), (j, y) = items[a], items[b]
                if x[key] == y[key] and x["start"] < y["end"] and y["start"] < x["end"]:
                    v.append(f"{key} {x[key]} double-booked: {i} / {j}")
    return v
