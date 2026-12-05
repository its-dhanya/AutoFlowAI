from datetime import date, datetime
import random
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app import main
from backend.app.api.routes.simulator import background_simulator
from backend.app.db.base import Base
from backend.app.db.connection import get_db
from backend.app.db.models import (
    Dealer,
    Part,
    PartFitment,
    RepairOrder,
    RepairOrderPart,
    Vehicle,
)
from backend.app.simulator import service
from backend.app.simulator.service import (
    BackgroundSimulator,
    create_live_order,
    configured_interval_seconds,
)


@pytest.fixture()
def simulator_db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    session_factory = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )
    with session_factory.begin() as session:
        session.add_all(
            [
                Dealer(
                    dealer_id="D1",
                    name="Central",
                    type="dealer",
                    x_km=0,
                    y_km=0,
                ),
                Vehicle(
                    vehicle_id="V1",
                    make="Honda",
                    model="City",
                    model_code="CITY",
                    year=2020,
                    mileage_km=40000,
                    home_dealer_id="D1",
                ),
                Part(
                    part_id="BP-CITY-OE",
                    name="Honda City front brake pads",
                    category="BP",
                    variant="OE",
                    unit_price_inr=2400,
                    scope="common",
                ),
                PartFitment(
                    part_id="BP-CITY-OE",
                    make="Honda",
                    model="City",
                    year_from=2018,
                    year_to=2022,
                ),
                RepairOrder(
                    ro_id="SEED-1",
                    dealer_id="D1",
                    vehicle_id="V1",
                    job="Front brake pads",
                    skill="brakes",
                    duration_min=60,
                    bay_types="lift",
                    urgency_1to3=2,
                    reason="Wear & scheduled",
                    day_index=0,
                    date=date(2026, 12, 8),
                    arrival_min=30,
                    promised_min=180,
                ),
            ]
        )

    def override_get_db():
        with session_factory() as session:
            yield session

    main.app.dependency_overrides[get_db] = override_get_db
    with TestClient(main.app) as client:
        yield client, engine, session_factory
    main.app.dependency_overrides.pop(get_db, None)
    background_simulator.pause()
    engine.dispose()


def test_generate_order_inserts_fitment_valid_order_and_parts_transactionally(simulator_db):
    _, engine, session_factory = simulator_db
    with session_factory() as session:
        generated = create_live_order(
            session,
            idempotency_key="sample-live-order",
            now=datetime(2026, 12, 4, 10, 15),
            rng=random.Random(4),
        )

    assert generated.created is True
    order = generated.order
    assert order.ro_id.startswith("LIVE-")
    assert order.dealer_id == "D1"
    assert order.vehicle_id == "V1"
    assert order.job == "Front brake pads"
    assert order.urgency_1to3 in (1, 2, 3)
    assert order.date == date(2026, 12, 4)
    assert 135 <= order.arrival_min <= 145
    assert order.promised_min > order.arrival_min + order.duration_min
    assert [(line.part_id, line.qty) for line in order.required_parts] == [
        ("BP-CITY-OE", 2)
    ]

    with engine.connect() as connection:
        assert connection.scalar(
            select(func.count()).select_from(RepairOrder).where(
                RepairOrder.ro_id == order.ro_id
            )
        ) == 1
        assert connection.scalar(
            select(func.count()).select_from(RepairOrderPart).where(
                RepairOrderPart.ro_id == order.ro_id
            )
        ) == 1


def test_same_idempotency_key_returns_existing_order_without_duplicate_lines(simulator_db):
    _, engine, session_factory = simulator_db
    with session_factory() as session:
        first = create_live_order(
            session,
            idempotency_key="retry-safe-key",
            now=datetime(2026, 12, 4, 10, 15),
            rng=random.Random(1),
        )
    with session_factory() as session:
        replay = create_live_order(
            session,
            idempotency_key="retry-safe-key",
            now=datetime(2026, 12, 5, 11, 0),
            rng=random.Random(99),
        )

    assert first.created is True
    assert replay.created is False
    assert replay.order.ro_id == first.order.ro_id
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(RepairOrder)) == 2
        assert connection.scalar(select(func.count()).select_from(RepairOrderPart)) == 1


def test_part_insert_failure_rolls_back_repair_order(simulator_db, monkeypatch):
    _, engine, session_factory = simulator_db

    def invalid_generated_order(_session, ro_id, now, _rng):
        return RepairOrder(
            ro_id=ro_id,
            dealer_id="D1",
            vehicle_id="V1",
            job="Front brake pads",
            skill="brakes",
            duration_min=60,
            bay_types="lift",
            urgency_1to3=2,
            reason="Wear & scheduled",
            day_index=0,
            date=now.date(),
            arrival_min=30,
            promised_min=180,
            required_parts=[
                RepairOrderPart(ro_id=ro_id, part_id="UNKNOWN-PART", qty=1)
            ],
        )

    monkeypatch.setattr(service, "_generate_order", invalid_generated_order)
    with session_factory() as session:
        with pytest.raises(IntegrityError):
            create_live_order(
                session,
                idempotency_key="must-rollback",
                now=datetime(2026, 12, 4, 10, 15),
            )

    with engine.connect() as connection:
        assert connection.scalar(
            select(func.count()).select_from(RepairOrder).where(
                RepairOrder.ro_id.like("LIVE-%")
            )
        ) == 0
        assert connection.scalar(select(func.count()).select_from(RepairOrderPart)) == 0


def test_api_can_generate_once_and_start_then_pause(simulator_db):
    client, _, _ = simulator_db
    response = client.post(
        "/api/simulator/orders",
        headers={"Idempotency-Key": "api-order-1"},
    )
    assert response.status_code == 200
    assert response.json()["created"] is True
    assert response.json()["ro_id"].startswith("LIVE-")
    replay = client.post(
        "/api/simulator/orders",
        headers={"Idempotency-Key": "api-order-1"},
    )
    assert replay.status_code == 200
    assert replay.json()["created"] is False
    assert replay.json()["ro_id"] == response.json()["ro_id"]

    start = client.post(
        "/api/simulator/start",
        json={"interval_seconds": 86_400},
    )
    assert start.status_code == 200
    assert start.json()["running"] is True
    assert start.json()["interval_seconds"] == 86_400

    pause = client.post("/api/simulator/pause")
    assert pause.status_code == 200
    assert pause.json()["running"] is False


def test_background_worker_pauses_without_generating_more(simulator_db):
    _, _, session_factory = simulator_db
    simulator = BackgroundSimulator(
        interval_seconds=0.02,
        session_factory_provider=lambda: session_factory,
    )
    try:
        simulator.start()
        deadline = time.monotonic() + 2
        while simulator.status()["generated_count"] == 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert simulator.status()["generated_count"] > 0

        paused = simulator.pause()
        time.sleep(0.05)
        assert simulator.status()["running"] is False
        assert simulator.status()["generated_count"] == paused["generated_count"]
    finally:
        simulator.shutdown()


def test_start_endpoint_rejects_non_positive_interval(simulator_db):
    client, _, _ = simulator_db
    response = client.post(
        "/api/simulator/start",
        json={"interval_seconds": 0},
    )
    assert response.status_code == 422


def test_generation_interval_uses_environment_and_rejects_invalid_values(monkeypatch):
    monkeypatch.setenv("LIVE_SIMULATOR_INTERVAL_SECONDS", "12.5")
    assert configured_interval_seconds() == 12.5

    monkeypatch.setenv("LIVE_SIMULATOR_INTERVAL_SECONDS", "not-a-number")
    with pytest.raises(RuntimeError, match="must be a positive number"):
        configured_interval_seconds()
