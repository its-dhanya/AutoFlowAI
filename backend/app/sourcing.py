"""Module C: exact subset search over compatible offers with configurable policy weights."""
from itertools import combinations
from .data import PARTS
from .parts import find_offers
from .shortage import priority_key

POLICIES = {
    "fastest": {"eta": 0.80, "cost": 0.10, "rel": 0.10},
    "cheapest": {"eta": 0.10, "cost": 0.80, "rel": 0.10},
    "balanced": {"eta": 0.45, "cost": 0.35, "rel": 0.20},
}


def _weights(policy, urgency, override):
    w = dict((override or {}).get(policy) or POLICIES[policy])
    if policy == "balanced" and not (override or {}).get("balanced"):
        shift = 0.10 * (urgency - 1)       # urgent jobs trade cost for speed
        w["eta"] += shift; w["cost"] -= shift
    return w


def _combos(offers, need):
    res = []
    for k in range(1, len(offers) + 1):
        for subset in combinations(offers, k):
            left, lines = need, []
            for o in sorted(subset, key=lambda o: (o["eta"], o["unit_price"])):
                q = min(o["avail"], left)
                if q <= 0:
                    break
                lines.append({**o, "qty": q}); left -= q
            if left == 0 and len(lines) == k:
                res.append(lines)
    return res


def _metrics(lines):
    etas = [l["eta"] for l in lines for _ in range(l["qty"])]
    return {"cost": sum(l["qty"] * l["unit_price"] + l["fee"] for l in lines), "max_eta": max(etas),
            "mean_eta": sum(etas) / len(etas), "min_rel": min(l["rel"] for l in lines)}


def _rank(cands, policy, w):
    mx = lambda k: max(c["m"][k] for c in cands) or 1
    me, mc = mx("mean_eta"), mx("cost")
    for c in cands:
        m = c["m"]
        c["score"] = round(w["eta"] * (0.5 * m["mean_eta"] / me + 0.5 * m["max_eta"] / mx("max_eta"))
                           + w["cost"] * m["cost"] / mc + w["rel"] * (1 - m["min_rel"]), 4)
    key = {"fastest": lambda c: (c["m"]["max_eta"], c["m"]["mean_eta"], c["m"]["cost"]),
           "cheapest": lambda c: (c["m"]["cost"], c["m"]["max_eta"]),
           "balanced": lambda c: (c["score"], c["m"]["max_eta"])}[policy]
    return sorted(cands, key=key)


def source_group(state, group, policy, override=None):
    return candidates(state, group, policy, override, k=1)[0]


def candidates(state, group, policy, override=None, k=1):
    """The k best source combinations for one short part under a policy, best first, each as a full result.
    An infeasible part gives a single infeasible result."""
    need = group["short_qty"]
    offers, rejected = find_offers(state, group["part"], group["vehicles"])
    cands = [{"lines": ls, "m": _metrics(ls)} for ls in _combos(offers, need)]
    if not cands:
        return [{"part": group["part"], "feasible": False, "need": need, "lines": [], "rejected": rejected,
                 "reason": f"Network supply for compatible {group['part']} is below the required {need}", "units": []}]
    w = _weights(policy, group["max_urgency"], override)
    ranked = _rank(cands, policy, w)
    return [_result(state, group, policy, w, ranked, j, offers, list(rejected)) for j in range(min(k, len(ranked)))]


def _result(state, group, policy, w, ranked, j, offers, rejected):
    need, best = group["short_qty"], ranked[j]
    chosen = {(l["dealer"], l["part"]) for l in best["lines"]}
    for o in offers:
        if (o["dealer"], o["part"]) not in chosen:
            rejected.append({"dealer": o["dealer"], "part": o["part"],
                             "reason": "Compatible and in stock, but not part of the selected combination under the "
                                       f"'{policy}' policy"})
    # hand out units: highest-priority ROs get the earliest arrivals
    units = sorted([l["eta"] for l in best["lines"] for _ in range(l["qty"])])
    src = sorted([(l["eta"], l["dealer"], l["part"]) for l in best["lines"] for _ in range(l["qty"])])
    ros = {r["id"]: r for r in state["ros"]}
    order = sorted(group["ros"], key=lambda x: priority_key(ros[x["ro"]]))
    alloc, i = [], 0
    for x in order:
        for _ in range(x["short"]):
            alloc.append({"ro": x["ro"], "eta": src[i][0], "dealer": src[i][1], "part": src[i][2]}); i += 1
    return {"part": group["part"], "feasible": True, "need": need, "policy": policy, "weights": w, "lines": best["lines"],
            "metrics": best["m"], "score": best["score"], "alloc": alloc, "rejected": rejected,
            "alternatives": [{"lines": [(l["dealer"], l["part"], l["qty"]) for l in c["lines"]], **c["m"], "score": c["score"]}
                             for c in ranked[:4] if c is not best][:3]}


def explain(res, others):
    if not res["feasible"]:
        return res["reason"]
    l = ", ".join(f"{x['qty']}× {x['part']} from {x['dealer']} ({x['eta']} min)" for x in res["lines"])
    m = res["metrics"]
    txt = f"{l}. Total ₹{m['cost']:,}, last unit arrives in {m['max_eta']} min, weakest source reliability {int(m['min_rel']*100)}%."
    for name, o in others.items():
        if o and o["feasible"] and o["lines"] != res["lines"]:
            om = o["metrics"]
            txt += f" Versus {name}: {om['max_eta']-m['max_eta']:+d} min arrival, {'+' if om['cost']>=m['cost'] else '-'}₹{abs(om['cost']-m['cost']):,} cost."
    return txt
