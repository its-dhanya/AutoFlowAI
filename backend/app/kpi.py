from .data import DAY_END
from .scheduler import W, _tech_window


def compute(sched, ros, techs, bays, ready, sourcing_cost, solve_ms, short_ros):
    by = {r["id"]: r for r in ros}
    done = [(i, s) for i, s in sched.items() if not s["deferred"]]
    late = [s["late"] for _, s in done]
    waits = [ready[i] for i in short_ros if ready.get(i) is not None]
    tech_avail = sum(max(0, min(_tech_window(t)[1], DAY_END) - _tech_window(t)[0]) for t in techs.values())
    work = sum(by[i]["duration"] for i, _ in done)
    n = len(ros)
    return {
        "repair_orders": n, "scheduled": len(done), "deferred": n - len(done),
        "on_time": sum(1 for x in late if x == 0), "late_orders": sum(1 for x in late if x > 0),
        "total_lateness_min": sum(late),
        "weighted_lateness": sum(W[by[i]["urgency"]] * s["late"] for i, s in done),
        "avg_turnaround_min": round(sum(s["end"] for _, s in done) / len(done), 1) if done else None,
        "avg_parts_wait_min": round(sum(waits) / len(waits), 1) if waits else 0,
        "tech_utilization_pct": round(100 * work / tech_avail, 1) if tech_avail else 0,
        "bay_utilization_pct": round(100 * work / (len(bays) * DAY_END), 1),
        "sourcing_cost": sourcing_cost, "recovery_time_ms": solve_ms,
    }
