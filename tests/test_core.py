from backend.app import orchestrator as O, parts, scheduler, shortage
from backend.app.data import seed


def setup_function(_):
    O.reset()


def test_shortages_detected_and_shared():
    d = shortage.detect(O.STATE)
    g = {x["part"]: x for x in d["groups"]}
    assert g["BP-100"]["short_qty"] == 2 and g["BP-100"]["shared"] and g["BP-100"]["severity"] == "critical"
    assert set(d["blocked"]) == {"RO-1003", "RO-1005", "RO-1006"}


def test_compatibility_is_structured():
    offers, rej = parts.find_offers(O.STATE, "BP-100", [{"make": "Maruti", "model": "Baleno", "year": 2020}])
    assert {(o["dealer"], o["part"]) for o in offers} == {("D2", "BP-100"), ("D4", "BP-101"), ("D5", "BP-100")}
    reasons = " ".join(r["reason"] for r in rej)
    assert "Swift only" not in reasons and "does not fit" in reasons and "No available stock" in reasons  # BP-102 (Swift) / D3 reserved
    offers, rej = parts.find_offers(O.STATE, "ALT-200", [{"make": "Hyundai", "model": "Creta", "year": 2020}])
    assert all(o["part"] != "ALT-201" for o in offers) and any("Not an approved" in r["reason"] for r in rej)


def test_plans_respect_constraints_and_beat_baseline():
    r = O.recovery()
    for p in r["plans"].values():
        assert p["violations"] == [] and p["kpis"]["deferred"] == 0
    assert r["plans"]["balanced"]["kpis"]["weighted_lateness"] <= r["baseline"]["kpis"]["weighted_lateness"]
    assert r["plans"]["fastest"]["kpis"]["avg_parts_wait_min"] <= r["plans"]["cheapest"]["kpis"]["avg_parts_wait_min"]
    assert r["plans"]["cheapest"]["kpis"]["sourcing_cost"] <= r["plans"]["fastest"]["kpis"]["sourcing_cost"]


def test_validator_catches_double_booking():
    s = O.STATE
    bad = {"RO-1001": {"deferred": False, "tech": "T1", "bay": "B4", "start": 0, "end": 45, "late": 0},
           "RO-1002": {"deferred": False, "tech": "T1", "bay": "B1", "start": 30, "end": 180, "late": 0}}
    assert any("double-booked" in v for v in scheduler.validate(bad, s["ros"], s["techs"], s["bays"], {"RO-1001": 0, "RO-1002": 0}))


def test_disruptions_replan_feasibly():
    for kind in ("transfer_delay", "part_unavailable", "technician_absent"):
        O.reset(); O.approve("balanced")
        d = O.disrupt(kind, {"minutes": 240, "from": 0})
        assert d["violations"] == [] and d["proposal"]["kpis"]["deferred"] == 0, kind
        O.approve_pending()


def test_infeasible_when_network_has_no_supply():
    O.reset()
    for k in list(O.STATE["inv"]):
        if k[0] != "D1": O.STATE["inv"][k]["damaged"] = O.STATE["inv"][k]["on_hand"]
    r = O.plan("balanced")
    assert not r["sourcing"][0]["feasible"] and r["kpis"]["deferred"] >= 2
