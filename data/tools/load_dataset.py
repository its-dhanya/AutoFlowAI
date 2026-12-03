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


def scheduler_inputs(ds, dealer, days):
    """(ros, techs, bays, ready) for one dealer over the given day indexes, in the scheduler's format."""
    days = list(days)
    last = max(days) + 1
    techs = {}
    for t in ds["technicians"]:
        if t["dealer_id"] == dealer:
            techs[t["tech_id"]] = {"name": t["name"], "skills": t["skills"].split("|"),
                                   "shifts": [(d * DAY + int(t["shift_start_min"]), d * DAY + int(t["shift_end_min"])) for d in range(last)]}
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
