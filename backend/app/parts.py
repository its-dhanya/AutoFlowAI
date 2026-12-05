"""Module B: structured compatibility + cross-dealer search. No fuzzy matching anywhere."""
from . import data
from .data import PARTS, INTERCHANGE, TRANSFER, DEALERS


def avail(inv, dealer, part):
    r = inv.get((dealer, part))
    return max(0, r["on_hand"] - r["reserved"] - r["damaged"]) if r else 0


def fits(part, v):
    return any(m == v["make"] and mo == v["model"] and a <= v["year"] <= b for m, mo, a, b in PARTS[part]["fits"])


def interchange_status(required, candidate):
    """'exact' | 'approved' | 'unapproved' | None"""
    if required == candidate:
        return "exact"
    for a, b, ok in INTERCHANGE:
        if {a, b} == {required, candidate}:
            return "approved" if ok else "unapproved"
    return None


def find_offers(state, oem, vehicles):
    """Return (offers, rejected) for a required OEM part and the vehicles that need it."""
    inv, delays = state["inv"], state["delays"]
    offers, rejected = [], []
    for (dealer, part), _ in sorted(inv.items()):
        if dealer == data.HOME:
            continue
        rel = interchange_status(oem, part)
        if rel is None:
            continue
        tag = f"{dealer} {DEALERS[dealer]['name']} · {part}"
        if rel == "unapproved":
            rejected.append({"dealer": dealer, "part": part, "reason": "Not an approved interchange for " + oem}); continue
        bad = [v for v in vehicles if not fits(part, v)]
        if bad:
            names = ", ".join(sorted({f"{v['make']} {v['model']} {v['year']}" for v in bad}))
            rejected.append({"dealer": dealer, "part": part, "reason": f"Fitment table: does not fit {names}"}); continue
        a = avail(inv, dealer, part)
        if a <= 0:
            r = inv[(dealer, part)]
            rejected.append({"dealer": dealer, "part": part,
                             "reason": f"No available stock (on hand {r['on_hand']}, reserved {r['reserved']}, damaged {r['damaged']})"}); continue
        t = TRANSFER[dealer]
        offers.append({"dealer": dealer, "dealer_name": DEALERS[dealer]["name"], "part": part, "alt": rel == "approved",
                       "avail": a, "unit_price": PARTS[part]["price"], "fee": t["fee"],
                       "eta": t["eta"] + delays.get((dealer, part), 0), "delay": delays.get((dealer, part), 0),
                       "rel": t["rel"], "km": t["km"]})
    return offers, rejected


def network_search(state, oem, vehicle=None):
    vehicles = [vehicle] if vehicle else []
    return find_offers(state, oem, vehicles)
