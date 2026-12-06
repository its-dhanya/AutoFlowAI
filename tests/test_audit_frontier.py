"""The audit trail, the price-of-lateness frontier and the what-if result the assistant's action card relies on."""
import pytest
from backend.app import assistant, orchestrator as O


@pytest.fixture(autouse=True)
def _restore_demo_state():
    yield
    O.reset(source="demo")


def test_audit_records_approval_disruption_and_replan_once_each():
    O.reset(source="dataset", day=0)
    O.approve("balanced")
    O.disrupt("transfer_delay", {"minutes": 60})
    O.approve_pending()
    assert [a["kind"] for a in O.STATE["audit"]] == ["approved", "disruption", "replan"]
    assert all(a["at"] and a["text"] for a in O.STATE["audit"])


def test_sourcing_decision_frontier_is_non_dominated():
    O.reset(source="dataset", day=0)
    d = O.recovery()["plans"]["balanced"]["sourcing_decision"]
    f = d["frontier"]
    assert f, "the planner evaluated source mixes, so there is a frontier"
    for p in f:
        assert not any(q is not p and q["parts_rs"] <= p["parts_rs"] and q["lateness_pts"] <= p["lateness_pts"]
                       and q["deferred"] <= p["deferred"] for q in f)


def test_what_if_names_the_transfer_it_simulated():
    O.reset(source="dataset", day=0)
    O.approve("balanced")
    r = assistant.what_if_transfer_delay(120)
    assert r["minutes"] == 120 and r["dealer"] and r["part"]
    # the same transfer can then be applied for real
    O.disrupt("transfer_delay", {"dealer": r["dealer"], "part": r["part"], "minutes": r["minutes"]})
