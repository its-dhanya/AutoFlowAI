"""Run-to-run reliability on hard instances: solve each one several times at the same budget and report the spread.

    .venv/bin/python -m bench.reliability [budget_s] [repeats] [NAME=value ...]   (NAME=value sets scheduler module flags)

cost = deferred * DEFER_COST + weighted lateness (the scheduler's own objective), so lower is better.
"""
import statistics
import sys
import time
from backend.app import scheduler as S
from bench.gen import generate
from data.tools.load_dataset import load, scheduler_inputs

W = S.W


def instances():
    out = {f"gen{n}-s{sd}": generate(n_ros=n, seed=sd) for n, sd in ((100, 1), (150, 1), (150, 2), (150, 3))}
    ds = load()
    # known_absences=False keeps these instances identical to the first ("before") measurement
    out["data-D1-5d"] = scheduler_inputs(ds, "D1", range(0, 5), known_absences=False)
    out["data-D2-5d"] = scheduler_inputs(ds, "D2", range(0, 5), known_absences=False)
    return out


def score(sched, ros):
    by = {r["id"]: r for r in ros}
    dfr = sum(1 for v in sched.values() if v["deferred"])
    late = sum(1 for k, v in sched.items() if not v["deferred"] and v["late"] > 0)
    wl = sum(W[by[k]["urgency"]] * v["late"] for k, v in sched.items() if not v["deferred"])
    return dfr, late, wl, dfr * S.DEFER_COST + wl


def main(budget=15.0, repeats=4, flags=()):
    for f in flags:
        k, v = f.split("=")
        setattr(S, k, type(getattr(S, k))(v) if not isinstance(getattr(S, k), bool) else v == "True")
    print(f"budget {budget}s x {repeats} repeats, flags {list(flags)}")
    tot = []
    for name, (ros, techs, bays, ready) in instances().items():
        runs = []
        for _ in range(repeats):
            t0 = time.time()
            res = S.solve(ros, techs, bays, ready, time_limit=budget)
            assert S.validate(res["schedule"], ros, techs, bays, ready) == [], name
            runs.append(score(res["schedule"], ros) + (time.time() - t0,))
        costs = [r[3] for r in runs]
        tot.append(statistics.mean(costs))
        print(f"{name:>12} {len(ros):>4} orders | deferred {[r[0] for r in runs]} late {[r[1] for r in runs]} "
              f"wlate {[r[2] for r in runs]} | cost mean {statistics.mean(costs):>10.0f} worst {max(costs):>10.0f} "
              f"| wall {max(r[4] for r in runs):.1f}s", flush=True)
    print(f"TOTAL mean cost {sum(tot):.0f}")


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if "=" not in x]
    main(float(a[0]) if a else 15.0, int(a[1]) if len(a) > 1 else 4, [x for x in sys.argv[1:] if "=" in x])
