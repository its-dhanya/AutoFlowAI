"""Persistence tests use an isolated in-memory SQLite database, never Cloud SQL."""
from collections import Counter
import asyncio
import copy
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.requests import Request

from backend.app import main, orchestrator as O, sources
from backend.app.db.base import Base
from backend.app.db.models import DealerInventory, RecoveryApproval, RecoveryReplan
from backend.app.db.repositories import recovery as recovery_repository
from backend.app.db.repositories.recovery import ReservationConflict
from backend.app.main import app

_ORIGINAL_PERSISTENCE_ENABLED = O._persistence_enabled


@pytest.fixture
def recovery_db(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(recovery_repository, "get_session_factory", lambda: factory)
    monkeypatch.setattr(O, "warm_recovery", lambda: None)
    monkeypatch.setattr(O, "warm_utilization", lambda dealers: None)

    O.reset(source="demo")
    monkeypatch.setattr(O, "_persistence_enabled", lambda: True)
    sources.ACTIVE.update(source="db", requested="db", dealer=O.data.HOME, day=0, date=None)
    O._capture_reserved_base()
    with factory.begin() as session:
        session.add_all(
            DealerInventory(
                location_id=dealer,
                part_id=part,
                on_hand=int(values["on_hand"]),
                reserved=int(values["reserved"]),
                damaged=int(values["damaged"]),
                reorder_point=0,
                scope="common",
            )
            for (dealer, part), values in O.STATE["inv"].items()
        )
    yield factory
    engine.dispose()


def _rows(factory, model):
    with factory() as session:
        return session.execute(select(model).order_by(model.approval_id if model is RecoveryApproval else model.replan_id)).scalars().all()


def _restart_in_memory_only():
    """Reinitialize source state without calling reset's durable supersede operation."""
    O.STATE = sources.load("demo")
    sources.ACTIVE.update(source="db", requested="db", dealer=O.data.HOME, day=0, date=None)
    O._capture_reserved_base()


def test_approval_is_written_and_api_success_shape_is_unchanged(recovery_db):
    O.approve("balanced")
    approvals = _rows(recovery_db, RecoveryApproval)
    assert len(approvals) == 1
    assert approvals[0].status == "active"
    assert approvals[0].policy == "balanced"
    assert approvals[0].reservations
    assert approvals[0].payload["state"]["schedule"] == O.STATE["schedule"]

    O.reset(source="demo")
    sources.ACTIVE.update(source="db", requested="db", dealer=O.data.HOME, day=0, date=None)
    O._capture_reserved_base()
    with TestClient(app) as client:
        response = client.post("/api/recovery/approve", json={"policy": "balanced"})
        state = client.get("/api/state")
    assert response.status_code == 200
    assert response.json() == {"ok": True, "durability": "durable"}
    assert {"approved", "schedule", "history", "pending"} <= state.json().keys()


def test_restart_restores_same_approval_schedule_and_reservations_once(recovery_db):
    O.approve("balanced")
    approved = O.STATE["approved"]
    schedule = O.STATE["schedule"]
    expected_reserved = {key: value["reserved"] for key, value in O.STATE["inv"].items()}
    _restart_in_memory_only()

    assert O.restore_persisted()
    first_reserved = {key: value["reserved"] for key, value in O.STATE["inv"].items()}
    assert json.loads(json.dumps(O.STATE["approved"])) == json.loads(json.dumps(approved))
    assert json.loads(json.dumps(O.STATE["schedule"])) == json.loads(json.dumps(schedule))
    assert first_reserved == expected_reserved

    assert O.restore_persisted()
    assert {key: value["reserved"] for key, value in O.STATE["inv"].items()} == expected_reserved


def test_replan_pending_then_approved_survives_restart_and_records_status(recovery_db):
    O.approve("balanced")
    O.disrupt("transfer_delay", {"minutes": 180, "from": 0})
    pending_schedule = O.STATE["schedule"]
    assert O.STATE["pending"] is not None
    _restart_in_memory_only()
    assert O.restore_persisted()
    assert O.STATE["pending"] is not None
    assert O.STATE["schedule"] == pending_schedule

    response = main.approve_pending()
    assert response == {"ok": True, "durability": "durable"}
    assert O.STATE["pending"] is None
    assert O.STATE["history"][-1]["trigger"] == "disruption replan"
    assert [row.status for row in _rows(recovery_db, RecoveryReplan)] == ["approved"]
    schedule = O.STATE["schedule"]
    _restart_in_memory_only()
    assert O.restore_persisted()
    assert O.STATE["schedule"] == schedule
    assert O.STATE["approved"] is not None


def test_dismissing_replan_restores_prior_approval_and_persists_dismissed_status(recovery_db):
    O.approve("balanced")
    prior = O.STATE["approved"]
    prior_schedule = O.STATE["schedule"]
    O.disrupt("transfer_delay", {"minutes": 180, "from": 0})
    O.dismiss_pending()
    assert json.loads(json.dumps(O.STATE["approved"])) == json.loads(json.dumps(prior))
    assert json.loads(json.dumps(O.STATE["schedule"])) == json.loads(json.dumps(prior_schedule))
    assert [row.status for row in _rows(recovery_db, RecoveryReplan)] == ["dismissed"]
    assert _rows(recovery_db, RecoveryApproval)[0].status == "active"


def test_memory_only_dismissal_restores_claims_and_release_never_goes_negative(recovery_db, monkeypatch):
    monkeypatch.setattr(O, "_persistence_enabled", lambda: False)
    O.approve("balanced")
    approved = copy.deepcopy(O.STATE["approved"])
    reserved_before = {key: row["reserved"] for key, row in O.STATE["inv"].items()}

    O.disrupt("transfer_delay", {"minutes": 180, "from": 0})
    O.dismiss_pending()

    assert O.STATE["approved"] == approved
    assert {key: row["reserved"] for key, row in O.STATE["inv"].items()} == reserved_before
    O.release_approved()
    assert all(row["reserved"] >= 0 for row in O.STATE["inv"].values())
    assert all(
        row["reserved"] == O._BASE_RESERVED.get(key, 0)
        for key, row in O.STATE["inv"].items()
    )


def test_superseded_approvals_remain_in_history_and_reset_marks_them(recovery_db, monkeypatch):
    O.approve("balanced")
    O.approve("cheapest")
    approvals = _rows(recovery_db, RecoveryApproval)
    assert [row.status for row in approvals] == ["superseded", "active"]
    history = recovery_repository.recovery_history(dealer_id=O.data.HOME, day_index=0)
    assert [row["status"] for row in history] == ["superseded", "active"]

    # Keep the test local while exercising the orchestrator's normal reset path.
    original_load = sources.load

    def local_db_load(source=None, day=None, dealer=None):
        state = original_load("demo")
        sources.ACTIVE.update(source="db", requested="db", dealer=O.data.HOME, day=0, date=None)
        return state

    monkeypatch.setattr(sources, "load", local_db_load)
    O.reset(source="db", day=0, dealer=O.data.HOME)
    assert [row.status for row in _rows(recovery_db, RecoveryApproval)] == ["superseded", "superseded"]
    with TestClient(app) as client:
        response = client.get("/api/recovery/history")
    assert response.status_code == 200
    assert [row["status"] for row in response.json()] == ["superseded", "superseded"]


def test_switching_d1_d2_d1_preserves_each_dealers_approval_and_reservations(recovery_db, monkeypatch):
    O.approve("balanced")
    dealer1 = sources.ACTIVE["dealer"]
    approval1 = copy.deepcopy(O.STATE["approved"])
    reservations1 = {key: row["reserved"] for key, row in O.STATE["inv"].items()}

    original_load = sources.load

    def scoped_db_load(source=None, day=None, dealer=None):
        state = original_load("demo")
        sources.ACTIVE.update(
            source="db", requested="db", dealer=dealer or dealer1,
            day=0 if day is None else day, date=None, fallback_reason=None,
        )
        return state

    monkeypatch.setattr(sources, "load", scoped_db_load)
    dealer2 = "D2" if dealer1 != "D2" else "D1"
    main.reset(main.Reset(dealer=dealer2))
    assert O.STATE["approved"] is None
    approvals = _rows(recovery_db, RecoveryApproval)
    assert [(row.dealer_id, row.status) for row in approvals] == [(dealer1, "active")]

    main.reset(main.Reset(dealer=dealer1))
    assert json.loads(json.dumps(O.STATE["approved"])) == json.loads(json.dumps(approval1))
    assert {key: row["reserved"] for key, row in O.STATE["inv"].items()} == reservations1
    approvals = _rows(recovery_db, RecoveryApproval)
    assert [(row.dealer_id, row.status) for row in approvals] == [(dealer1, "active")]
    assert sum(row.status == "active" and row.dealer_id == dealer1 and row.day_index == 0
               for row in approvals) == 1


def test_explicit_reset_supersedes_only_current_dealer_day(recovery_db, monkeypatch):
    O.approve("balanced")
    dealer = sources.ACTIVE["dealer"]
    assert _rows(recovery_db, RecoveryApproval)[0].status == "active"
    original_load = sources.load

    def local_db_load(source=None, day=None, dealer=None):
        state = original_load("demo")
        sources.ACTIVE.update(
            source="db", requested="db", dealer=dealer or O.data.HOME,
            day=0 if day is None else day, date=None, fallback_reason=None,
        )
        return state

    monkeypatch.setattr(sources, "load", local_db_load)

    main.reset()

    approval = _rows(recovery_db, RecoveryApproval)[0]
    assert approval.dealer_id == dealer
    assert approval.day_index == 0
    assert approval.status == "superseded"
    assert O.STATE["approved"] is None
    assert all(row["reserved"] >= 0 for row in O.STATE["inv"].values())


def test_explicit_release_is_recorded_as_released_and_stays_distinct_from_superseded(recovery_db):
    O.approve("balanced")
    O.release_approved()
    first = _rows(recovery_db, RecoveryApproval)[0]
    assert first.status == "released"

    # A later approval is a new record and does not rewrite the explicit release as replacement.
    O.approve("cheapest")
    assert [row.status for row in _rows(recovery_db, RecoveryApproval)] == ["released", "active"]


def test_approval_response_marks_memory_only_state_volatile(recovery_db, monkeypatch):
    monkeypatch.setattr(O, "_persistence_enabled", lambda: False)
    with TestClient(app) as client:
        response = client.post("/api/recovery/approve", json={"policy": "balanced"})
    assert response.status_code == 200
    assert response.json() == {"ok": True, "durability": "volatile"}
    assert O.STATE["approved"] is not None
    assert _rows(recovery_db, RecoveryApproval) == []


def test_approval_response_uses_durability_of_that_operation(recovery_db, monkeypatch):
    monkeypatch.setattr(O, "_persistence_enabled", _ORIGINAL_PERSISTENCE_ENABLED)
    monkeypatch.setenv("AUTOFLOW_RECOVERY_PERSISTENCE", "1")
    sources.ACTIVE.update(source="demo", requested="demo", fallback_reason=None)
    original_locked_approval = O._approve_locked

    def switch_source_after_approval(*args, **kwargs):
        result = original_locked_approval(*args, **kwargs)
        sources.ACTIVE.update(source="db", requested="db", fallback_reason=None)
        return result

    monkeypatch.setattr(O, "_approve_locked", switch_source_after_approval)
    with TestClient(app) as client:
        response = client.post("/api/recovery/approve", json={"policy": "balanced"})

    assert response.status_code == 200
    assert response.json() == {"ok": True, "durability": "volatile"}
    assert _rows(recovery_db, RecoveryApproval) == []


def test_persistence_requires_valid_configuration_and_successful_db_source(recovery_db, monkeypatch):
    monkeypatch.setattr(O, "_persistence_enabled", _ORIGINAL_PERSISTENCE_ENABLED)
    monkeypatch.setenv("AUTOFLOW_RECOVERY_PERSISTENCE", "1")
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    dataset = sources.rows_from_csv()
    monkeypatch.setattr(sources, "rows_from_db", lambda dealer, day: dataset)

    sources.load("db", day=0, dealer=O.data.HOME)
    assert sources.ACTIVE["source"] == "db"
    assert sources.ACTIVE["fallback_reason"] is None
    assert sources.db_configured()
    assert O._persistence_enabled()

    def unavailable_database(dealer, day):
        raise ConnectionError("test-only simulated DB load failure")

    monkeypatch.setattr(sources, "rows_from_db", unavailable_database)
    sources.load("db", day=0, dealer=O.data.HOME)
    assert sources.ACTIVE["source"] == "dataset"
    assert sources.ACTIVE["requested"] == "db"
    assert sources.ACTIVE["fallback_reason"]
    assert not O._persistence_enabled()

    monkeypatch.setenv("DATABASE_URL", "not a valid SQLAlchemy URL ://")
    assert not sources.db_configured()

    monkeypatch.delenv("DATABASE_URL")
    for name in ("INSTANCE_CONNECTION_NAME", "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_IP_TYPE"):
        monkeypatch.delenv(name, raising=False)
    assert not sources.db_configured()
    for name in ("INSTANCE_CONNECTION_NAME", "DB_NAME", "DB_USER", "DB_PASSWORD"):
        monkeypatch.setenv(name, "test-only")
    assert sources.db_configured()
    monkeypatch.setenv("DB_IP_TYPE", "UNSUPPORTED")
    assert not sources.db_configured()


def test_persistence_failure_logs_and_api_does_not_report_success(recovery_db, monkeypatch):
    logged = []
    monkeypatch.setattr(O.log, "error", lambda message, *args: logged.append(message % args))
    monkeypatch.setattr(
        recovery_repository,
        "persist_approval",
        lambda **_: (_ for _ in ()).throw(ConnectionError("database unavailable")),
    )
    with TestClient(app) as client:
        response = client.post("/api/recovery/approve", json={"policy": "balanced"})
    assert response.status_code == 503
    assert response.json()["code"] == "recovery_persistence_failed"
    assert O.STATE["approved"] is not None
    assert any("only in memory and may be lost on restart" in message for message in logged)


def test_release_persistence_failure_preserves_active_runtime_approval(recovery_db, monkeypatch):
    O.approve("balanced")
    approved_before = copy.deepcopy(O.STATE["approved"])
    reserved_before = {
        key: value["reserved"] for key, value in O.STATE["inv"].items()
    }

    def fail_release(**_):
        raise ConnectionError("database unavailable")

    monkeypatch.setattr(recovery_repository, "release_active", fail_release)
    with pytest.raises(O.RecoveryPersistenceError) as raised:
        O.release_approved()

    assert O.STATE["approved"] == approved_before
    assert {key: value["reserved"] for key, value in O.STATE["inv"].items()} == reserved_before
    assert _rows(recovery_db, RecoveryApproval)[0].status == "active"
    request = Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/recovery/release",
            "raw_path": b"/api/recovery/release",
            "query_string": b"",
            "headers": [],
            "client": ("testclient", 123),
            "server": ("testserver", 80),
        }
    )
    response = asyncio.run(
        app.exception_handlers[O.RecoveryPersistenceError](request, raised.value)
    )
    assert response.status_code == 503
    assert json.loads(response.body)["code"] == "recovery_persistence_failed"


def test_replan_reservations_are_stored_as_unique_part_dealer_totals(recovery_db):
    O.approve("balanced")
    persisted = _rows(recovery_db, RecoveryApproval)[0].reservations
    totals = Counter((line["dealer_id"], line["part_id"]) for line in persisted)
    assert all(count == 1 for count in totals.values())
    assert all(line["qty"] > 0 for line in persisted)


def test_duplicate_reservation_entries_are_aggregated_for_capacity_check(recovery_db):
    with recovery_db() as session:
        stocks = session.execute(select(DealerInventory)).scalars().all()
        stock = next(
            row for row in stocks
            if row.on_hand - row.reserved - row.damaged > 0
        )
        available = stock.on_hand - stock.reserved - stock.damaged
        claim = {"dealer_id": stock.location_id, "part_id": stock.part_id, "qty": available}

    with pytest.raises(ReservationConflict):
        recovery_repository.persist_approval(
            dealer_id=O.data.HOME,
            day_index=0,
            service_date=None,
            policy="balanced",
            trigger="initial shortage",
            payload={"state": {}, "kpis": {}},
            reservations=[claim, dict(claim)],
        )

    assert _rows(recovery_db, RecoveryApproval) == []


def test_read_view_keeps_same_day_claims_but_excludes_claims_from_other_days(recovery_db):
    same_day_claim = {"dealer_id": "D2", "part_id": "BP-100", "qty": 2}
    other_day_claim = {"dealer_id": "D3", "part_id": "BP-100", "qty": 4}
    with recovery_db.begin() as session:
        session.add_all(
            RecoveryApproval(
                dealer_id=dealer,
                day_index=day,
                policy="balanced",
                trigger="initial shortage",
                status="active",
                payload={"state": {}, "kpis": {}},
                reservations=[claim],
            )
            for dealer, day, claim in (
                ("D2", 0, same_day_claim),
                ("D3", 1, other_day_claim),
            )
        )

    day_zero = recovery_repository.read_view(dealer_id=O.data.HOME, day_index=0)
    day_one = recovery_repository.read_view(dealer_id=O.data.HOME, day_index=1)
    assert day_zero["claims"] == [same_day_claim]
    assert day_one["claims"] == [other_day_claim]


def test_existing_active_claim_cannot_be_double_reserved(recovery_db, monkeypatch):
    proposal = O.plan("balanced")
    reservations = recovery_repository.reservations_from_approval(proposal)
    claim = reservations[0]
    stock = O.STATE["inv"][(claim["dealer_id"], claim["part_id"])]
    exhausted = int(stock["on_hand"] - stock["reserved"] - stock["damaged"])
    with recovery_db.begin() as session:
        session.add(
            RecoveryApproval(
                dealer_id="OTHER-DEALER",
                day_index=999,
                policy="balanced",
                trigger="initial shortage",
                status="active",
                payload={"state": {}, "kpis": {}},
                reservations=[{**claim, "qty": exhausted}],
            )
        )

    O.restore_persisted()
    before = {
        key: copy.deepcopy(O.STATE.get(key))
        for key in ("inv", "approved", "schedule", "replan_needed", "pending", "events", "history", "audit", "proposals")
        if key in O.STATE
    }
    with pytest.raises(ReservationConflict):
        O.approve("balanced", proposal=proposal)
    assert all(O.STATE.get(key) == value for key, value in before.items())

    # The API must surface this domain conflict as 409, while repository failures remain 503.
    monkeypatch.setattr(O, "plan", lambda *args, **kwargs: proposal)
    with TestClient(app) as client:
        response = client.post("/api/recovery/approve", json={"policy": "balanced"})
    assert response.status_code == 409
    assert "unreserved units remain" in response.json()["detail"]
    assert all(O.STATE.get(key) == value for key, value in before.items())
    assert len(_rows(recovery_db, RecoveryApproval)) == 1


def test_pending_replan_claim_stays_reserved_against_other_scopes(recovery_db):
    O.approve("balanced")
    approval = _rows(recovery_db, RecoveryApproval)[0]
    claim = approval.reservations[0]
    recovery_repository.persist_pending_replan(
        dealer_id=O.data.HOME,
        day_index=0,
        service_date=None,
        kind="transfer_delay",
        description="test pending replan",
        payload={"state": {}},
        previous_state={},
    )
    assert _rows(recovery_db, RecoveryApproval)[0].status == "pending_replan"

    foreign_view = recovery_repository.read_view(dealer_id="OTHER-DEALER", day_index=999)
    assert claim not in foreign_view["claims"]
    own_view = recovery_repository.read_view(dealer_id=O.data.HOME, day_index=0)
    assert claim not in own_view["claims"]

    with recovery_db() as session:
        stock = session.get(DealerInventory, (claim["dealer_id"], claim["part_id"]))
        available = stock.on_hand - stock.reserved - stock.damaged
    with pytest.raises(ReservationConflict):
        recovery_repository.persist_approval(
            dealer_id="OTHER-DEALER",
            day_index=999,
            service_date=None,
            policy="balanced",
            trigger="initial shortage",
            payload={"state": {}, "kpis": {}},
            reservations=[{**claim, "qty": available}],
        )
