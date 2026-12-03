"""Integrity checks for the generated dataset (data/generated) and a real scheduler run on it."""
import collections
from backend.app import scheduler as S
from data.tools.load_dataset import load, scheduler_inputs

ds = load()


def ids(name, col):
    return {r[col] for r in ds[name]}


def test_foreign_keys():
    dealers = ids("dealers", "dealer_id")
    for tbl in ("technicians", "bays", "repair_orders", "vehicles"):
        assert {r.get("dealer_id") or r["home_dealer_id"] for r in ds[tbl]} <= dealers
    assert ids("dealer_inventory", "location_id") <= dealers
    parts, ros, veh = ids("parts", "part_id"), ids("repair_orders", "ro_id"), ids("vehicles", "vehicle_id")
    assert ids("dealer_inventory", "part_id") <= parts and ids("ro_parts", "part_id") <= parts
    assert ids("ro_parts", "ro_id") <= ros and ids("part_fitment", "part_id") == parts
    assert {r["vehicle_id"] for r in ds["repair_orders"]} <= veh
    assert {r["part_a"] for r in ds["interchange"]} | {r["part_b"] for r in ds["interchange"]} <= parts


def test_team_design_numbers():
    parts = ds["parts"]
    assert sum(p["scope"] == "common" for p in parts) == 100
    uniq = collections.Counter(p["unique_to_dealer"] for p in parts if p["scope"] == "unique")
    assert dict(uniq) == {"D1": 50, "D2": 50, "D3": 45, "D4": 30, "D5": 25}
    per = collections.Counter(r["location_id"] for r in ds["dealer_inventory"])
    assert [per[d] for d in ("D1", "D2", "D3", "D4", "D5")] == [150, 150, 145, 130, 125]


def test_required_parts_fit_the_vehicle():
    veh = {v["vehicle_id"]: v for v in ds["vehicles"]}
    ro_vehicle = {r["ro_id"]: veh[r["vehicle_id"]] for r in ds["repair_orders"]}
    fit = collections.defaultdict(list)
    for f in ds["part_fitment"]:
        fit[f["part_id"]].append((f["make"], f["model"], int(f["year_from"]), int(f["year_to"])))
    for l in ds["ro_parts"]:
        v = ro_vehicle[l["ro_id"]]
        assert any(m == v["make"] and mo == v["model"] and a <= int(v["year"]) <= b for m, mo, a, b in fit[l["part_id"]]), l


def test_every_dealer_covers_every_skill_and_bay_type():
    for d in ids("dealers", "dealer_id") - {"WH"}:
        skills = {s for t in ds["technicians"] if t["dealer_id"] == d for s in t["skills"].split("|")}
        assert {"brakes", "suspension", "general", "engine", "electrical", "ac", "alignment"} <= skills
        assert {b["bay_type"] for b in ds["bays"] if b["dealer_id"] == d} == {"lift", "general", "alignment"}


def test_scheduler_runs_on_the_generated_dealer_day():
    ros, techs, bays, ready = scheduler_inputs(ds, "D1", range(0, 2))
    assert len(ros) > 60
    res = S.solve(ros, techs, bays, ready, time_limit=5.0, deterministic=False)
    assert S.validate(res["schedule"], ros, techs, bays, ready) == []
    done = [v for v in res["schedule"].values() if not v["deferred"]]
    assert len(done) >= 0.9 * len(ros)
