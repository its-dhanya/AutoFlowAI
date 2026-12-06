"""Module E/F: recovery orchestration, approval, disruptions and diffing."""
import copy, logging, os, threading, time
from concurrent.futures import ThreadPoolExecutor
from .data import DEALERS, PARTS, DAY_END
from . import data, shortage, sourcing, scheduler, kpi, verify, sources
from .parts import avail

log = logging.getLogger(__name__)

# One dealer-day: the demo, or the synthetic dataset from the CSVs or PostgreSQL (see sources.py).
STATE = sources.load()

# Solver time budgets. A full plan runs rarely (morning plan, shortage recovery) and benefits from more time:
# on hard 150-order benchmarks 30 s gives ~3-4x lower weighted lateness than 5 s (bench/quality.py).
# Replans after a disruption start from the approved plan, so 5 s is enough. The solver stops early when it
# proves a plan optimal, so small cases (like the demo) return instantly either way.
# On a real dealer-day (~50 orders) the three plans run in parallel, so the wait for "Generate recovery plan" is
# about PLAN_SECONDS + the schedule-aware search; 10 s keeps that under ~20 s. Raise it for week-long horizons.
PLAN_SECONDS = float(os.getenv("AUTOFLOW_PLAN_SECONDS", "10"))
REPLAN_SECONDS = 5.0
# The pre-recovery picture (/api/state) is recomputed only when its inputs change.
CURRENT_SECONDS = 3.0
_CURRENT = {}


def reset(source=None, day=None, dealer=None):
    """Fresh state. Keeps the current data source, day and dealer unless new ones are given."""
    global STATE
    STATE = sources.load(source or sources.ACTIVE.get("requested") or sources.ACTIVE["source"],
                         sources.ACTIVE["day"] if day is None else day,
                         dealer or sources.ACTIVE["dealer"])
    _LIVE["last"] = 0.0
    return STATE


def arrival(ro):
    """Minute the car is at the dealer (the demo's cars are all there at opening)."""
    return ro.get("arrival", 0)


# Live orders: when the data comes from PostgreSQL, repair orders the simulator writes for today are pulled in
# (at most every LIVE_SYNC_S seconds). They join the floor; an approved plan does not include them until the
# next recovery plan, and the state says so (replan_needed).
LIVE_SYNC_S = 5.0
_LIVE = {"last": 0.0, "lock": threading.Lock()}


def sync_live(force=False):
    """Add live orders to the floor. force=True reads the database now (before a plan); otherwise a background
    read is started at most every LIVE_SYNC_S seconds and its orders are added when it finishes, so a page
    refresh never waits on the database."""
    if sources.ACTIVE.get("source") != "db":
        return []
    if force:
        with _LIVE["lock"]:
            _LIVE["last"] = time.time()
            return _add_live(_fetch_live())
    if time.time() - _LIVE["last"] >= LIVE_SYNC_S and not _LIVE.get("running"):
        _LIVE["last"], _LIVE["running"] = time.time(), True

        def run(state=STATE):
            try:
                fresh = _fetch_live(state)
                with _LIVE["lock"]:
                    if state is STATE:          # not reset meanwhile
                        _add_live(fresh)
            finally:
                _LIVE["running"] = False
        threading.Thread(target=run, name="live-order-sync", daemon=True).start()
    return []


def _fetch_live(state=None):
    s = state or STATE
    try:
        return sources.new_live_orders({r["id"] for r in s["ros"]})
    except Exception as exc:
        log.warning("Could not read live repair orders: %s", exc)
        return []


def _add_live(fresh):
    s = STATE
    known = {r["id"] for r in s["ros"]}
    fresh = [r for r in fresh if r["id"] not in known]
    for r in fresh:
        s["ros"].append(r)
        v = r["vehicle"]
        s["events"].append(f"New repair order {r['id']}: {r['job']} on a {v['make']} {v['model']} {v['year']} "
                           f"(urgency {r['urgency']}), from the live feed")
    if fresh and s["approved"]:
        s["replan_needed"] = True
    return fresh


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
    ready = {r["id"]: (None if r["id"] in det["blocked"] else arrival(r)) for r in s["ros"]}
    key = repr((s["ros"], s["techs"], s["bays"], sorted(ready.items())))
    if key not in _CURRENT:
        if len(_CURRENT) > 8:
            _CURRENT.clear()
        _CURRENT[key] = scheduler.solve(s["ros"], s["techs"], s["bays"], ready, time_limit=CURRENT_SECONDS,
                                        deterministic=True)
    return copy.deepcopy(_CURRENT[key]), ready, det


def utilization(dealer, wait=False):
    """Technician and bay utilization for the dealer-day being planned, from the approved recovery plan (or, before
    one is approved, the schedule the floor would run without recovery). None when recovery is not planning this
    dealer on the synthetic dataset (e.g. the hand-built demo is loaded)."""
    a = sources.ACTIVE
    if a["source"] not in ("db", "dataset"):
        return None
    if a["dealer"] != dealer:
        return _other_dealer_utilization(dealer, wait=wait)
    s = STATE
    cur, ready, det = current_schedule()
    sched = s["schedule"] or cur["schedule"]
    k = kpi.compute(sched, s["ros"], s["techs"], s["bays"], (s["approved"] or {}).get("ready", ready), 0, 0,
                    det["blocked"])
    return {"technician_pct": k["tech_utilization_pct"], "bay_pct": k["bay_utilization_pct"],
            "basis": "approved recovery plan" if s["schedule"] else "schedule before recovery",
            "scheduled": k["scheduled"], "repair_orders": k["repair_orders"], "date": a["date"],
            "techs": len(s["techs"]), "bays": len(s["bays"])}


_OTHER = {}
OTHER_TTL = 300.0


_OTHER_LOCK = threading.Lock()
_OTHER_BUSY = set()


def utilization_pending(dealer):
    a = sources.ACTIVE
    return (a["source"], dealer, a["day"]) in _OTHER_BUSY


def _other_in_background(dealer, key):
    try:
        _other_dealer_utilization(dealer, wait=True)
    finally:
        with _OTHER_LOCK:
            _OTHER_BUSY.discard(key)


def warm_utilization(dealers):
    """Work out every other dealer's utilization, one after another, in a background thread so the dashboard has
    it ready when someone switches dealer."""
    a = sources.ACTIVE
    if a.get("source") not in ("db", "dataset"):
        return
    todo = [d for d in dealers if d != a.get("dealer")]
    keys = [(a["source"], d, a["day"]) for d in todo]
    with _OTHER_LOCK:
        _OTHER_BUSY.update(keys)

    def run():
        for d, k in zip(todo, keys):
            try:
                _other_dealer_utilization(d, wait=True)
            finally:
                with _OTHER_LOCK:
                    _OTHER_BUSY.discard(k)
    threading.Thread(target=run, daemon=True).start()


def _other_dealer_utilization(dealer, wait=False):
    """Utilization at a dealer recovery is not planning: the same day's orders scheduled as they stand, where an
    order whose parts the dealer's own stock cannot cover waits (no sourcing). Cached for a few minutes."""
    a = sources.ACTIVE
    key = (a["source"], dealer, a["day"])
    hit = _OTHER.get(key)
    if hit and time.time() - hit[0] < OTHER_TTL:
        return hit[1]
    if not wait:   # never hold a dashboard request on a solve: work it out in the background
        with _OTHER_LOCK:
            if key not in _OTHER_BUSY:
                _OTHER_BUSY.add(key)
                threading.Thread(target=_other_in_background, args=(dealer, key), daemon=True).start()
        return hit[1] if hit else None
    try:
        ds = sources.rows_from_db(dealer, a["day"]) if a["source"] == "db" else sources.rows_from_csv()
        st, date = sources.state(ds, dealer, a["day"])
    except Exception as exc:
        log.warning("Utilization for %s unavailable: %s", dealer, exc)
        return None
    if not st["ros"] or not st["techs"] or not st["bays"]:
        return None
    left, blocked = {}, set()
    for ro in sorted(st["ros"], key=shortage.priority_key):
        for line in ro["parts"]:
            p = line["part"]
            left.setdefault(p, avail(st["inv"], dealer, p))
            if left[p] < line["qty"]:
                blocked.add(ro["id"])
            left[p] -= min(left[p], line["qty"])
    ready = {r["id"]: (None if r["id"] in blocked else arrival(r)) for r in st["ros"]}
    sol = scheduler.solve(st["ros"], st["techs"], st["bays"], ready, time_limit=CURRENT_SECONDS, deterministic=True)
    k = kpi.compute(sol["schedule"], st["ros"], st["techs"], st["bays"], ready, 0, 0, sorted(blocked))
    out = {"technician_pct": k["tech_utilization_pct"], "bay_pct": k["bay_utilization_pct"],
           "basis": "orders as they stand (own stock, no sourcing)", "scheduled": k["scheduled"],
           "repair_orders": k["repair_orders"], "date": date, "techs": len(st["techs"]), "bays": len(st["bays"])}
    _OTHER[key] = (time.time(), out)
    return out


def check_policy(policy, weights=None):
    """Reject unknown policies and malformed weight overrides before they reach the solver."""
    if policy not in sourcing.POLICIES:
        raise ValueError(f"unknown policy '{policy}' (use one of {', '.join(sourcing.POLICIES)})")
    for p, w in (weights or {}).items():
        if p not in sourcing.POLICIES or not isinstance(w, dict) or set(w) != {"eta", "cost", "rel"} \
                or not all(isinstance(x, (int, float)) and x >= 0 for x in w.values()) or sum(w.values()) <= 0:
            raise ValueError(f"weights for '{p}' must be non-negative numbers for exactly eta, cost and rel")


def _ready(s, det, res):
    """Minute each RO can start: when the car is in and its last sourced unit has arrived (None if a part has no
    feasible source). Transfers are ordered when the plan is made, at the start of the day."""
    ready = {r["id"]: arrival(r) for r in s["ros"]}
    for g, r in zip(det["groups"], res):
        if r["feasible"]:
            for a in r["alloc"]:
                if ready[a["ro"]] is not None:     # None: another part of this order has no source
                    ready[a["ro"]] = max(ready[a["ro"]], a["eta"])
        else:
            for x in g["ros"]:
                ready[x["ro"]] = None
    return ready


def _parts_cost(res):
    return sum(l["qty"] * l["unit_price"] + l["fee"] for r in res if r["feasible"] for l in r["lines"])


# Schedule-aware sourcing (the "balanced" / Best trade-off plan).
# Fastest and cheapest pick parts on arrival time or price alone, before the schedule exists. But an early part is
# only worth paying for if a technician and bay are actually free to use it: if the brake technician is busy until
# 14:00 anyway, the cheaper part that lands at 13:00 costs nothing in lateness. So for the trade-off plan we score
# each candidate set of sources by what it really costs once scheduled:
#     parts + transfer fees  +  LATE_RS_PER_MIN x weighted lateness (urgency weight 1/3/6 x minutes late)
# and keep the cheapest. Search: the best few combinations per short part under each policy, starting from the
# best pure strategy (all-fastest, all-cheapest or all-balanced), then improving one part at a time.
SCHEDULE_AWARE = True
LATE_RS_PER_MIN = 20      # ₹ per weighted late minute: an urgency-3 job one hour late ~ ₹7,200 of goodwill/loaner cost
SA_PER_POLICY = 3         # combinations per part taken from each policy's ranking
SA_EVAL_S = 1.0           # scheduler work budget per evaluation (deterministic, so options compare fairly)
SA_EXHAUSTIVE = 64        # up to this many source mixes, try them all; beyond, improve one part at a time
SA_BUDGET_S = 8.0        # total time for the search; the final plan still gets its full solve afterwards


def _frontier(options):
    """The source mixes no other evaluated mix beats on parts cost, weighted lateness and jobs carried over at once.
    The front end re-prices them to show how the choice moves with the price of a late minute, without solving
    again. Lateness here is in the same units as the plan's own figures (jobs carried over are counted, not priced)."""
    pts = {(o["parts_rs"], o["real_late"], o["deferred"], tuple(o.get("dealers", ()))) for o in options}
    keep = [p for p in pts if not any(q != p and q[0] <= p[0] and q[1] <= p[1] and q[2] <= p[2] for q in pts)]
    keep.sort()
    return [{"parts_rs": a, "lateness_pts": b, "deferred": c, "dealers": list(d)} for a, b, c, d in keep[:24]]


def _schedule_aware(s, det, weights, prev, workers):
    t0 = time.time()
    budget = SA_BUDGET_S if prev is None else REPLAN_SECONDS / 2   # replans must stay quick
    pools, firsts = [], {p: [] for p in ("balanced", "fastest", "cheapest")}
    for g in det["groups"]:
        seen, pool = {}, []
        for p in ("balanced", "fastest", "cheapest"):
            for rank, c in enumerate(sourcing.candidates(s, g, p, weights, k=SA_PER_POLICY)):
                key = tuple((l["dealer"], l["part"], l["qty"]) for l in c["lines"])
                if key not in seen:
                    seen[key] = len(pool)
                    pool.append({**c, "policy": "balanced", "found_by": p})
                if rank == 0:
                    firsts[p].append(seen[key])   # that policy's own first choice for this part
        pools.append(pool)
    cache = {}

    def score(pick):
        if pick not in cache:
            res = [pools[k][j] for k, j in enumerate(pick)]
            ready = _ready(s, det, res)
            sol = scheduler.solve(s["ros"], s["techs"], s["bays"], ready, prev=prev, workers=workers,
                                  time_limit=SA_EVAL_S, deterministic=True)
            # A 1-second solve can leave jobs unplaced on a full day; the (deterministic) greedy plan is a floor, so a
            # starved evaluation cannot make a source mix look worse than it is.
            greedy = scheduler._greedy_plan(s["ros"], s["techs"], s["bays"], ready, tries=scheduler.FLOOR_TRIES)
            c_sol, c_greedy = scheduler.plan_cost(sol["schedule"], s["ros"]), scheduler.plan_cost(greedy, s["ros"])
            late = min(c_sol, c_greedy)
            best_sched = sol["schedule"] if c_sol <= c_greedy else greedy
            by_id = {r["id"]: r for r in s["ros"]}
            real_late = sum(scheduler.W[by_id[k]["urgency"]] * v["late"] for k, v in best_sched.items() if not v["deferred"])
            cache[pick] = {"dealers": sorted({l["dealer"] for r in res for l in r.get("lines", [])}),
                           "real_late": real_late, "deferred": sum(1 for v in best_sched.values() if v["deferred"]),
                           "parts_rs": _parts_cost(res), "lateness_pts": late,
                           "lateness_rs": LATE_RS_PER_MIN * late,
                           "total_rs": _parts_cost(res) + LATE_RS_PER_MIN * late}
        return cache[pick]["total_rs"]

    refs = {p: tuple(f) for p, f in firsts.items()}   # every part sourced by that policy's own first choice
    best = min(refs.values(), key=score)
    n_mixes = 1
    for pool in pools:
        n_mixes *= len(pool)
    exhaustive = n_mixes <= SA_EXHAUSTIVE
    if exhaustive:   # few enough mixes to try them all: the choice is then exact (for the evaluated schedules)
        import itertools
        for pick in itertools.product(*(range(len(p)) for p in pools)):
            if time.time() - t0 >= budget:
                exhaustive = False
                break
            if score(pick) < score(best) - 0.5:
                best = pick
    improved = not exhaustive
    while improved and time.time() - t0 < budget:
        improved = False
        for k, pool in enumerate(pools):
            for j in range(len(pool)):
                if time.time() - t0 >= budget:
                    break
                cand = best[:k] + (j,) + best[k + 1:]
                if score(cand) < score(best) - 0.5:
                    best, improved = cand, True
    res = [pools[k][j] for k, j in enumerate(best)]
    decision = {"rs_per_weighted_late_min": LATE_RS_PER_MIN, "chosen": cache[best], "options_evaluated": len(cache),
                "search": "exhaustive" if exhaustive else "local",
                "versus": {p: cache[r] for p, r in refs.items() if r != best and p != "balanced"},
                "frontier": _frontier(cache.values()),
                "ms": int((time.time() - t0) * 1000)}
    return res, decision


def plan(policy, weights=None, prev=None, state=None, workers=8):
    check_policy(policy, weights)
    s = state or STATE
    det = shortage.detect(s)
    decision = None
    if policy == "balanced" and SCHEDULE_AWARE and det["groups"]:
        res, decision = _schedule_aware(s, det, weights, prev, workers)
    else:
        res = [sourcing.source_group(s, g, policy, weights) for g in det["groups"]]
    ready = _ready(s, det, res)
    sol = scheduler.solve(s["ros"], s["techs"], s["bays"], ready, prev=prev, workers=workers,
                          time_limit=REPLAN_SECONDS if prev else PLAN_SECONDS)
    return _assemble(s, det, policy, res, ready, sol, decision)


def _assemble(s, det, policy, res, ready, sol, decision=None):
    """A plan from its sources, the minutes each order can start, and a schedule: checks and KPIs included."""
    violations = scheduler.validate(sol["schedule"], s["ros"], s["techs"], s["bays"], ready)
    proof = verify.verify_plan(s, det["groups"], res, sol["schedule"], s["ros"], s["techs"], s["bays"], ready)
    out = {"policy": policy, "sourcing": res, "ready": ready, "schedule": sol["schedule"], "solver": sol,
           "violations": violations, "verification": proof,
           "kpis": kpi.compute(sol["schedule"], s["ros"], s["techs"], s["bays"], ready, _parts_cost(res),
                               sol["solve_ms"], det["blocked"])}
    if decision:
        out["sourcing_decision"] = decision
    return out


def _real_cost(s, pl):
    """Rupees: parts + fees + the weighted lateness of the jobs that run today. Jobs carried to tomorrow are
    counted, not priced: the scheduler's penalty for them is a ranking device, not money."""
    by = {r["id"]: r for r in s["ros"]}
    late = sum(scheduler.W[by[k]["urgency"]] * v["late"] for k, v in pl["schedule"].items() if not v["deferred"])
    parts = pl["kpis"]["sourcing_cost"]
    return {"parts_rs": parts, "lateness_pts": late, "lateness_rs": LATE_RS_PER_MIN * late,
            "total_rs": parts + LATE_RS_PER_MIN * late,
            "deferred": sum(1 for v in pl["schedule"].values() if v["deferred"])}


def _polish(s, det, plans):
    """Each plan's schedule is a time-limited search, so two plans with the same sources can land on different
    schedules. Let every plan use another plan's schedule when that is valid for its own sources, verified and
    cheaper; then make the recommended (balanced) plan the cheapest total of the three, sources included."""
    def score(pl):
        return scheduler.plan_cost(pl["schedule"], s["ros"])

    for p in list(plans):
        for q in plans:
            if q == p or score(plans[q]) >= score(plans[p]):
                continue
            sol = {**plans[p]["solver"], "schedule": plans[q]["schedule"], "status": "ADOPTED", "optimal": False}
            cand = _assemble(s, det, p, plans[p]["sourcing"], plans[p]["ready"], sol, plans[p].get("sourcing_decision"))
            if not cand["violations"] and cand["verification"]["verified"]:
                plans[p] = cand
    best = min(plans, key=lambda k: _real_cost(s, plans[k])["total_rs"])
    if best != "balanced" and _real_cost(s, plans[best])["total_rs"] < _real_cost(s, plans["balanced"])["total_rs"]:
        plans["balanced"] = {**plans[best], "policy": "balanced",
                             **({"sourcing_decision": plans["balanced"]["sourcing_decision"]}
                                if "sourcing_decision" in plans["balanced"] else {})}
    return plans


def baseline(state=None):
    s = state or STATE
    det = shortage.detect(s)
    ready, cost, lines = _naive_source(s, det)
    def at(r):
        if r["id"] not in det["blocked"]:
            return arrival(r)
        x = ready.get(r["id"], 0)
        return None if x is None else max(x, arrival(r))
    base_ready = {r["id"]: at(r) for r in s["ros"]}
    t0 = time.time()
    sched = scheduler.fifo_baseline(s["ros"], s["techs"], s["bays"], base_ready)
    ms = int((time.time() - t0) * 1000)
    return {"policy": "baseline", "lines": lines, "ready": base_ready, "schedule": sched,
            "violations": scheduler.validate(sched, s["ros"], s["techs"], s["bays"], base_ready),
            "kpis": kpi.compute(sched, s["ros"], s["techs"], s["bays"], base_ready, cost, ms, det["blocked"])}


_RECOVERY_LOCK = threading.RLock()


def recovery(weights=None, prev=None):
    """The three plans plus the baseline. Plans already generated for exactly this state (and weights) are reused,
    so a second click, or a click after the background pre-generation, answers at once."""
    with _RECOVERY_LOCK:                      # one solve at a time; a waiting caller then finds the cached result
        s = STATE
        key = _fingerprint(s)
        shown = s.get("proposals")
        if prev is None and shown and shown.get("result") and shown["weights"] == weights and shown["key"] == key:
            return shown["result"]
        return _recovery(s, key, weights, prev)


def warm_recovery():
    """Generate the plans in the background (after startup or a reset) so the first Generate click is instant.
    Only for real data: the hand-built demo day is small and quick."""
    if sources.ACTIVE.get("source") not in ("db", "dataset"):
        return

    def run():
        try:
            recovery()
        except Exception as exc:      # best effort: the click will compute them anyway
            log.warning("Background plan generation failed: %s", exc)
    threading.Thread(target=run, daemon=True).start()


def _recovery(s, key, weights, prev):
    det = shortage.detect(s)
    # The three sourcing policies are independent: solve them at the same time, sharing the CPU cores.
    # (CP-SAT runs outside Python's GIL, so threads give real parallelism here.)
    w = max(3, (os.cpu_count() or 4) // len(sourcing.POLICIES))
    with ThreadPoolExecutor(len(sourcing.POLICIES)) as ex:
        futs = {p: ex.submit(plan, p, weights, prev, None, w) for p in sourcing.POLICIES}
        plans = {p: f.result() for p, f in futs.items()}
    # The trade-off plan's cost table: once every plan has had its full solve, compare their real totals (the
    # search itself compared quick evaluations).
    if prev is None:     # replans also weigh keeping jobs where they were, which these totals do not see
        plans = _polish(s, det, plans)
    d = plans["balanced"].get("sourcing_decision")
    if d:
        real = lambda pl: _real_cost(s, pl)   # noqa: E731
        d["chosen"] = real(plans["balanced"])
        d["versus"] = {p: real(plans[p]) for p in ("fastest", "cheapest")
                       if plans[p]["kpis"]["sourcing_cost"] != plans["balanced"]["kpis"]["sourcing_cost"]
                       or plans[p]["schedule"] != plans["balanced"]["schedule"]}
        d["final_solve"] = True
    for p, pl in plans.items():
        others = {k: v["sourcing"][0] for k, v in plans.items() if k != p and v["sourcing"]}
        pl["explanations"] = [sourcing.explain(r, {k: (plans[k]["sourcing"][i]) for k in others})
                              for i, r in enumerate(pl["sourcing"])]
    # Keep what was shown, so approving it is instant (unless anything changed in between).
    result = {"shortages": det, "plans": plans, "baseline": baseline()}
    s["proposals"] = {"key": key, "weights": weights, "plans": plans, "result": result} if prev is None else None
    return result


def _fingerprint(s):
    """Everything a plan depends on. A shown plan is only reused for approval when this is unchanged and no
    other plan holds reservations."""
    return repr((s["ros"], s["techs"], s["bays"], sorted(s["inv"].items()), sorted(s["delays"].items()),
                 s["approved"] is None))


def approve(policy, weights=None, prev=None, proposal=None):
    s = STATE
    # Re-approving replaces the previous plan. Release its reservations BEFORE planning, otherwise the new plan
    # is computed against stock the old plan is still holding (and both would stay reserved). Restore on failure.
    shown = s.get("proposals")
    if (proposal is None and prev is None and shown and shown["weights"] == weights and s["approved"] is None
            and shown["key"] == _fingerprint(s)):
        proposal = shown["plans"].get(policy)
    old = copy.deepcopy({k: s.get(k) for k in ("inv", "approved")})
    release_approved()
    try:
        pl = proposal or plan(policy, weights, prev)
        if pl["violations"]:
            raise ValueError("Plan violates constraints: " + "; ".join(pl["violations"]))
        if not pl["verification"]["verified"]:
            raise ValueError("Z3 could not verify the plan; failed rules: " + "; ".join(pl["verification"]["failed"]))
    except Exception:
        s.update(old)
        raise
    for r in pl["sourcing"]:
        for l in r.get("lines", []):
            k = (l["dealer"], l["part"]); s["inv"][k]["reserved"] += l["qty"]
    s["approved"] = {"policy": policy, "sourcing": pl["sourcing"], "ready": pl["ready"], "kpis": pl["kpis"]}
    s["replan_needed"] = any(r["id"] not in pl["schedule"] for r in s["ros"])
    s["schedule"] = pl["schedule"]
    s["events"].append(f"Approved '{policy}' recovery plan: " + "; ".join(
        f"{l['qty']}× {l['part']} from {l['dealer']}" for r in pl["sourcing"] for l in r.get("lines", [])))
    s["history"].append({"n": len(s["history"]) + 1, "policy": policy, "kpis": pl["kpis"], "trigger": "initial shortage"})
    audit("approved", f"Approved the {policy} plan: {pl['kpis']['scheduled']} jobs scheduled, {pl['kpis']['late_orders']} late",
          scheduled=pl["kpis"]["scheduled"], late=pl["kpis"]["late_orders"], cost=pl["kpis"]["sourcing_cost"])
    return s["approved"]


def audit(kind, text, **detail):
    """Timestamped record of what happened on the floor (in memory, like the plan itself)."""
    log_ = STATE.setdefault("audit", [])
    log_.append({"at": time.strftime("%H:%M:%S"), "kind": kind, "text": text, **detail})
    del log_[:-200]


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


MAX_DELAY_MIN = 3 * 1440


def _check_disruption(s, kind, params, lines):
    if kind not in ("transfer_delay", "part_unavailable", "technician_absent"):
        raise ValueError(f"unknown disruption '{kind}'")
    if kind == "technician_absent":
        tid = params.get("tech")
        if tid is not None and tid not in s["techs"]:
            raise ValueError(f"unknown technician '{tid}'")
        if not 0 <= int(params.get("from") or 0) <= DAY_END:
            raise ValueError(f"'from' must be between 0 and {DAY_END} minutes")
        if tid is None and not any(v.get("tech") for v in (s["schedule"] or {}).values()):
            raise ValueError("no technician is scheduled; name one with 'tech'")
        return
    dealer, part = params.get("dealer"), params.get("part")
    if dealer is not None and (dealer not in DEALERS or dealer == data.HOME):
        raise ValueError(f"'{dealer}' is not a partner dealer")
    if part is not None and part not in PARTS:
        raise ValueError(f"unknown part '{part}'")
    if not lines and (dealer is None or part is None):
        raise ValueError("the approved plan has no transfers; name the dealer and part")
    if kind == "transfer_delay" and not 0 < int(params.get("minutes") or 0) <= MAX_DELAY_MIN:
        raise ValueError(f"'minutes' must be between 1 and {MAX_DELAY_MIN}")
    if kind == "part_unavailable" and dealer is not None and part is not None and (dealer, part) not in s["inv"]:
        raise ValueError(f"{dealer} does not stock {part}")


def disrupt(kind, params):
    s = STATE
    if not s["approved"]:
        raise ValueError("Approve a recovery plan first; disruptions replan against the approved plan.")
    _check_disruption(s, kind, params, [l for r in s["approved"]["sourcing"] for l in r.get("lines", [])])
    snapshot = copy.deepcopy({k: s.get(k) for k in ("inv", "delays", "techs", "approved", "schedule", "events", "pending")})
    try:
        return _disrupt(s, kind, params)
    except Exception:
        s.update(snapshot)   # leave the approved plan and its reservations exactly as they were
        raise


def _disrupt(s, kind, params):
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
    audit("disruption", desc + ": replan proposed")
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
    if s.get("audit"):
        s["audit"].pop()      # approve() just logged this as a plain approval; record it once, as a replan
    k = s["approved"]["kpis"]
    audit("replan", f"Approved the replan after the disruption: {k['scheduled']} jobs scheduled, {k['late_orders']} late")
    return s["approved"]


# ---- Network view: every dealer's shortages against every other dealer's spare stock -------------------------
_NETWORK = {}
NETWORK_TTL = 60.0


def network_overview():
    """Read-only picture of the whole network for the planned day: what each dealer is short of when it can use
    only its own stock, who holds spare stock (above that dealer's own orders), and where dealers compete for the
    same donor stock. No solver, no change to the state recovery is planning, so it is quick and safe to call."""
    a = sources.ACTIVE
    key = (a["source"], a["day"])
    hit = _NETWORK.get(key)
    if hit and time.time() - hit[0] < NETWORK_TTL:
        return hit[1]
    dealers = [d for d in DEALERS if d.startswith("D")]
    states, date = {}, None
    csv = None
    for d in dealers:
        try:
            if a["source"] == "db":
                ds = sources.rows_from_db(d, a["day"])
            else:
                csv = csv or sources.rows_from_csv()
                ds = csv
            st, date = sources.state(ds, d, a["day"])
        except Exception as exc:
            log.warning("Network view: %s unavailable: %s", d, exc)
            continue
        states[d] = st
    inv = next(iter(states.values()))["inv"] if states else {}
    demand = {d: {} for d in states}
    for d, st in states.items():
        for ro in st["ros"]:
            for line in ro["parts"]:
                demand[d][line["part"]] = demand[d].get(line["part"], 0) + line["qty"]

    out_dealers, short = [], {}
    for d, st in states.items():
        left, blocked, parts = {}, set(), {}
        for ro in sorted(st["ros"], key=shortage.priority_key):
            for line in ro["parts"]:
                p = line["part"]
                left.setdefault(p, avail(inv, d, p))
                miss = max(0, line["qty"] - left[p])
                left[p] -= min(left[p], line["qty"])
                if miss:
                    blocked.add(ro["id"])
                    parts[p] = parts.get(p, 0) + miss
        for p, q in parts.items():
            short.setdefault(p, []).append({"dealer": d, "short": q})
        out_dealers.append({"id": d, "name": DEALERS[d]["name"], "orders": len(st["ros"]), "blocked": len(blocked),
                            "short_parts": len(parts)})

    rows = []
    for p, recipients in short.items():
        donors = []
        for d in DEALERS:
            spare = avail(inv, d, p) - demand.get(d, {}).get(p, 0)
            if spare > 0 and d not in {r["dealer"] for r in recipients}:
                donors.append({"dealer": d, "name": DEALERS[d]["name"], "spare": spare})
        need = sum(r["short"] for r in recipients)
        have = sum(x["spare"] for x in donors)
        status = "no_supply" if have == 0 else ("covered" if have >= need else "contested" if len(recipients) > 1 else "partial")
        rows.append({"part": p, "name": PARTS.get(p, {}).get("name", p), "need": need, "spare": have,
                     "recipients": sorted(recipients, key=lambda r: -r["short"]),
                     "donors": sorted(donors, key=lambda x: -x["spare"]), "status": status})
    rank = {"no_supply": 0, "contested": 1, "partial": 2, "covered": 3}
    rows.sort(key=lambda r: (rank[r["status"]], -r["need"]))
    totals = {"blocked": sum(d["blocked"] for d in out_dealers), "parts": len(rows),
              **{s: sum(1 for r in rows if r["status"] == s) for s in rank}}
    out = {"day": a["day"], "date": a.get("date") or date, "dealers": out_dealers, "parts": rows, "totals": totals}
    _NETWORK[key] = (time.time(), out)
    return out
