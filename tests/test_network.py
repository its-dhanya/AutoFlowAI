"""The read-only network view: every dealer's shortages against the other dealers' spare stock."""
import pytest
from backend.app import orchestrator as O


@pytest.fixture(autouse=True)
def _restore_demo_state():
    yield
    O.reset(source="demo")
    O._NETWORK.clear()


def test_network_overview_is_consistent():
    O.reset(source="dataset", day=0)
    n = O.network_overview()
    assert {d["id"] for d in n["dealers"]} == {"D1", "D2", "D3", "D4", "D5"}
    t = n["totals"]
    assert t["parts"] == len(n["parts"]) == t["no_supply"] + t["contested"] + t["partial"] + t["covered"]
    assert t["blocked"] == sum(d["blocked"] for d in n["dealers"])
    for p in n["parts"]:
        assert p["need"] == sum(r["short"] for r in p["recipients"]) > 0
        assert p["spare"] == sum(x["spare"] for x in p["donors"])
        assert not {r["dealer"] for r in p["recipients"]} & {x["dealer"] for x in p["donors"]}
        if p["status"] == "covered":
            assert p["spare"] >= p["need"]
        if p["status"] == "no_supply":
            assert p["spare"] == 0


def test_network_overview_leaves_the_planned_state_alone():
    st = O.reset(source="dataset", day=0)
    key = next(iter(st["inv"]))
    before = (len(st["ros"]), O.sources.ACTIVE["dealer"], dict(st["inv"][key]))
    O.network_overview()
    assert (len(O.STATE["ros"]), O.sources.ACTIVE["dealer"], dict(O.STATE["inv"][key])) == before
