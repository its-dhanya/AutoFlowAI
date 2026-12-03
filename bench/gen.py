"""Scale-test data for the scheduler: N repair orders spread over several workdays.

Placeholder for benchmarking only, until the calibrated dataset generator lands.
Times are minutes since 08:00 on day 0; each day is 1440 minutes, and the workday runs 0-600 (08:00-18:00).
"""
import math
import random

DAY = 1440
JOBS = [  # (job, skill, duration_min, bay_types, weight)
    ("Oil service", "general", 45, ["general", "lift"], 18),
    ("Front brake pads", "brakes", 90, ["lift"], 14),
    ("Brake disc replacement", "brakes", 120, ["lift"], 6),
    ("Front strut replacement", "suspension", 150, ["lift"], 6),
    ("Wheel alignment", "alignment", 60, ["alignment"], 10),
    ("Battery replacement", "electrical", 45, ["general", "lift"], 8),
    ("Alternator replacement", "electrical", 120, ["general", "lift"], 5),
    ("AC gas refill", "ac", 60, ["general"], 7),
    ("AC compressor", "ac", 180, ["general", "lift"], 3),
    ("Engine tune-up", "engine", 150, ["general", "lift"], 8),
    ("Clutch replacement", "engine", 240, ["lift"], 4),
    ("General inspection", "general", 60, ["general", "lift"], 11),
]
SKILL_SETS = [["brakes", "suspension", "general"], ["brakes", "engine", "general"], ["electrical", "ac", "general"],
              ["engine", "suspension", "alignment"], ["electrical", "general", "ac"], ["alignment", "general", "brakes"]]
SHIFTS = [(0, 540), (60, 600), (0, 480), (120, 600)]


def generate(n_ros=150, n_techs=15, n_bays=10, seed=42, blocked_share=0.15):
    rnd = random.Random(seed)
    days = max(1, math.ceil(n_ros / 50))
    techs = {}
    for k in range(n_techs):
        st, en = SHIFTS[k % len(SHIFTS)]
        techs[f"T{k+1}"] = {"name": f"Tech {k+1}", "skills": SKILL_SETS[k % len(SKILL_SETS)],
                            "shifts": [(d * DAY + st, d * DAY + en) for d in range(days)]}
    types = ["lift"] * max(1, n_bays // 2) + ["general"] * max(1, n_bays * 3 // 10)
    types += ["alignment"] * max(1, n_bays - len(types))
    bays = {f"B{k+1}": {"name": f"Bay {k+1}", "type": t} for k, t in enumerate(types[:n_bays])}
    ros, ready = [], {}
    for k in range(n_ros):
        job, skill, dur, bt, _ = rnd.choices(JOBS, weights=[j[4] for j in JOBS])[0]
        day = k * days // n_ros
        urg = rnd.choices([1, 2, 3], weights=[60, 30, 10])[0]
        slack = {1: rnd.randint(240, 540), 2: rnd.randint(150, 360), 3: rnd.randint(90, 240)}[urg]
        rid = f"RO-{2000 + k}"
        r = day * DAY + (rnd.randint(30, 300) if rnd.random() < blocked_share else 0)
        ready[rid] = r
        ros.append({"id": rid, "job": job, "skill": skill, "duration": dur, "bay_types": bt, "urgency": urg,
                    "promised": min(day * DAY + 600, r + dur + slack), "day": day})
    return ros, techs, bays, ready
