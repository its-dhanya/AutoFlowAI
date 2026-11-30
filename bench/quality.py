"""How good are the plans? Compare, on several random datasets per size:
  fifo      first-come-first-served (the demo's baseline)
  greedy    priority-aware multi-start greedy (roughly a sensible service advisor)
  s5 / s30  our CP-SAT scheduler at 5 s (replan budget) and 30 s (full-plan budget)
  ref       the same scheduler given 60 seconds (best plan we can find; the yardstick for "how close")

Run from the repo root:  .venv/bin/python -m bench.quality [sizes] [seeds] [ref_seconds]
"""
import statistics
import sys
import time
from backend.app import scheduler as S
from bench.gen import generate

W = {1: 1, 2: 3, 3: 6}


def score(sched, ros):
    by = {r["id"]: r for r in ros}
    done = [(k, v) for k, v in sched.items() if not v["deferred"]]
    return {"deferred": len(sched) - len(done),
            "late": sum(1 for _, v in done if v["late"] > 0),
            "wlate": sum(W[by[k]["urgency"]] * v["late"] for k, v in done)}


def greedy_sched(ros, techs, bays, ready):
    by = {r["id"]: r for r in ros}
    out = {}
    for k, h in S.best_greedy(ros, techs, bays, ready).items():
        if h["deferred"]:
            out[k] = {"deferred": True, "late": 0}
        else:
            e = h["start"] + by[k]["duration"]
            out[k] = {"deferred": False, "tech": h["tech"], "bay": h["bay"], "start": h["start"], "end": e,
                      "late": max(0, e - by[k]["promised"])}
    return out


def main(sizes=(50, 100, 150), seeds=(1, 2, 3), ref_s=60.0):
    rows = []
    for n in sizes:
        for sd in seeds:
            ros, techs, bays, ready = generate(n_ros=n, seed=sd)
            res = {"fifo": S.fifo_baseline(ros, techs, bays, ready), "greedy": greedy_sched(ros, techs, bays, ready)}
            for name, tl in (("s5", 5.0), ("s30", 30.0), ("ref", ref_s)):
                t = time.time()
                res[name] = S.solve(ros, techs, bays, ready, time_limit=tl)["schedule"]
                assert S.validate(res[name], ros, techs, bays, ready) == [], name
            row = {k: score(v, ros) for k, v in res.items()}
            rows.append((n, sd, row))
            print(n, sd, "  ".join(f"{k}: def {v['deferred']} late {v['late']} wlate {v['wlate']}" for k, v in row.items()),
                  flush=True)
    print("\nAverages (deferred / late jobs / weighted lateness)")
    for n in sizes:
        part = [r for m, _, r in rows if m == n]
        line = []
        for k in ("fifo", "greedy", "s5", "s30", "ref"):
            avg = lambda f: statistics.mean(r[k][f] for r in part)
            line.append(f"{k:>6}: {avg('deferred'):4.1f} / {avg('late'):5.1f} / {avg('wlate'):8.0f}")
        print(f"{n:>4} orders  " + "   ".join(line), flush=True)


if __name__ == "__main__":
    a = sys.argv[1:]
    main(tuple(int(x) for x in a[0].split(",")) if a else (50, 100, 150),
         tuple(int(x) for x in a[1].split(",")) if len(a) > 1 else (1, 2, 3),
         float(a[2]) if len(a) > 2 else 60.0)
