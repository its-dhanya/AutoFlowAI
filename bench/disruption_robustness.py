"""Does a replan stay valid under random disruptions?

    .venv/bin/python -m bench.disruption_robustness [n_disruptions] [seed] [dealer]

Loads the dataset CSVs (no database), approves the Best trade-off plan, then applies n random disruptions one
at a time (a delayed transfer, a source's stock found unavailable, or a technician leaving mid-day). After each
one the state is restored, so every disruption is replanned against the same approved plan. A replan passes when
the scheduler's own constraint check reports no violations and the Z3 verifier accepts it.
"""
import copy
import random
import sys
import time

from backend.app import orchestrator as O

KEYS = ("inv", "delays", "techs", "approved", "schedule", "events", "pending", "history", "replan_needed")


def main(n=30, seed=7, dealer="D1"):
    rng = random.Random(seed)
    O.reset(source="dataset", day=0, dealer=dealer)
    O.approve("balanced")
    s = O.STATE
    lines = [l for r in s["approved"]["sourcing"] for l in r.get("lines", [])]
    techs = sorted({v["tech"] for v in s["schedule"].values() if v.get("tech")})
    base = copy.deepcopy({k: s.get(k) for k in KEYS})
    print(f"{dealer}: {len(s['ros'])} orders, approved plan has {len(lines)} transfers, {len(techs)} busy technicians")

    rows, ok = [], 0
    for i in range(1, n + 1):
        kind = rng.choice(["transfer_delay", "part_unavailable", "technician_absent"] if lines else ["technician_absent"])
        if kind == "technician_absent":
            params = {"tech": rng.choice(techs), "from": rng.randrange(0, 480, 30)}
        else:
            ln = rng.choice(lines)
            params = {"dealer": ln["dealer"], "part": ln["part"]}
            if kind == "transfer_delay":
                params["minutes"] = rng.choice([30, 60, 120, 180, 240])
        t0 = time.time()
        try:
            res = O.disrupt(kind, params)
            prop = res["proposal"]
            passed = not res["violations"] and bool(prop["verification"]["verified"])
            detail = f"{len(res['changes'])} jobs moved, late {prop['kpis']['late_orders']}, rules {prop['verification']['rules_checked']}"
        except Exception as exc:       # a refused disruption is not a failed plan, but is reported
            passed, detail = False, f"ERROR {type(exc).__name__}: {exc}"
        ok += passed
        rows.append((i, kind, params, passed, detail, time.time() - t0))
        print(f"{i:>3} {'PASS' if passed else 'FAIL'} {kind:<18} {params} | {detail} | {time.time() - t0:.1f}s", flush=True)
        for k, v in copy.deepcopy(base).items():
            s[k] = v

    print(f"\n{ok}/{n} disruptions replanned into a valid, Z3-verified plan (seed {seed}, dealer {dealer})")
    return ok == n


if __name__ == "__main__":
    a = sys.argv[1:]
    sys.exit(0 if main(int(a[0]) if a else 30, int(a[1]) if len(a) > 1 else 7, a[2] if len(a) > 2 else "D1") else 1)
