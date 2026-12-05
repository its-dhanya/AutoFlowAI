"""Formal verification of plans with Microsoft Z3 (an SMT solver).

The optimiser (OR-Tools CP-SAT) *finds* a plan; this module independently *proves* it is legal, using a different
engine and a different encoding. Nothing here is trusted from the optimiser: every rule is restated as a logical
formula over the plan's decisions, and Z3 either proves they all hold or names the rules that cannot.

Three checks:
  1. Schedule rules   skill match, bay type, duration, inside the technician's shift, parts ready, and no technician
                      or bay double-booked. Each rule instance is a named assertion; if Z3 answers UNSAT its unsat core
                      lists exactly which rule instances fail (a counter-example, not just "invalid").
  2. Sourcing rules   stock really exists at the source dealer, every part fits the vehicle, substitutions are
                      OEM-approved, the units cover the shortage, ETAs match the transfer table, and no job is
                      scheduled before its part arrives.
  3. Deferral audit   for each job the plan leaves out, Z3 searches for a free slot (technician, bay, start time)
                      that fits WITHOUT moving anything else. UNSAT = the deferral is justified; SAT = the plan is
                      provably improvable and Z3 hands back the slot.
"""
import threading
import time
import z3
from .data import TRANSFER
from .parts import avail, fits, interchange_status
from .scheduler import shifts

# Z3's Python API shares one global context, which is not thread-safe, and recovery() solves the three sourcing
# policies in parallel threads. Verification is fast (ms on the demo, ~1.5 s on a 250-order week), so serialise it.
_LOCK = threading.RLock()
MAX_AUDIT = 60   # deferred jobs audited per plan (each is a small SMT query)


def _engine():
    return "Z3 " + z3.get_version_string()


def _pairs(items):
    """Pairs whose time intervals intersect (all other pairs are disjoint by construction)."""
    items = sorted(items, key=lambda x: (x[1], x[2]))
    for a in range(len(items)):
        for b in range(a + 1, len(items)):
            if items[b][1] >= items[a][2]:
                break
            yield items[a], items[b]


def _verify_schedule(sched, ros, techs, bays, ready):
    t0 = time.time()
    by = {r["id"]: r for r in ros}
    tix = {t: k for k, t in enumerate(sorted(techs))}
    bix = {b: k for k, b in enumerate(sorted(bays))}
    sol = z3.Solver()
    names, failed_static = {}, []

    def rule(name, expr):
        b = z3.Bool(name)
        names[name] = True
        sol.assert_and_track(expr, b)

    if set(sched) != set(by):
        failed_static.append("coverage: every repair order must be either scheduled or deferred")
    done = {i: s for i, s in sched.items() if i in by and not s.get("deferred")}
    for i, s in list(done.items()):   # a plan that names a technician or bay that does not exist cannot be legal
        if s.get("tech") not in techs or s.get("bay") not in bays:
            failed_static.append(f"unknown-resource|{i}|{s.get('tech')}|{s.get('bay')}")
            del done[i]
    var = {}
    for i, s in done.items():
        S, E, T, B = (z3.Int(f"{k}_{i}") for k in "SETB")
        var[i] = (S, E, T, B)
        sol.add(S == s["start"], E == s["end"], T == tix[s["tech"]], B == bix[s["bay"]])   # the plan's decisions
        ro, d = by[i], by[i]["duration"]
        rule(f"duration|{i}", E - S == d)
        rule(f"skill|{i}", z3.Or([T == tix[t] for t, v in techs.items() if ro["skill"] in v["skills"]] or [z3.BoolVal(False)]))
        rule(f"baytype|{i}", z3.Or([B == bix[b] for b, v in bays.items() if v["type"] in ro["bay_types"]] or [z3.BoolVal(False)]))
        rule(f"shift|{i}", z3.Or([z3.And(T == tix[t], z3.Or([z3.And(S >= a, E <= b) for a, b in shifts(v)] or [z3.BoolVal(False)]))
                                  for t, v in techs.items()]))
        r = ready.get(i)
        rule(f"ready|{i}", S >= r if r is not None else z3.BoolVal(False))
    items = [(i, s["start"], s["end"]) for i, s in done.items()]
    for (a, _, _), (b, _, _) in _pairs(items):
        Sa, Ea, Ta, Ba = var[a]
        Sb, Eb, Tb, Bb = var[b]
        rule(f"tech-overlap|{a}|{b}", z3.Implies(Ta == Tb, z3.Or(Ea <= Sb, Eb <= Sa)))
        rule(f"bay-overlap|{a}|{b}", z3.Implies(Ba == Bb, z3.Or(Ea <= Sb, Eb <= Sa)))
    res = sol.check()
    failed = list(failed_static)
    if res == z3.unsat:
        failed += [str(c) for c in sol.unsat_core()]
    return {"ok": res == z3.sat and not failed_static, "rules_checked": len(names),
            "failed": failed, "ms": int((time.time() - t0) * 1000)}


def _verify_sourcing(state, groups, results, ready):
    t0 = time.time()
    ros = {r["id"]: r for r in state["ros"]}
    sol = z3.Solver()
    n = [0]

    def rule(name, expr):
        n[0] += 1
        sol.assert_and_track(expr, z3.Bool(f"{name}#{n[0]}"))

    for g, r in zip(groups, results):
        if not r["feasible"]:
            continue
        oem = g["part"]
        supply = {}
        for l in r["lines"]:
            supply[(l["dealer"], l["part"])] = supply.get((l["dealer"], l["part"]), 0) + l["qty"]
            delay = state["delays"].get((l["dealer"], l["part"]), 0)
            rule(f"eta|{l['dealer']}|{l['part']}", z3.IntVal(l["eta"]) == TRANSFER[l["dealer"]]["eta"] + delay)
            st = interchange_status(oem, l["part"])
            rule(f"interchange|{oem}|{l['part']}", z3.BoolVal(st in ("exact", "approved")))
        for (d, p), q in supply.items():
            rule(f"stock|{d}|{p}", z3.IntVal(q) <= avail(state["inv"], d, p))
        rule(f"covers|{oem}", z3.IntVal(sum(supply.values())) == g["short_qty"])
        per = {}
        for a in r["alloc"]:
            per[a["ro"]] = per.get(a["ro"], 0) + 1
            rule(f"fit|{a['part']}|{a['ro']}", z3.BoolVal(fits(a["part"], ros[a["ro"]]["vehicle"])))
            rd = ready.get(a["ro"])
            # An order carried over because another of its parts has no source (ready is None) never starts today;
            # the deferral audit checks that case. Otherwise it may not start before this unit arrives.
            rule(f"arrives-before-start|{a['ro']}|{a['part']}", z3.BoolVal(rd is None or rd >= a["eta"]))
        for x in g["ros"]:
            rule(f"shortfall-covered|{x['ro']}|{oem}", z3.IntVal(per.get(x["ro"], 0)) == x["short"])
    res = sol.check()
    failed = [str(c) for c in sol.unsat_core()] if res == z3.unsat else []
    return {"ok": res == z3.sat, "rules_checked": n[0], "failed": failed, "ms": int((time.time() - t0) * 1000)}


def _audit_deferrals(sched, ros, techs, bays, ready, horizon=None):
    """For every deferred job: can Z3 find a slot that disturbs nobody? (SAT = the plan could be better.)"""
    by = {r["id"]: r for r in ros}
    done = {i: s for i, s in sched.items() if i in by and not s.get("deferred")}
    tix = {t: k for k, t in enumerate(sorted(techs))}
    bix = {b: k for k, b in enumerate(sorted(bays))}
    out, checked = [], 0
    for i, s in sched.items():
        if i not in by or not s.get("deferred"):
            continue
        ro, r = by[i], ready.get(i)
        if r is None:
            out.append({"ro": i, "justified": True, "why": "required part has no feasible source"})
            continue
        if checked >= MAX_AUDIT:
            out.append({"ro": i, "justified": None, "why": "not audited (limit reached)"})
            continue
        checked += 1
        d = ro["duration"]
        S, T, B = z3.Int("S"), z3.Int("T"), z3.Int("B")
        sol = z3.Solver()
        sol.add(S >= r)
        sol.add(z3.Or([z3.And(T == tix[t], z3.Or([z3.And(S >= a, S + d <= b) for a, b in shifts(v)] or [z3.BoolVal(False)]))
                       for t, v in techs.items() if ro["skill"] in v["skills"]] or [z3.BoolVal(False)]))
        sol.add(z3.Or([B == bix[b] for b, v in bays.items() if v["type"] in ro["bay_types"]] or [z3.BoolVal(False)]))
        for j, sj in done.items():
            sol.add(z3.Implies(T == tix[sj["tech"]], z3.Or(S + d <= sj["start"], sj["end"] <= S)))
            sol.add(z3.Implies(B == bix[sj["bay"]], z3.Or(S + d <= sj["start"], sj["end"] <= S)))
        if sol.check() == z3.sat:
            m = sol.model()
            tn = sorted(techs)[m[T].as_long()]
            bn = sorted(bays)[m[B].as_long()]
            out.append({"ro": i, "justified": False, "why": "a free slot exists without moving any other job",
                        "witness": {"tech": tn, "bay": bn, "start": m[S].as_long()}})
        else:
            out.append({"ro": i, "justified": True, "why": "no technician/bay slot fits without moving other jobs"})
    return out


def verify_schedule(*a, **k):
    with _LOCK:
        return _verify_schedule(*a, **k)


def verify_sourcing(*a, **k):
    with _LOCK:
        return _verify_sourcing(*a, **k)


def audit_deferrals(*a, **k):
    with _LOCK:
        return _audit_deferrals(*a, **k)


def verify_plan(state, groups, results, sched, ros, techs, bays, ready):
    """One call for the orchestrator: schedule proof + sourcing proof + deferral audit."""
    t0 = time.time()
    sc = verify_schedule(sched, ros, techs, bays, ready)
    so = verify_sourcing(state, groups, results, ready)
    audit = audit_deferrals(sched, ros, techs, bays, ready)
    bad = [a for a in audit if a["justified"] is False]
    return {"engine": _engine(), "verified": sc["ok"] and so["ok"],
            "schedule": sc, "sourcing": so,
            "rules_checked": sc["rules_checked"] + so["rules_checked"],
            "failed": sc["failed"] + so["failed"],
            "deferral_audit": audit, "deferrals_justified": sum(1 for a in audit if a["justified"]),
            "deferrals_improvable": bad,
            "ms": int((time.time() - t0) * 1000)}
