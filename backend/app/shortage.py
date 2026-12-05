"""Module A: shortage detection with reservation-aware allocation of local stock."""
from . import data
from .data import REORDER
from .parts import avail


def priority_key(ro):
    return (-ro["urgency"], ro["promised"], ro["id"])


def detect(state):
    ros = sorted([r for r in state["ros"]], key=priority_key)
    left = {}
    per_ro = {r["id"]: [] for r in state["ros"]}
    groups = {}
    for ro in ros:
        for line in ro["parts"]:
            p = line["part"]
            left.setdefault(p, avail(state["inv"], data.HOME, p))
            take = min(left[p], line["qty"]); left[p] -= take
            short = line["qty"] - take
            per_ro[ro["id"]].append({"part": p, "need": line["qty"], "covered": take, "short": short})
            if short:
                g = groups.setdefault(p, {"part": p, "short_qty": 0, "ros": []})
                g["short_qty"] += short; g["ros"].append({"ro": ro["id"], "short": short})
    out = []
    for g in groups.values():
        affected = [next(r for r in state["ros"] if r["id"] == x["ro"]) for x in g["ros"]]
        shared = len(affected) > 1
        umax = max(r["urgency"] for r in affected)
        slack = min(r["promised"] - r["duration"] for r in affected)
        sev = "critical" if (umax == 3 or shared) else "high" if (umax == 2 or slack < 180) else "medium"
        g.update(severity=sev, shared=shared, max_urgency=umax, min_slack=slack,
                 local_available=avail(state["inv"], data.HOME, g["part"]), vehicles=[r["vehicle"] for r in affected])
        out.append(g)
    order = {"critical": 0, "high": 1, "medium": 2}
    out.sort(key=lambda g: (order[g["severity"]], g["part"]))
    low = [{"part": p, "available": avail(state["inv"], data.HOME, p), "reorder_level": lvl}
           for p, lvl in REORDER.items() if avail(state["inv"], data.HOME, p) <= lvl]
    return {"groups": out, "per_ro": per_ro, "blocked": sorted({x["ro"] for g in out for x in g["ros"]}), "low_stock": low}
