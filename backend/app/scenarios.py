"""The three demo scenarios from the plan, as scripted runs through the real planner.

Each run resets today's floor, drives the same functions the Recovery Center calls (detect, plan, approve,
disrupt), and then re-checks the result independently: the checks below recompute facts from the finished schedule
and the approved sourcing rather than trusting the solver. The result is a list of steps (what happened, with
numbers) and a list of checks (pass / fail), which the Demo page shows and the tests assert.
"""
import time

from . import data, orchestrator as O, scheduler, shortage, sources
from .data import DEALERS


def _clock(m):
    t = 8 * 60 + int(round(m))
    return f"{t // 60 % 24:02d}:{t % 60:02d}"


def _kpi(k):
    return {x: k[x] for x in ("scheduled", "repair_orders", "on_time", "late_orders", "weighted_lateness",
                              "avg_parts_wait_min", "tech_utilization_pct", "bay_utilization_pct", "sourcing_cost")}


class Run:
    def __init__(self, sid, title):
        self.out = {"id": sid, "title": title, "steps": [], "checks": [], "started": time.time()}

    def step(self, title, detail, **extra):
        self.out["steps"].append({"title": title, "detail": detail, "at_s": round(time.time() - self.out["started"], 1),
                                  **extra})

    def check(self, label, ok, detail=""):
        self.out["checks"].append({"label": label, "ok": bool(ok), "detail": detail})

    def done(self, summary):
        self.out.update(summary=summary, passed=all(c["ok"] for c in self.out["checks"]),
                        seconds=round(time.time() - self.out["started"], 1))
        del self.out["started"]
        return self.out


# ---- independent checks on a finished plan -----------------------------------------------------------------------

def schedule_checks(run, state, schedule, ready):
    ros = {r["id"]: r for r in state["ros"]}
    items = {i: s for i, s in schedule.items() if not s["deferred"]}
    for key, label in (("tech", "technician"), ("bay", "bay")):
        clash = []
        per = {}
        for i, s in items.items():
            per.setdefault(s[key], []).append((s["start"], s["end"], i))
        for res, jobs in per.items():
            jobs.sort()
            clash += [f"{a} / {b} on {res}" for (_, e1, a), (s2, _, b) in zip(jobs, jobs[1:]) if s2 < e1]
        run.check(f"No {label} is double-booked", not clash, "; ".join(clash[:3]) or f"{len(items)} jobs checked")
    bad_skill = [i for i, s in items.items() if ros[i]["skill"] not in state["techs"][s["tech"]]["skills"]]
    run.check("Every technician has the skill for their job", not bad_skill, ", ".join(bad_skill[:3]))
    bad_bay = [i for i, s in items.items() if state["bays"][s["bay"]]["type"] not in ros[i]["bay_types"]]
    run.check("Every job is in a compatible bay", not bad_bay, ", ".join(bad_bay[:3]))
    off = [i for i, s in items.items()
           if not any(a <= s["start"] and s["end"] <= b for a, b in scheduler.shifts(state["techs"][s["tech"]]))]
    run.check("Every job fits inside its technician's shift", not off, ", ".join(off[:3]))
    early = [i for i, s in items.items() if ready.get(i) is None or s["start"] < ready[i]]
    run.check("No job starts before its car and parts are there", not early, ", ".join(early[:3]))


def sourcing_checks(run, state, plan):
    """Stock accounting after approval, and exact cover of each shortage."""
    broken = [f"{d}|{p}" for (d, p), r in state["inv"].items() if r["reserved"] > r["on_hand"] - r["damaged"]]
    run.check("No dealer has more reserved than it holds", not broken, ", ".join(broken[:3]))
    uneven = [r["part"] for r in plan["sourcing"]
              if r["feasible"] and sum(l["qty"] for l in r["lines"]) != r["need"]]
    run.check("Each shortage is covered exactly (no over- or under-buying)", not uneven, ", ".join(uneven[:3]))


def _fresh():
    state = O.reset(dealer=sources.ACTIVE["dealer"])
    return state


# ---- scenario 1: critical parts shortage --------------------------------------------------------------------------

def primary():
    run = Run("primary", "Critical parts shortage")
    s = _fresh()
    det = shortage.detect(s)
    crit = [g for g in det["groups"] if g["severity"] == "critical"]
    run.step("Shortages detected", f"{len(det['blocked'])} of {len(s['ros'])} repair orders at {data.HOME} are blocked by "
             f"{len(det['groups'])} short parts ({len(crit)} critical).")
    rec = O.recovery()
    base = rec["baseline"]["kpis"]
    plans = rec["plans"]
    best = plans["balanced"]
    lines = [l for r in best["sourcing"] for l in r.get("lines", [])]
    run.step("Compatible parts found and sources ranked",
             f"{len(lines)} transfer line(s) chosen across {len({l['dealer'] for l in lines})} location(s): " +
             "; ".join(f"{l['qty']}× {l['part']} from {l['dealer']} ({l['eta']} min)" for l in lines[:6]),
             sourcing=[{"part": r["part"], "lines": [(l["dealer"], l["part"], l["qty"], l["eta"]) for l in r.get("lines", [])]}
                       for r in best["sourcing"]][:8])
    run.step("Three recovery plans compared",
             " | ".join(f"{p}: {pl['kpis']['late_orders']} late, ₹{pl['kpis']['sourcing_cost']:,}" for p, pl in plans.items()))
    O.approve("balanced")
    after = O.STATE["approved"]["kpis"]
    run.step("Manager approves; technicians and bays rescheduled",
             f"{after['scheduled']}/{after['repair_orders']} orders scheduled, {after['late_orders']} late "
             f"(without AutoFlow: {base['scheduled']} scheduled, {base['late_orders']} late).",
             before=_kpi(base), after=_kpi(after))
    schedule_checks(run, O.STATE, O.STATE["schedule"], O.STATE["approved"]["ready"])
    sourcing_checks(run, O.STATE, best)
    run.check("Every blocked order is back on the schedule",
              all(not O.STATE["schedule"][i]["deferred"] for i in det["blocked"]),
              f"{sum(1 for i in det['blocked'] if O.STATE['schedule'][i]['deferred'])} still deferred")
    run.check("Plan verified by Z3", best["verification"]["verified"], f"{best['verification']['rules_checked']} rules")
    run.check("Better than the first-come-first-served baseline",
              (after["weighted_lateness"], -after["scheduled"]) < (base["weighted_lateness"], -base["scheduled"]),
              f"weighted lateness {base['weighted_lateness']} → {after['weighted_lateness']}")
    return run.done(f"{len(det['blocked'])} blocked orders recovered; late jobs {base['late_orders']} → {after['late_orders']}.")


# ---- scenario 2: dynamic replanning after a transfer delay ----------------------------------------------------------

def transfer_delay(minutes=180):
    run = Run("transfer_delay", "Transfer delay and replanning")
    s = _fresh()
    O.recovery()
    O.approve("balanced")
    appr = O.STATE["approved"]
    lines = [l for r in appr["sourcing"] for l in r.get("lines", [])]
    if not lines:
        raise ValueError("this day has no transfers to delay")
    target = max(lines, key=lambda l: (l["qty"], -l["eta"]))
    run.step("A plan is approved",
             f"{appr['kpis']['scheduled']}/{appr['kpis']['repair_orders']} scheduled, {appr['kpis']['late_orders']} late; "
             f"{target['qty']}× {target['part']} is coming from {target['dealer']} ({DEALERS[target['dealer']]['name']}).",
             after=_kpi(appr["kpis"]))
    before_sched = {k: dict(v) for k, v in O.STATE["schedule"].items()}
    before_ready = dict(appr["ready"])
    res = O.disrupt("transfer_delay", {"dealer": target["dealer"], "part": target["part"], "minutes": minutes})
    prop = res["proposal"]
    run.step("Disruption: the transfer is delayed", res["description"] + ".",
             affected=res["affected_ros"][:12])
    moved = [c for c in res["changes"] if "parts_ready" in c["diff"]]
    run.step("Affected orders found, sourcing re-evaluated, schedule re-optimised",
             f"{len(res['changes'])} order(s) change; parts arrive later for {len(moved)}. New sourcing: " +
             ("; ".join(f"{q}× {p} from {d} ({e} min)" for d, p, q, e in res["new_sourcing"]) or "none") + ".",
             changes=res["changes"][:12], before=_kpi(appr["kpis"]), after=_kpi(prop["kpis"]))
    run.check("The delay is recorded against that shipment",
              O.STATE["delays"].get((target["dealer"], target["part"])) == minutes, f"+{minutes} min")
    run.check("The replan did not reuse the original ETA for the delayed shipment",
              all(l["eta"] >= target["eta"] + minutes for r in prop["sourcing"] for l in r.get("lines", [])
                  if (l["dealer"], l["part"]) == (target["dealer"], target["part"])),
              "kept with the extra delay, or replaced by another source")
    schedule_checks(run, O.STATE, prop["schedule"], prop["ready"])
    run.check("Replan verified by Z3", prop["verification"]["verified"], f"{prop['verification']['rules_checked']} rules")
    O.approve_pending()
    run.step("Manager approves the replan", f"History now has {len(O.STATE['history'])} plans: "
             + ", ".join(h["trigger"] for h in O.STATE["history"]) + ".", after=_kpi(O.STATE["approved"]["kpis"]))
    run.check("Replan is recorded in the history", len(O.STATE["history"]) == 2 and
              O.STATE["history"][-1]["trigger"] == "disruption replan")
    return run.done(f"Replanned after a {minutes} min delay: {len(res['changes'])} orders changed, "
                    f"{prop['kpis']['late_orders']} late.")


# ---- scenario 3: competing repair orders ---------------------------------------------------------------------------

def competing():
    run = Run("competing", "Competing repair orders")
    s = _fresh()
    det = shortage.detect(s)
    shared = [g for g in det["groups"] if len(g["ros"]) > 1]
    if not shared:
        raise ValueError("this day has no part that several orders are short of")
    g = max(shared, key=lambda g: (len(g["ros"]), g["short_qty"]))
    ros = {r["id"]: r for r in s["ros"]}
    order = sorted(g["ros"], key=lambda x: shortage.priority_key(ros[x["ro"]]))
    run.step("Several orders need the same scarce part",
             f"{g['part']} is short by {g['short_qty']}: " + ", ".join(
                 f"{x['ro']} (urgency {ros[x['ro']]['urgency']}, promised {_clock(ros[x['ro']]['promised'])})" for x in order) +
             f". {data.HOME} has {g['local_available']} in stock.")
    skills = {}
    for x in g["ros"]:
        skills.setdefault(ros[x["ro"]]["skill"], []).append(x["ro"])
    run.step("They also compete for technicians",
             "; ".join(f"{k}: {', '.join(v)} → {sum(1 for t in s['techs'].values() if k in t['skills'])} technician(s) with that skill"
                       for k, v in skills.items()) + ".")
    rec = O.recovery()
    best = rec["plans"]["balanced"]
    res = next(r for r in best["sourcing"] if r["part"] == g["part"])
    run.step("Scarce units are allocated by priority",
             "; ".join(f"{a['ro']} gets a unit from {a['dealer']} arriving in {a['eta']} min" for a in res["alloc"]) if res["feasible"]
             else res["reason"], allocation=res.get("alloc", []))
    O.approve("balanced")
    sched = O.STATE["schedule"]
    run.step("One plan serves all of them without clashes",
             "; ".join(f"{x['ro']}: " + (f"{_clock(sched[x['ro']]['start'])}–{_clock(sched[x['ro']]['end'])} "
                                         f"{sched[x['ro']]['tech']}/{sched[x['ro']]['bay']}" if not sched[x['ro']]["deferred"]
                                         else "deferred") for x in g["ros"]),
             after=_kpi(O.STATE["approved"]["kpis"]))
    run.check("The scarce part covers every order that needs it",
              res["feasible"] and len(res["alloc"]) == g["short_qty"],
              f"{len(res['alloc'])} units allocated for {g['short_qty']} short")
    etas = {a["ro"]: a["eta"] for a in res.get("alloc", [])}
    prio = [x["ro"] for x in order if x["ro"] in etas]
    run.check("Higher-priority orders get the earlier units",
              all(etas[a] <= etas[b] for a, b in zip(prio, prio[1:])), " → ".join(f"{r} {etas[r]} min" for r in prio))
    sourcing_checks(run, O.STATE, best)
    schedule_checks(run, O.STATE, sched, O.STATE["approved"]["ready"])
    run.check("Plan verified by Z3", best["verification"]["verified"], f"{best['verification']['rules_checked']} rules")
    return run.done(f"{len(g['ros'])} orders shared {g['part']} and "
                    f"{sum(len(v) for v in skills.values())} job(s) competed for technicians: allocated and scheduled with no clashes.")


SCENARIOS = {
    "primary": ("1. Critical parts shortage", "Blocked orders: find compatible parts, pick sources, reschedule technicians and bays.", primary),
    "transfer_delay": ("2. Transfer delay and replanning", "The chosen transfer runs late: find the damage, re-source, replan, explain what changed.", transfer_delay),
    "competing": ("3. Competing repair orders", "Several orders need the same scarce part and the same technicians.", competing),
}


def listing():
    return [{"id": k, "title": v[0], "blurb": v[1]} for k, v in SCENARIOS.items()]


def run_scenario(sid):
    if sid not in SCENARIOS:
        raise KeyError(sid)
    return SCENARIOS[sid][2]()
