"""Recovery and sourcing on the synthetic dataset: from the CSVs and from the database (a local SQLite copy of
the PostgreSQL schema, loaded with the same CSVs through the ingestion code), including live simulator orders."""
import random
from datetime import datetime

import pytest
from sqlalchemy import create_engine, insert

from backend.app import data, orchestrator as O, sources, scheduler as S, shortage
from backend.app.db import connection
from backend.app.db.base import Base
from backend.app.db.ingestion.loader import prepare_ingestion
from backend.app.db.ingestion.schema import TABLE_SPECS
from backend.app.simulator.service import create_live_order


@pytest.fixture(autouse=True)
def back_to_demo():
    yield
    O.reset(source="demo")


@pytest.fixture()
def sqlite_db(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'autoflow.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    plan = prepare_ingestion()
    assert plan.valid
    with engine.begin() as conn:
        for spec in TABLE_SPECS:
            rows = plan.tables[spec.table_name].records
            if rows:
                conn.execute(insert(spec.model.__table__), rows)
    engine.dispose()
    connection.shutdown_database()
    monkeypatch.setenv("DATABASE_URL", url)
    yield url
    connection.shutdown_database()


def test_dataset_day_loads_into_the_shapes_recovery_uses():
    st = O.reset(source="dataset", day=0)
    assert sources.ACTIVE["source"] == "dataset" and sources.ACTIVE["date"] == "2026-12-08"
    assert len(st["ros"]) == 49 and all(r["id"].startswith("RO-U") for r in st["ros"])
    assert data.TRANSFER and data.HOME not in data.TRANSFER and "WH" in data.TRANSFER
    assert "BP-100" not in data.PARTS and len(data.PARTS) > 300          # the demo catalogue is gone
    # every part an order needs is in the catalogue, with fitment, and each order has its car's arrival time
    for r in st["ros"]:
        assert 0 <= r["arrival"] < r["promised"]
        for l in r["parts"]:
            assert l["part"] in data.PARTS
    O.reset(source="demo")
    assert "BP-100" in data.PARTS and data.TRANSFER["D2"]["eta"] == 45   # and switching back restores it


def test_no_job_starts_before_its_car_arrives():
    st = O.reset(source="dataset", day=0)
    det = shortage.detect(st)
    ready = O._ready(st, det, [])
    assert all(ready[r["id"]] == r["arrival"] for r in st["ros"])
    pl = O.plan("fastest")
    assert pl["violations"] == [] and pl["verification"]["verified"]
    by = {r["id"]: r for r in st["ros"]}
    for i, s in pl["schedule"].items():
        if not s["deferred"]:
            assert s["start"] >= by[i]["arrival"]


def test_recovery_runs_on_the_dataset_and_every_plan_verifies():
    O.reset(source="dataset", day=0)
    r = O.recovery()
    for p, pl in r["plans"].items():
        assert pl["violations"] == [], p
        assert pl["verification"]["verified"], (p, pl["verification"]["failed"])
    assert r["baseline"]["violations"] == []


def test_database_source_reads_the_same_day(sqlite_db):
    st = O.reset(source="db", day=0)
    assert sources.ACTIVE["source"] == "db" and sources.ACTIVE["fallback_reason"] is None
    csv = sources.state(sources.rows_from_csv(), "D1", 0)[0]
    assert st["ros"] == csv["ros"] and st["techs"] == csv["techs"] and st["inv"] == csv["inv"]


def test_live_simulator_orders_join_the_floor_and_flag_a_replan(sqlite_db):
    O.reset(source="db", day=0)
    O.approve("fastest")
    assert not O.STATE.get("replan_needed")
    s = connection.get_session_factory()()
    try:   # the simulator picks a random dealer: keep going until it writes one for the home dealer
        rng = random.Random(3)
        for k in range(60):
            got = create_live_order(s, idempotency_key=f"t{k}", now=datetime(2026, 12, 8, 10, 0), rng=rng)
            if got.order.dealer_id == data.HOME:
                break
        live_id = got.order.ro_id
    finally:
        s.close()
    fresh = O.sync_live(force=True)
    assert [r["id"] for r in fresh] == [live_id] and fresh[0]["live"]
    assert live_id in {r["id"] for r in O.STATE["ros"]}
    assert O.STATE["replan_needed"] and any(live_id in e for e in O.STATE["events"])
    assert O.sync_live(force=True) == []                                  # picked up once
    O.approve("fastest")                                                  # the new plan includes it
    assert live_id in O.STATE["schedule"] and not O.STATE["replan_needed"]


def test_unreachable_database_falls_back_to_the_csvs(monkeypatch):
    connection.shutdown_database()
    monkeypatch.setenv("DATABASE_URL", "postgresql+pg8000://nobody:x@127.0.0.1:1/none")
    try:
        st = O.reset(source="db", day=0)
        assert sources.ACTIVE["source"] == "dataset" and sources.ACTIVE["fallback_reason"]
        assert len(st["ros"]) == 49
        assert O.sync_live(force=True) == []
    finally:
        connection.shutdown_database()


def test_dashboard_utilization_comes_from_the_planned_schedule():
    assert O.utilization("D1") is None                      # the demo day is not the dataset's D1
    O.reset(source="dataset", day=0)
    u = O.utilization("D1")
    assert 0 < u["technician_pct"] <= 100 and 0 < u["bay_pct"] <= 100
    assert u["basis"] == "schedule before recovery" and u["repair_orders"] == 49
    u_d2 = O.utilization("D2", wait=True)                            # other dealers: their own day, own stock
    assert u_d2["basis"].startswith("orders as they stand") and 0 < u_d2["technician_pct"] <= 100
    assert u_d2["repair_orders"] > 0
    O.approve("fastest")
    u2 = O.utilization("D1")
    assert u2["basis"] == "approved recovery plan" and u2["scheduled"] == 49


def test_trends_and_day_filter_endpoints(sqlite_db):
    from fastapi.testclient import TestClient
    from backend.app.main import app
    c = TestClient(app)
    t = c.get("/api/analytics/trends", params={"dealer_id": "D1", "days": 14}).json()
    assert len(t["history"]) == 14 and all(d["orders"] == d["on_time"] + d["late"] for d in t["history"])
    assert t["history"][0]["date"] < t["history"][-1]["date"]
    assert {x["type"] for x in t["disruptions"]["by_type"]} >= {"tech_absent"}
    assert c.get("/api/analytics/trends", params={"dealer_id": "NOPE"}).status_code == 404
    r = c.get("/api/repair-orders", params={"dealer_id": "D1", "day_index": 0, "page_size": 100}).json()
    assert r["pagination"]["total"] == 49 and {i["day_index"] for i in r["items"]} == {0}


def test_approving_the_shown_plan_reuses_it():
    import time
    O.reset(source="dataset", day=0)
    shown = O.recovery()["plans"]["fastest"]
    t0 = time.time()
    O.approve("fastest")
    assert time.time() - t0 < 2.0                          # no re-solve
    assert O.STATE["schedule"] == shown["schedule"]
    O.STATE["inv"][("D2", next(iter(data.PARTS)))] = {"on_hand": 1, "reserved": 0, "damaged": 0}
    O.release_approved()
    assert O.STATE["proposals"]["key"] != O._fingerprint(O.STATE)   # stock changed: would re-plan


def test_live_orders_fit_the_working_day(sqlite_db):
    from backend.app.db.models import RepairOrder
    s = connection.get_session_factory()()
    try:
        rng = random.Random(5)
        for k in range(12):
            o = create_live_order(s, idempotency_key=f"late{k}", now=datetime(2026, 12, 5, 17, 50), rng=rng).order
            assert o.arrival_min + o.duration_min <= o.promised_min <= 600
            day0 = s.query(RepairOrder.date).filter(RepairOrder.dealer_id == o.dealer_id,
                                                    RepairOrder.day_index == 0,
                                                    ~RepairOrder.ro_id.like("LIVE-%")).first()
            s.commit()
            assert o.date == day0[0]
    finally:
        s.close()


def test_one_query_dashboard_counts_match_the_separate_ones(sqlite_db):
    from backend.app.db.repositories import dashboard as D
    s = connection.get_session_factory()()
    try:
        for dealer in ("D1", "D3"):
            got = D.get_dashboard_counts(s, dealer)
            assert got["repair_orders"] == D.get_repair_order_counts(s, dealer)
            assert got["inventory"] == D.get_inventory_counts(s, dealer)
            assert got["resources"] == D.get_resource_counts(s, dealer)
            assert got["historical"] == D.get_historical_kpis(s, dealer)
    finally:
        s.close()


def test_recovery_runs_for_any_dealer():
    for dealer in ("D2", "D3", "D4"):   # D3 has an order whose second part has no source anywhere
        st = O.reset(source="dataset", day=0, dealer=dealer)
        assert data.HOME == dealer and sources.ACTIVE["dealer"] == dealer
        assert dealer not in data.TRANSFER and "D1" in data.TRANSFER          # parts now flow to this dealer
        assert st["ros"] and all(r["id"] for r in st["ros"]) and st["techs"] and st["bays"]
        r = O.recovery()
        for p, pl in r["plans"].items():
            assert pl["violations"] == [], (dealer, p)
            assert pl["verification"]["verified"], (dealer, p, pl["verification"]["failed"])
        O.approve("fastest")
        assert O.STATE["approved"] and O.utilization(dealer)["scheduled"] > 0
    assert O.utilization("D1", wait=True)["basis"].startswith("orders as they stand")   # D1 is now the "other" dealer


def test_unknown_dealer_is_refused_and_keeps_the_current_day():
    O.reset(source="dataset", day=0, dealer="D1")
    with pytest.raises(ValueError):
        O.reset(dealer="D9")
    assert data.HOME == "D1" and sources.ACTIVE["dealer"] == "D1" and len(O.STATE["ros"]) == 49


def test_recommended_plan_is_never_dearer_than_the_alternatives():
    for dealer in ("D1", "D2"):
        O.reset(source="dataset", day=0, dealer=dealer)
        r = O.recovery()
        tot = {p: O._real_cost(O.STATE, pl)["total_rs"] for p, pl in r["plans"].items()}
        assert tot["balanced"] <= min(tot.values()), (dealer, tot)
        for p, pl in r["plans"].items():
            assert pl["violations"] == [] and pl["verification"]["verified"], (dealer, p)
        shown = r["plans"]["balanced"]["sourcing_decision"]["chosen"]
        assert shown["total_rs"] == tot["balanced"]


def _no_llm(monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "LLM_PROVIDER", "LLM_API_KEY", "GEMINI_API_KEY", "LLM_BASE_URL"):
        monkeypatch.delenv(k, raising=False)


# ---- the recovery assistant -------------------------------------------------------------------------------------

def test_assistant_tools_answer_from_the_planner_state(monkeypatch):
    from backend.app import assistant as A
    _no_llm(monkeypatch)
    O.reset(source="dataset", day=0)
    det = shortage.detect(O.STATE)
    blocked = A.run_tool("list_blocked_orders", {})
    assert blocked["blocked_count"] == len(det["blocked"]) and not blocked["recovery_plan_approved"]
    ro = det["blocked"][0]
    assert A.run_tool("get_order", {"ro_id": ro})["blocked_by_parts"]
    opts = A.run_tool("sourcing_options", {"ro_id": ro})
    assert opts["parts"] and set(opts["parts"][0]["options"]) == {"fastest", "cheapest", "balanced"}
    assert A.run_tool("technicians_for_order", {"ro_id": ro})["qualified_technicians"]
    assert "error" in A.run_tool("why_source", {})                          # no plan yet: says so, invents nothing
    assert "error" in A.run_tool("what_if_transfer_delay", {"minutes": 120})
    assert "error" in A.run_tool("get_order", {"ro_id": "RO-NOPE"})
    O.approve("fastest")
    why = A.run_tool("why_source", {"ro_id": ro})
    assert why["basis"].startswith("approved") and why["sourcing"][0]["chosen"]
    stock = A.run_tool("network_stock", {"part_id": why["sourcing"][0]["part"]})
    assert stock["stock"] and A.run_tool("get_kpis", {})["approved_plan"]["scheduled"] > 0


def test_assistant_what_if_changes_nothing_and_offline_mode_answers(monkeypatch):
    from backend.app import assistant as A
    _no_llm(monkeypatch)
    O.reset(source="dataset", day=0)
    O.approve("fastest")
    import copy
    before = copy.deepcopy((O.STATE["schedule"], O.STATE["inv"], O.STATE["delays"]))
    r = A.ask("What happens if the transfer is delayed by two hours? 2 hours")
    assert r["mode"] == "offline" and r["tool_calls"][0]["name"] == "what_if_transfer_delay"
    assert "error" not in r["tool_calls"][0]["result"] and "Nothing was changed" in r["answer"]
    assert (O.STATE["schedule"], O.STATE["inv"], O.STATE["delays"]) == before
    assert "blocked" in A.ask("Which repair orders are currently blocked?")["answer"].lower()
    assert A.ask("hello there")["tool_calls"] == []


def test_assistant_llm_loop_runs_tools_and_returns_their_calls(monkeypatch):
    import types
    from backend.app import assistant as A
    O.reset(source="dataset", day=0)
    _no_llm(monkeypatch)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    seen = []

    class Fake:
        def __init__(self, *a, **k):
            self.messages = self
        def create(self, **kw):
            seen.append(kw)
            if len(seen) == 1:
                return types.SimpleNamespace(content=[types.SimpleNamespace(
                    type="tool_use", id="t1", name="list_blocked_orders", input={})])
            result = kw["messages"][-1]["content"][0]
            assert result["type"] == "tool_result" and "blocked_count" in result["content"]
            return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text="done")])
    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", Fake)
    r = A.ask("Which repair orders are blocked?")
    assert r["mode"] == "llm" and r["answer"] == "done" and [c["name"] for c in r["tool_calls"]] == ["list_blocked_orders"]
    assert seen[0]["tools"] and "Never invent" in seen[0]["system"]


def test_assistant_gemini_provider_runs_the_tool_loop(monkeypatch):
    import json
    from backend.app import assistant as A
    O.reset(source="dataset", day=0)
    _no_llm(monkeypatch)
    assert A.provider() is None
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "k")
    assert A.provider() == "gemini" and A.model_name() == "gemini-flash-lite-latest"
    sent = []

    def fake_post(url, key, body):
        sent.append((url, key, body))
        if len(sent) == 1:
            return {"choices": [{"message": {"content": None, "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "list_blocked_orders", "arguments": "{}"}}]}}]}
        tool_msg = body["messages"][-1]
        assert tool_msg["role"] == "tool" and tool_msg["tool_call_id"] == "c1" and "blocked_count" in tool_msg["content"]
        return {"choices": [{"message": {"content": "ten orders", "tool_calls": None}}]}
    monkeypatch.setattr(A, "_post", fake_post)
    r = A.ask("Which orders are blocked?")
    assert r["mode"] == "llm" and r["answer"] == "ten orders" and r["model"] == "gemini-flash-lite-latest"
    assert [c["name"] for c in r["tool_calls"]] == ["list_blocked_orders"]
    assert sent[0][0].endswith("/v1beta/openai/chat/completions") and sent[0][1] == "k"
    assert sent[0][2]["tools"][0]["type"] == "function" and sent[0][2]["messages"][0]["role"] == "system"
    # a failing provider falls back to the offline router instead of an empty page
    monkeypatch.setattr(A, "_post", lambda *a: (_ for _ in ()).throw(RuntimeError("quota")))
    out = A.ask("Which repair orders are blocked?")
    assert out["mode"] == "offline" and "unavailable" in out["note"]


# ---- the three demo scenarios --------------------------------------------------------------------------------------

def _assert_scenario(r):
    failed = [c for c in r["checks"] if not c["ok"]]
    assert r["passed"] and not failed, failed
    assert r["steps"] and len(r["checks"]) >= 6


def test_scenario_primary_shortage_on_the_dataset():
    from backend.app import scenarios
    O.reset(source="dataset", day=0)
    r = scenarios.run_scenario("primary")
    _assert_scenario(r)
    assert "recovered" in r["summary"] and r["steps"][-1]["after"]["scheduled"] > 0


def test_scenario_transfer_delay_replans_and_records_history():
    from backend.app import scenarios
    O.reset(source="dataset", day=0)
    r = scenarios.run_scenario("transfer_delay")
    _assert_scenario(r)
    assert [h["trigger"] for h in O.STATE["history"]] == ["initial shortage", "disruption replan"]


def test_scenario_competing_orders_share_a_scarce_part_without_clashes():
    from backend.app import scenarios
    O.reset(source="dataset", day=0)
    r = scenarios.run_scenario("competing")
    _assert_scenario(r)
    labels = [c["label"] for c in r["checks"]]
    assert "Higher-priority orders get the earlier units" in labels and "No technician is double-booked" in labels
    assert "OIL-NEX-AM" in r["steps"][0]["detail"] or "short by" in r["steps"][0]["detail"]


def test_scenario_endpoints(monkeypatch):
    from fastapi.testclient import TestClient
    from backend.app.main import app
    O.reset(source="dataset", day=0)
    c = TestClient(app)
    assert [s["id"] for s in c.get("/api/scenarios").json()] == ["primary", "transfer_delay", "competing"]
    assert c.post("/api/scenarios/nope/run").status_code == 404
    assert c.post("/api/scenarios/competing/run").json()["passed"]


def test_generated_plans_are_reused_until_the_state_changes():
    import time
    O.reset(source="dataset", day=0)
    first = O.recovery()
    t0 = time.time()
    again = O.recovery()
    assert again is first and time.time() - t0 < 0.5                      # no second solve
    O.STATE["inv"][("D2", next(iter(data.PARTS)))] = {"on_hand": 1, "reserved": 0, "damaged": 0}
    assert O.recovery() is not first                                      # stock changed: plans are made again


def test_the_built_react_app_is_served_at_the_root_with_route_fallback(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.app import main
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>react</html>")
    monkeypatch.setattr(main, "DIST", dist)
    c = TestClient(main.app)
    assert "react" in c.get("/").text and "react" in c.get("/recovery-center").text
    assert c.get("/api/nope").status_code == 404 and c.get("/classic/app.js").status_code == 200
    assert c.get("/legacy").status_code == 200
