"""Module E/F: recovery orchestration, approval, disruptions and diffing."""
import copy, os, time
from concurrent.futures import ThreadPoolExecutor
from .data import HOME, DEALERS, seed
from . import shortage, sourcing, scheduler, kpi, verify
from .parts import avail

STATE = seed()

# Solver time budgets. A full plan runs rarely (morning plan, shortage recovery) and benefits from more time:
# on hard 150-order benchmarks 30 s gives ~3-4x lower weighted lateness than 5 s (bench/quality.py).
# Replans after a disruption start from the approved plan, so 5 s is enough. The solver stops early when it
# proves a plan optimal, so small cases (like the demo) return instantly either way.
PLAN_SECONDS = 30.0
REPLAN_SECONDS = 5.0


def reset():
    global STATE
    STATE = seed()
    return STATE


def _naive_source(state, det):
    """Baseline sourcing: call dealers in directory order, exact OEM only, take whatever they have."""
    ready, cost, lines = {}, 0, []
    ros = {r["id"]: r for r in state["ros"]}
    for g in det["groups"]:
        need = g["short_qty"]; units = []
        from .data import TRANSFER, PARTS
        for d in sorted(TRANSFER):
            a = avail(state["inv"], d, g["part"]); q = min(a, need)
            if q > 0:
                cost += q * PARTS[g["part"]]["price"] + TRANSFER[d]["fee"]
                units += [TRANSFER[d]["eta"] + state["delays"].get((d, g["part"]), 0)] * q; need -= q
                lines.append({"dealer": d, "part": g["part"], "qty": q})
            if need == 0: break
        i = 0
        for x in sorted(g["ros"], key=lambda x: x["ro"]):
            for _ in range(x["short"]):
                if i < len(units) and ready.get(x["ro"], 0) is not None:
                    ready[x["ro"]] = max(ready.get(x["ro"], 0), units[i])
                else:
                    ready[x["ro"]] = None
                i += 1
    return ready, cost, lines


def current_schedule(state=None):
    """What the floor looks like before recovery: blocked ROs cannot start."""
    s = state or STATE
    det = shortage.detect(s)
    ready = {r["id"]: (None if r["id"] in det["blocked"] else 0) for r in s["ros"]}
    return scheduler.solve(s["ros"], s["techs"], s["bays"], ready), ready, det


def plan(policy, weights=None, prev=None, state=None, workers=8):
    s = state or STATE
    det = shortage.detect(s)
    res = [sourcing.source_group(s, g, policy, weights) for g in det["groups"]]
    ready = {r["id"]: 0 for r in s["ros"]}
    for b in det["blocked"]:
        ready[b] = 0
    for g, r in zip(det["groups"], res):
        if r["feasible"]:
            for a in r["alloc"]:
                ready[a["ro"]] = max(ready[a["ro"]], a["eta"])
        else:
            for x in g["ros"]:
                ready[x["ro"]] = None
    sol = scheduler.solve(s["ros"], s["techs"], s["bays"], ready, prev=prev, workers=workers,
                          time_limit=REPLAN_SECONDS if prev else PLAN_SECONDS)
    cost = sum(l["qty"] * l["unit_price"] + l["fee"] for r in res if r["feasible"] for l in r["lines"])
    short_ros = det["blocked"]
    violations = scheduler.validate(sol["schedule"], s["ros"], s["techs"], s["bays"], ready)
    proof = verify.verify_plan(s, det["groups"], res, sol["schedule"], s["ros"], s["techs"], s["bays"], ready)
    return {"policy": policy, "sourcing": res, "ready": ready, "schedule": sol["schedule"], "solver": sol,
            "violations": violations, "verification": proof, "kpis": kpi.compute(sol["schedule"], s["ros"], s["techs"], s["bays"], ready, cost,
                                                          sol["solve_ms"], short_ros)}


def baseline(state=None):
    s = state or STATE
    det = shortage.detect(s)
    ready, cost, lines = _naive_source(s, det)
    base_ready = {r["id"]: ready.get(r["id"], 0) if r["id"] in det["blocked"] else 0 for r in s["ros"]}
    t0 = time.time()
    sched = scheduler.fifo_baseline(s["ros"], s["techs"], s["bays"], base_ready)
    ms = int((time.time() - t0) * 1000)
    return {"policy": "baseline", "lines": lines, "ready": base_ready, "schedule": sched,
            "violations": scheduler.validate(sched, s["ros"], s["techs"], s["bays"], base_ready),
            "kpis": kpi.compute(sched, s["ros"], s["techs"], s["bays"], base_ready, cost, ms, det["blocked"])}


def recovery(weights=None, prev=None):
    s = STATE
    det = shortage.detect(s)
    # The three sourcing policies are independent: solve them at the same time, sharing the CPU cores.
    # (CP-SAT runs outside Python's GIL, so threads give real parallelism here.)
    w = max(3, (os.cpu_count() or 4) // len(sourcing.POLICIES))
    with ThreadPoolExecutor(len(sourcing.POLICIES)) as ex:
        futs = {p: ex.submit(plan, p, weights, prev, None, w) for p in sourcing.POLICIES}
        plans = {p: f.result() for p, f in futs.items()}
    for p, pl in plans.items():
        others = {k: v["sourcing"][0] for k, v in plans.items() if k != p and v["sourcing"]}
        pl["explanations"] = [sourcing.explain(r, {k: (plans[k]["sourcing"][i]) for k in others})
                              for i, r in enumerate(pl["sourcing"])]
    return {"shortages": det, "plans": plans, "baseline": baseline()}


def approve(policy, weights=None, prev=None, proposal=None):
    s = STATE
    pl = proposal or plan(policy, weights, prev)
    if pl["violations"]:
        raise ValueError("Plan violates constraints: " + "; ".join(pl["violations"]))
    if not pl["verification"]["verified"]:
        raise ValueError("Z3 could not verify the plan; failed rules: " + "; ".join(pl["verification"]["failed"]))
    for r in pl["sourcing"]:
        for l in r.get("lines", []):
            k = (l["dealer"], l["part"]); s["inv"][k]["reserved"] += l["qty"]
    s["approved"] = {"policy": policy, "sourcing": pl["sourcing"], "ready": pl["ready"], "kpis": pl["kpis"]}
    s["schedule"] = pl["schedule"]
    s["events"].append(f"Approved '{policy}' recovery plan: " + "; ".join(
        f"{l['qty']}× {l['part']} from {l['dealer']}" for r in pl["sourcing"] for l in r.get("lines", [])))
    s["history"].append({"n": len(s["history"]) + 1, "policy": policy, "kpis": pl["kpis"], "trigger": "initial shortage"})
    return s["approved"]


def release_approved():
    s = STATE
    if s["approved"]:
        for r in s["approved"]["sourcing"]:
            for l in r.get("lines", []):
                s["inv"][(l["dealer"], l["part"])]["reserved"] -= l["qty"]
        s["approved"] = None


def _brief(sched, ready, sourcing_res):
    return {"schedule": sched, "ready": ready,
            "lines": [(l["dealer"], l["part"], l["qty"], l["eta"]) for r in sourcing_res for l in r.get("lines", [])]}


def disrupt(kind, params):
    s = STATE
    if not s["approved"]:
        raise ValueError("Approve a recovery plan first; disruptions replan against the approved plan.")
    prev_sched, prev_ready = copy.deepcopy(s["schedule"]), copy.deepcopy(s["approved"]["ready"])
    prev_lines = [(l["dealer"], l["part"], l["qty"], l["eta"]) for r in s["approved"]["sourcing"] for l in r.get("lines", [])]
    policy = s["approved"]["policy"]
    lines = [l for r in s["approved"]["sourcing"] for l in r.get("lines", [])]
    release_approved()
    if kind == "transfer_delay":
        dealer = params.get("dealer") or (lines[0]["dealer"] if lines else None)
        part = params.get("part") or next(l["part"] for l in lines if l["dealer"] == dealer)
        mins = int(params.get("minutes", 180))
        s["delays"][(dealer, part)] = s["delays"].get((dealer, part), 0) + mins
        desc = f"Transfer of {part} from {dealer} ({DEALERS[dealer]['name']}) delayed by {mins} min"
    elif kind == "part_unavailable":
        dealer = params.get("dealer") or lines[0]["dealer"]
        part = params.get("part") or next(l["part"] for l in lines if l["dealer"] == dealer)
        r = s["inv"][(dealer, part)]; r["damaged"] += max(0, r["on_hand"] - r["reserved"] - r["damaged"])
        desc = f"{part} at {dealer} ({DEALERS[dealer]['name']}) found unavailable (damaged / sold)"
    elif kind == "technician_absent":
        tid = params.get("tech") or next(v["tech"] for v in prev_sched.values() if v["tech"])
        frm = int(params.get("from", 0))
        s["techs"][tid]["available_until"] = frm
        desc = f"Technician {tid} ({s['techs'][tid]['name']}) unavailable from {frm//60+8:02d}:{frm%60:02d}"
    else:
        raise ValueError("unknown disruption")
    proposal = plan(policy, prev=prev_sched)
    s["events"].append("DISRUPTION: " + desc)
    ros = {r["id"]: r for r in s["ros"]}
    changes = []
    for i, new in proposal["schedule"].items():
        old = prev_sched.get(i)
        if not old: continue
        d = {}
        for k in ("tech", "bay", "start"):
            if old[k] != new[k]: d[k] = [old[k], new[k]]
        if old["deferred"] != new["deferred"]: d["deferred"] = [old["deferred"], new["deferred"]]
        if prev_ready.get(i) != proposal["ready"].get(i): d["parts_ready"] = [prev_ready.get(i), proposal["ready"].get(i)]
        if d: changes.append({"ro": i, "late_before": old["late"], "late_after": new["late"], "diff": d})
    new_lines = [(l["dealer"], l["part"], l["qty"], l["eta"]) for r in proposal["sourcing"] for l in r.get("lines", [])]
    s["pending"] = {"policy": policy, "proposal": proposal}
    return {"description": desc, "policy": policy, "previous_sourcing": prev_lines, "new_sourcing": new_lines,
            "changes": changes, "proposal": proposal, "violations": proposal["violations"],
            "affected_ros": sorted({c["ro"] for c in changes})}


def approve_pending():
    s = STATE
    p = s.get("pending")
    if not p: raise ValueError("nothing pending")
    approve(p["policy"], proposal=p["proposal"])
    s["history"][-1]["trigger"] = "disruption replan"
    s["pending"] = None
    return s["approved"]
