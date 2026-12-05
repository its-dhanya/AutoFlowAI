"""Z3 verification: accepts real plans, and names the exact rule when a plan is tampered with."""
import copy
from backend.app import orchestrator as O, scheduler as S, verify as V
from backend.app.data import seed
from data.tools.load_dataset import load, scheduler_inputs


def _demo_plan():
    O.reset()
    return O.plan("balanced")


def test_demo_plans_are_formally_verified():
    for policy in ("fastest", "cheapest", "balanced"):
        O.reset()
        v = O.plan(policy)["verification"]
        assert v["verified"], v["failed"]
        assert v["engine"].startswith("Z3") and v["rules_checked"] > 30
        assert v["deferrals_improvable"] == []


def test_schedule_tampering_is_caught_with_the_rule_named():
    O.reset()
    s = O.STATE
    p = O.plan("balanced")
    ros, techs, bays, ready = s["ros"], s["techs"], s["bays"], p["ready"]
    base = p["schedule"]
    done = [k for k, v in base.items() if not v["deferred"]]
    a = done[0]
    # 1. wrong skill
    bad = copy.deepcopy(base)
    lacking = next(t for t, v in techs.items() if ros_skill(ros, a) not in v["skills"])
    bad[a]["tech"] = lacking
    r = V.verify_schedule(bad, ros, techs, bays, ready)
    assert not r["ok"] and any(f.startswith("skill|" + a) for f in r["failed"])
    # 2. double-booked bay: put another job on the same bay at the same time
    b = done[1]
    bad = copy.deepcopy(base)
    bad[b].update(bay=base[a]["bay"], start=base[a]["start"], end=base[a]["start"] + ros_dur(ros, b))
    r = V.verify_schedule(bad, ros, techs, bays, ready)
    assert not r["ok"] and r["failed"]
    # 3. starts before the part arrives
    bad = copy.deepcopy(base)
    late_ready = dict(ready); late_ready[a] = base[a]["start"] + 30
    r = V.verify_schedule(bad, ros, techs, bays, late_ready)
    assert not r["ok"] and f"ready|{a}" in r["failed"]
    # 4. outside shift
    bad = copy.deepcopy(base)
    bad[a].update(start=-100, end=-100 + ros_dur(ros, a))
    r = V.verify_schedule(bad, ros, techs, bays, ready)
    assert any(f.startswith("shift|" + a) for f in r["failed"])


def ros_skill(ros, i):
    return next(r["skill"] for r in ros if r["id"] == i)


def ros_dur(ros, i):
    return next(r["duration"] for r in ros if r["id"] == i)


def test_sourcing_tampering_is_caught():
    O.reset()
    s = O.STATE
    det = O.shortage.detect(s)
    res = [O.sourcing.source_group(s, g, "balanced") for g in det["groups"]]
    ready = {r["id"]: 0 for r in s["ros"]}
    for g, r in zip(det["groups"], res):
        for a in r["alloc"]:
            ready[a["ro"]] = max(ready[a["ro"]], a["eta"])
    assert V.verify_sourcing(s, det["groups"], res, ready)["ok"]
    bad = copy.deepcopy(res)
    bad[0]["lines"][0]["qty"] += 50            # more than the dealer has
    r = V.verify_sourcing(s, det["groups"], bad, ready)
    assert not r["ok"] and any(f.startswith("stock|") for f in r["failed"])
    bad = copy.deepcopy(res)
    bad[0]["alloc"][0]["part"] = "OIL-1"       # a part that does not fit that vehicle
    r = V.verify_sourcing(s, det["groups"], bad, ready)
    assert any(f.startswith("fit|OIL-1") for f in r["failed"])


def test_deferral_audit_finds_a_missed_slot_and_clears_justified_ones():
    ds = load()
    ros, techs, bays, ready = scheduler_inputs(ds, "D4", range(0, 2))
    res = S.solve(ros, techs, bays, ready, time_limit=5.0)
    sched = copy.deepcopy(res["schedule"])
    assert V.verify_schedule(sched, ros, techs, bays, ready)["ok"]
    victim = next(k for k, v in sched.items() if not v["deferred"])
    sched[victim] = {"deferred": True}        # pretend the solver gave up on a job that clearly fits
    audit = V.audit_deferrals(sched, ros, techs, bays, ready)
    hit = next(a for a in audit if a["ro"] == victim)
    assert hit["justified"] is False and "witness" in hit


def test_real_dataset_plan_is_verified():
    ds = load()
    ros, techs, bays, ready = scheduler_inputs(ds, "D2", range(0, 2))
    res = S.solve(ros, techs, bays, ready, time_limit=5.0)
    r = V.verify_schedule(res["schedule"], ros, techs, bays, ready)
    assert r["ok"], r["failed"][:5]
    assert r["rules_checked"] > 500


def test_unknown_technician_is_a_violation_not_a_crash():
    O.reset()
    s = O.STATE
    p = O.plan("balanced")
    bad = copy.deepcopy(p["schedule"])
    a = next(k for k, v in bad.items() if not v["deferred"])
    bad[a]["tech"] = "T99"
    r = V.verify_schedule(bad, s["ros"], s["techs"], s["bays"], p["ready"])
    assert not r["ok"] and any(f.startswith("unknown-resource|" + a) for f in r["failed"])
