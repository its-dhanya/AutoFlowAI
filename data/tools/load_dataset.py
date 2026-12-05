"""Read data/generated/*.csv into the shapes the scheduler and the sourcing code already use.

    from data.tools.load_dataset import load, scheduler_inputs
    ds = load()
    ros, techs, bays, ready = scheduler_inputs(ds, "D1", days=range(0, 3))
"""
import csv
import os

DIR = os.path.join(os.path.dirname(__file__), "..", "generated")
DAY = 1440


def table(name):
    with open(os.path.join(DIR, name + ".csv"), newline="") as f:
        return list(csv.DictReader(f))


def load():
    return {n: table(n) for n in ("dealers", "technicians", "bays", "vehicles", "parts", "part_fitment", "interchange",
                                  "dealer_inventory", "transfer_matrix", "repair_orders", "ro_parts", "disruptions",
                                  "history_orders")}


def scheduler_inputs(ds, dealer, days, known_absences=True):
    """(ros, techs, bays, ready) for one dealer over the given day indexes, in the scheduler's format.

    known_absences: technician absences announced in advance (surprise = 0) are taken out of the shifts, as a
    planner would. Surprise events, bay breakdowns and part delays are left for the live replanning demo."""
    days = sorted(set(days))
    off = {}
    if known_absences:
        for e in ds["disruptions"]:
            if e["period"] == "upcoming" and e["dealer_id"] == dealer and e["type"] == "tech_absent" and e["surprise"] == "0":
                d, a = int(e["day_index"]), int(e["start_min"])
                off.setdefault((e["target_id"], d), []).append((a, a + int(e["duration_min"])))
    techs = {}
    for t in ds["technicians"]:
        if t["dealer_id"] == dealer:
            sh = []
            for d in days:   # only the requested days, so the solver does not plan (or budget) empty days
                a, b = int(t["shift_start_min"]), int(t["shift_end_min"])
                for x, y in sorted(off.get((t["tech_id"], d), [])):   # cut the absence out of the shift
                    if x > a:
                        sh.append((d * DAY + a, d * DAY + min(b, x)))
                    a = max(a, y)
                if b > a:
                    sh.append((d * DAY + a, d * DAY + b))
            techs[t["tech_id"]] = {"name": t["name"], "skills": t["skills"].split("|"), "shifts": sh}
    bays = {b["bay_id"]: {"name": b["bay_id"], "type": b["bay_type"]} for b in ds["bays"] if b["dealer_id"] == dealer}
    ros, ready = [], {}
    for r in ds["repair_orders"]:
        if r["dealer_id"] != dealer or int(r["day_index"]) not in days:
            continue
        d = int(r["day_index"])
        ros.append({"id": r["ro_id"], "job": r["job"], "skill": r["skill"], "duration": int(r["duration_min"]),
                    "bay_types": r["bay_types"].split("|"), "urgency": int(r["urgency_1to3"]),
                    "promised": d * DAY + int(r["promised_min"]), "day": d})
        ready[r["ro_id"]] = d * DAY + int(r["arrival_min"])
    return ros, techs, bays, ready
