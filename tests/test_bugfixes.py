"""Regression tests for bugs found in review."""
import copy
import pytest
from fastapi.testclient import TestClient
from backend.app import orchestrator as O, scheduler as S
from backend.app.main import app
from bench.gen import generate
from data.tools.load_dataset import load, scheduler_inputs

c = TestClient(app)


def _reserved():
    return {k: v["reserved"] for k, v in O.STATE["inv"].items()}


def test_approving_twice_does_not_reserve_stock_twice():
    O.reset()
    before = _reserved()
    O.approve("balanced")
    once = _reserved()
    O.approve("balanced")
    assert _reserved() == once and once != before
    O.approve("cheapest")                      # switching plan releases the old reservations
    O.release_approved()
    assert _reserved() == before


def test_bad_disruption_requests_do_not_lose_the_approved_plan():
    O.reset()
    O.approve("balanced")
    keep = (copy.deepcopy(O.STATE["approved"]), _reserved())
    for body in ({"kind": "technician_absent", "tech": "T99"},
                 {"kind": "transfer_delay", "dealer": "D9"},
                 {"kind": "transfer_delay", "minutes": -500},
                 {"kind": "part_unavailable", "dealer": "D2", "part": "NOPE"},
                 {"kind": "meteor"}):
        r = c.post("/api/disruption", json=body)
        assert r.status_code == 409, (body, r.status_code)
        assert (O.STATE["approved"], _reserved()) == keep, body


def test_unknown_policy_and_bad_weights_are_rejected_cleanly():
    O.reset()
    assert c.post("/api/recovery/approve", json={"policy": "yolo"}).status_code == 409
    assert c.post("/api/recovery/plan", json={"weights": {"balanced": {"eta": -1, "cost": 1, "rel": 1}}}).status_code == 422
    assert c.post("/api/recovery/plan", json={"weights": {"balanced": {"eta": 1}}}).status_code == 422


def test_replans_are_not_replaced_by_a_reshuffled_greedy_plan():
    ros, techs, bays, ready = generate(n_ros=60, seed=4)
    first = S.solve(ros, techs, bays, ready, time_limit=3.0)
    again = S.solve(ros, techs, bays, ready, prev=first["schedule"], time_limit=3.0)
    assert again["status"] != "GREEDY_FALLBACK"


def test_full_plans_are_never_worse_than_greedy():
    ros, techs, bays, ready = generate(n_ros=150, seed=1)
    res = S.solve(ros, techs, bays, ready, time_limit=1.0)   # deliberately starved
    assert S.validate(res["schedule"], ros, techs, bays, ready) == []
    assert S.plan_cost(res["schedule"], ros) <= S.plan_cost(S._greedy_plan(ros, techs, bays, ready), ros)


def test_greedy_plans_are_always_valid():
    for sd in range(6):
        ros, techs, bays, ready = generate(n_ros=150, seed=sd)
        g = S._greedy_plan(ros, techs, bays, ready)
        assert S.validate(g, ros, techs, bays, ready) == []


def test_loader_applies_announced_absences_and_only_requested_days():
    ds = load()
    ev = next(e for e in ds["disruptions"] if e["period"] == "upcoming" and e["type"] == "tech_absent" and e["surprise"] == "0")
    d, tid = int(ev["day_index"]), ev["target_id"]
    ros, techs, bays, ready = scheduler_inputs(ds, ev["dealer_id"], [d])
    a, dur = d * 1440 + int(ev["start_min"]), int(ev["duration_min"])
    assert all(e <= a or s >= a + dur for s, e in techs[tid]["shifts"])
    assert all(s // 1440 == d for t in techs.values() for s, _ in t["shifts"])
    _, raw, _, _ = scheduler_inputs(ds, ev["dealer_id"], [d], known_absences=False)
    assert sum(e - s for s, e in raw[tid]["shifts"]) > sum(e - s for s, e in techs[tid]["shifts"])


def test_part_delays_name_the_repair_order_and_the_part():
    ds = load()
    ros = {r["ro_id"] for r in ds["repair_orders"]}
    lines = {(l["ro_id"], l["part_id"]) for l in ds["ro_parts"]}
    pd = [e for e in ds["disruptions"] if e["type"] == "part_delayed"]
    assert pd and all(e["target_id"] in ros and (e["target_id"], e["part_id"]) in lines for e in pd)


def test_full_plans_respect_their_time_limit():
    # the greedy floor used to be built after the solver had used the whole budget (+1.8 s on this week)
    import time
    ros, techs, bays, ready = scheduler_inputs(load(), "D1", range(0, 5), known_absences=False)
    t0 = time.time()
    res = S.solve(ros, techs, bays, ready, time_limit=6.0)
    assert time.time() - t0 < 6.0 + 0.8
    assert S.validate(res["schedule"], ros, techs, bays, ready) == []


def test_repair_pass_keeps_plans_valid_and_never_worse():
    ros, techs, bays, ready = scheduler_inputs(load(), "D1", range(3, 5), known_absences=False)
    base = S._greedy_plan(ros, techs, bays, ready)
    out, _ = S._repair(ros, techs, bays, ready, base, 3.0)
    assert S.validate(out, ros, techs, bays, ready) == []
    assert S.plan_cost(out, ros) <= S.plan_cost(base, ros)


def test_deferrals_say_why_and_end_of_week_ones_are_carry_overs():
    ros, techs, bays, ready = scheduler_inputs(load(), "D1", range(0, 5), known_absences=False)
    ready = dict(ready)
    ready[ros[0]["id"]] = None                      # this one has no part source at all
    res = S.solve(ros, techs, bays, ready, time_limit=4.0)
    sc = res["schedule"]
    assert sc[ros[0]["id"]]["reason"] == "waiting_parts"
    carried = [v for v in sc.values() if v.get("reason") == "carried_over"]
    assert carried and all(v["label"] == "Carried to next week" for v in carried)
    assert all(v.get("reason") for v in sc.values() if v["deferred"])
    day0 = {k: {**t, "shifts": [x for x in S.shifts(t) if x[0] < 1440], "available_until": None} for k, t in techs.items()}
    r0 = [r for r in ros if ready[r["id"]] is not None and ready[r["id"]] < 1440]
    one_day = S.annotate_deferrals({r["id"]: {"deferred": True} for r in r0}, r0, day0, bays, ready)
    assert {v["label"] for v in one_day.values()} == {"Carried to tomorrow"}
    three = S.fifo_baseline(*generate(n_ros=150, seed=1))   # the bench generator spans 3 days
    assert {v["label"] for v in three.values() if v.get("reason") == "carried_over"} <= {"Carried to next working day"}


def test_schedule_aware_sourcing_is_never_worse_than_either_pure_policy():
    O.reset()
    r = O.recovery()
    sd = r["plans"]["balanced"]["sourcing_decision"]
    assert sd["search"] == "exhaustive" and sd["options_evaluated"] >= 2
    for v in sd["versus"].values():
        assert (sd["chosen"]["deferred"], sd["chosen"]["total_rs"]) <= (v["deferred"], v["total_rs"])
    b = r["plans"]["balanced"]
    assert b["verification"]["verified"] and b["violations"] == []
    # the final plan's real total also beats each pure policy's real total
    tot = lambda p: p["kpis"]["sourcing_cost"] + O.LATE_RS_PER_MIN * S.plan_cost(p["schedule"], O.STATE["ros"])
    assert tot(b) <= min(tot(r["plans"]["fastest"]), tot(r["plans"]["cheapest"]))


def test_schedule_aware_takes_the_cheaper_part_when_its_lateness_is_free():
    # make the brake jobs' deadlines generous: an early brake pad buys nothing, so the cheaper slow one must win
    O.reset()
    for ro in O.STATE["ros"]:
        if ro["id"] in ("RO-1003", "RO-1006"):
            ro["promised"] = 600
    b = O.plan("balanced")
    f = O.plan("fastest")
    bp = next(x for x in b["sourcing"] if x["part"] == "BP-100")
    assert bp["metrics"]["cost"] < next(x for x in f["sourcing"] if x["part"] == "BP-100")["metrics"]["cost"]
    assert b["kpis"]["weighted_lateness"] == f["kpis"]["weighted_lateness"]
    O.reset()
