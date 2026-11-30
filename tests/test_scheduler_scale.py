import copy
from backend.app import scheduler as S
from bench.gen import generate


def _late(sched):
    return sum(1 for v in sched.values() if not v["deferred"] and v["late"] > 0)


def test_multi_day_schedule_is_valid_and_beats_fifo():
    ros, techs, bays, ready = generate(n_ros=100)
    res = S.solve(ros, techs, bays, ready, time_limit=4)
    sched = res["schedule"]
    assert res["days"] == 2 and len(sched) == 100
    assert S.validate(sched, ros, techs, bays, ready) == []
    assert sum(v["deferred"] for v in sched.values()) <= 5
    assert _late(sched) < _late(S.fifo_baseline(ros, techs, bays, ready))


def test_greedy_start_is_valid():
    ros, techs, bays, ready = generate(n_ros=60)
    g = S.greedy(ros, techs, bays, ready)
    sched = {k: ({"deferred": True} if v["deferred"] else
                 {**v, "end": v["start"] + next(r["duration"] for r in ros if r["id"] == k), "late": 0})
             for k, v in g.items()}
    assert S.validate(sched, ros, techs, bays, ready) == []


def test_replan_with_warm_start_moves_only_affected_jobs():
    ros, techs, bays, ready = generate(n_ros=30)
    before = S.solve(ros, techs, bays, ready, time_limit=3)["schedule"]
    absent = copy.deepcopy(techs)
    absent["T1"]["available_until"] = 240
    after = S.solve(ros, absent, bays, ready, prev=before, time_limit=3)["schedule"]
    assert S.validate(after, ros, absent, bays, ready) == []
    affected = {k for k, v in before.items() if v["tech"] == "T1" and v["end"] > 240}
    moved = {k for k in before if (before[k]["tech"], before[k]["bay"], before[k]["start"]) !=
             (after[k]["tech"], after[k]["bay"], after[k]["start"])}
    assert len(moved) <= len(affected) + 3


def test_validator_catches_work_outside_shift():
    ros, techs, bays, ready = generate(n_ros=5)
    ro = ros[0]
    bay = S.eligible_bays(ro, bays)[0]
    tech = S.eligible_techs(ro, techs)[0]
    end_of_shift = S.shifts(techs[tech])[0][1]
    bad = {ro["id"]: {"deferred": False, "tech": tech, "bay": bay, "start": end_of_shift - 10,
                      "end": end_of_shift - 10 + ro["duration"], "late": 0}}
    assert any("outside shift" in v for v in S.validate(bad, ros, techs, bays, ready))


def test_deterministic_mode_is_reproducible():
    ros, techs, bays, ready = generate(n_ros=60)
    a = S.solve(ros, techs, bays, ready, time_limit=3, deterministic=True)["schedule"]
    b = S.solve(ros, techs, bays, ready, time_limit=3, deterministic=True)["schedule"]
    assert a == b and S.validate(a, ros, techs, bays, ready) == []


def test_every_bay_assignment_is_conflict_free_at_scale():
    ros, techs, bays, ready = generate(n_ros=150)
    sched = S.solve(ros, techs, bays, ready, time_limit=5)["schedule"]
    assert S.validate(sched, ros, techs, bays, ready) == []
    assert all(v["bay"] in bays for v in sched.values() if not v["deferred"])
