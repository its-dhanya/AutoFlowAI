"""Benchmark the CP-SAT scheduler at increasing scale.

Run from the repo root:  .venv/bin/python -m bench.bench_scheduler
"""
import sys
import time
from backend.app import scheduler
from bench.gen import generate


def run(sizes=(10, 50, 100, 150, 200), time_limit=10.0):
    print(f"{'orders':>6} {'status':>9} {'solve_s':>8} {'on_time':>8} {'late':>5} {'deferred':>8} {'violations':>10} {'fifo_late':>9}")
    for n in sizes:
        ros, techs, bays, ready = generate(n_ros=n)
        t0 = time.time()
        res = scheduler.solve(ros, techs, bays, ready, time_limit=time_limit)
        dt = time.time() - t0
        sch = res["schedule"]
        viol = scheduler.validate(sch, ros, techs, bays, ready) if sch else ["no solution"]
        late = sum(1 for s in sch.values() if not s["deferred"] and s["late"] > 0)
        dfr = sum(1 for s in sch.values() if s["deferred"])
        fifo = scheduler.fifo_baseline(ros, techs, bays, ready)
        fl = sum(1 for s in fifo.values() if not s["deferred"] and s["late"] > 0)
        print(f"{n:>6} {res['status']:>9} {dt:>8.2f} {len(sch) - late - dfr:>8} {late:>5} {dfr:>8} {len(viol):>10} {fl:>9}")
        sys.stdout.flush()


if __name__ == "__main__":
    run()
