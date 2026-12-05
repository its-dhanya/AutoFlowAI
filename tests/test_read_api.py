from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.db.base import Base
from backend.app.db.connection import get_db
from backend.app.db.models import (
    Bay,
    Dealer,
    DealerInventory,
    Disruption,
    HistoryOrder,
    Interchange,
    Part,
    PartFitment,
    RepairOrder,
    RepairOrderPart,
    Technician,
    TransferMatrix,
    Vehicle,
)
from backend.app.main import app


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )
    _seed(session_factory)

    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    test_client = TestClient(app)
    test_client.app.state.read_test_engine = engine
    yield test_client
    test_client.close()
    app.dependency_overrides.pop(get_db, None)
    engine.dispose()


def _seed(session_factory):
    with session_factory.begin() as session:
        session.add_all(
            [
                Dealer(
                    dealer_id="D1", name="Central", type="dealer", x_km=0, y_km=0
                ),
                Dealer(
                    dealer_id="D2", name="North", type="dealer", x_km=1, y_km=1
                ),
                Dealer(
                    dealer_id="D3", name="East", type="dealer", x_km=2, y_km=2
                ),
                Part(
                    part_id="P-OE",
                    name="Brake pad",
                    category="brakes",
                    variant="OE",
                    unit_price_inr=1000,
                    scope="common",
                ),
                Part(
                    part_id="P-ALT",
                    name="Brake pad alt",
                    category="brakes",
                    variant="AM",
                    unit_price_inr=800,
                    scope="common",
                ),
                Part(
                    part_id="P-BAD",
                    name="Unapproved pad",
                    category="brakes",
                    variant="AM",
                    unit_price_inr=700,
                    scope="common",
                ),
                Part(
                    part_id="P-NOFIT",
                    name="Wrong vehicle pad",
                    category="brakes",
                    variant="AM",
                    unit_price_inr=750,
                    scope="common",
                ),
                Vehicle(
                    vehicle_id="V1",
                    make="Maruti",
                    model="Swift",
                    model_code="SWI",
                    year=2020,
                    mileage_km=20000,
                    home_dealer_id="D1",
                ),
                Vehicle(
                    vehicle_id="V2",
                    make="Toyota",
                    model="Hilux",
                    model_code="HIL",
                    year=2021,
                    mileage_km=30000,
                    home_dealer_id="D2",
                ),
                Technician(
                    tech_id="T1",
                    dealer_id="D1",
                    name="Alex",
                    skills="brakes",
                    level_1to3=2,
                    shift_start_min=0,
                    shift_end_min=540,
                ),
                Bay(bay_id="B1", dealer_id="D1", bay_type="lift"),
                RepairOrder(
                    ro_id="RO-1",
                    dealer_id="D1",
                    vehicle_id="V1",
                    job="Brake repair",
                    skill="brakes",
                    duration_min=90,
                    bay_types="lift",
                    urgency_1to3=3,
                    reason="Wear",
                    day_index=0,
                    date=date(2026, 12, 8),
                    arrival_min=30,
                    promised_min=200,
                ),
                RepairOrder(
                    ro_id="RO-2",
                    dealer_id="D1",
                    vehicle_id="V1",
                    job="Inspection",
                    skill="general",
                    duration_min=60,
                    bay_types="general|lift",
                    urgency_1to3=1,
                    reason="Wear",
                    day_index=0,
                    date=date(2026, 12, 8),
                    arrival_min=60,
                    promised_min=300,
                ),
                RepairOrder(
                    ro_id="RO-3",
                    dealer_id="D2",
                    vehicle_id="V2",
                    job="Brake check",
                    skill="brakes",
                    duration_min=75,
                    bay_types="lift",
                    urgency_1to3=2,
                    reason="Wear",
                    day_index=0,
                    date=date(2026, 12, 8),
                    arrival_min=90,
                    promised_min=360,
                ),
                RepairOrderPart(ro_id="RO-1", part_id="P-OE", qty=1),
                DealerInventory(
                    location_id="D1",
                    part_id="P-OE",
                    on_hand=3,
                    reserved=1,
                    damaged=0,
                    reorder_point=2,
                    scope="common",
                ),
                DealerInventory(
                    location_id="D2",
                    part_id="P-OE",
                    on_hand=2,
                    reserved=0,
                    damaged=1,
                    reorder_point=1,
                    scope="common",
                ),
                DealerInventory(
                    location_id="D2",
                    part_id="P-ALT",
                    on_hand=3,
                    reserved=0,
                    damaged=0,
                    reorder_point=1,
                    scope="common",
                ),
                DealerInventory(
                    location_id="D2",
                    part_id="P-BAD",
                    on_hand=1,
                    reserved=0,
                    damaged=0,
                    reorder_point=0,
                    scope="common",
                ),
                DealerInventory(
                    location_id="D2",
                    part_id="P-NOFIT",
                    on_hand=1,
                    reserved=0,
                    damaged=0,
                    reorder_point=0,
                    scope="common",
                ),
                PartFitment(
                    part_id="P-OE",
                    make="Maruti",
                    model="Swift",
                    year_from=2018,
                    year_to=2022,
                ),
                PartFitment(
                    part_id="P-ALT",
                    make="Maruti",
                    model="Swift",
                    year_from=2018,
                    year_to=2022,
                ),
                PartFitment(
                    part_id="P-NOFIT",
                    make="Toyota",
                    model="Hilux",
                    year_from=2018,
                    year_to=2022,
                ),
                Interchange(part_a="P-OE", part_b="P-ALT", oem_approved=True),
                Interchange(part_a="P-OE", part_b="P-BAD", oem_approved=False),
                Interchange(part_a="P-OE", part_b="P-NOFIT", oem_approved=True),
                TransferMatrix(
                    from_id="D2",
                    to_id="D1",
                    km=18,
                    eta_min=45,
                    fee_inr=350,
                    reliability=0.95,
                ),
                Disruption(
                    disruption_id="DIS-TECH",
                    period="upcoming",
                    dealer_id="D1",
                    type="tech_absent",
                    target_id="T1",
                    day_index=0,
                    date=date(2026, 12, 8),
                    start_min=60,
                    duration_min=120,
                    cause="absence",
                    surprise=False,
                ),
                Disruption(
                    disruption_id="DIS-PART",
                    period="upcoming",
                    dealer_id="D2",
                    type="part_delayed",
                    target_id="P-ALT",
                    day_index=0,
                    date=date(2026, 12, 8),
                    start_min=60,
                    duration_min=25,
                    cause="transfer delay",
                    surprise=False,
                ),
                Disruption(
                    disruption_id="DIS-BAY",
                    period="upcoming",
                    dealer_id="D1",
                    type="bay_down",
                    target_id="B1",
                    day_index=0,
                    date=date(2026, 12, 8),
                    start_min=60,
                    duration_min=30,
                    cause="maintenance",
                    surprise=False,
                ),
                HistoryOrder(
                    ro_id="H-1",
                    dealer_id="D1",
                    vehicle_id="V1",
                    job="Brake repair",
                    urgency_1to3=3,
                    reason="Wear",
                    date=date(2026, 12, 1),
                    arrival_min=30,
                    planned_duration_min=90,
                    actual_duration_min=100,
                    promised_min=120,
                    completed_min=130,
                    late_min=10,
                    delay_cause="none",
                    delay_min=0,
                ),
                HistoryOrder(
                    ro_id="H-2",
                    dealer_id="D1",
                    vehicle_id="V1",
                    job="Inspection",
                    urgency_1to3=1,
                    reason="Wear",
                    date=date(2026, 12, 2),
                    arrival_min=60,
                    planned_duration_min=60,
                    actual_duration_min=50,
                    promised_min=180,
                    completed_min=110,
                    late_min=0,
                    delay_cause="none",
                    delay_min=0,
                ),
            ]
        )


def test_dashboard_uses_database_values_and_reports_disruptions(client):
    response = client.get("/api/dashboard", params={"dealer_id": "D1"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["repair_orders"] == {
        "total": 2,
        "urgency_1": 1,
        "urgency_2": 0,
        "urgency_3": 1,
    }
    assert payload["resources"]["technicians"] == 1
    assert payload["resources"]["technicians_with_upcoming_absence_disruptions"] == 1
    assert payload["resources"]["upcoming_disruptions"] == 2
    assert payload["historical"]["orders"] == 2
    assert payload["historical"]["on_time_orders"] == 1
    assert payload["historical"]["average_turnaround_min"] == 75
    assert payload["technician_utilization_pct"] is None
    assert payload["bay_utilization_pct"] is None


def test_repair_orders_filter_dealer_search_urgency_and_paginate(client):
    response = client.get(
        "/api/repair-orders",
        params={"dealer_id": "D1", "page": 1, "page_size": 1, "urgency": 3},
    )

    assert response.status_code == 200
    payload = response.json()
    assert [item["ro_id"] for item in payload["items"]] == ["RO-1"]
    assert payload["pagination"] == {
        "page": 1,
        "page_size": 1,
        "total": 1,
        "total_pages": 1,
    }
    assert payload["items"][0]["required_parts"] == [
        {"part_id": "P-OE", "name": "Brake pad", "qty": 1}
    ]
    assert "status" not in payload["items"][0]

    second_dealer = client.get(
        "/api/repair-orders",
        params={"dealer_id": "D2"},
    )
    second_page = client.get(
        "/api/repair-orders",
        params={"dealer_id": "D1", "page": 2, "page_size": 1},
    )
    assert [item["ro_id"] for item in second_dealer.json()["items"]] == ["RO-3"]
    assert [item["ro_id"] for item in second_page.json()["items"]] == ["RO-2"]
    assert second_page.json()["pagination"]["total"] == 2


def test_repair_orders_query_and_empty_page_are_database_backed(client):
    found = client.get(
        "/api/repair-orders",
        params={"dealer_id": "D1", "q": "inspection"},
    )
    empty = client.get(
        "/api/repair-orders",
        params={"dealer_id": "D3", "page": 2},
    )

    assert [item["ro_id"] for item in found.json()["items"]] == ["RO-2"]
    assert empty.json() == {
        "items": [],
        "pagination": {"page": 2, "page_size": 20, "total": 0, "total_pages": 0},
    }


def test_inventory_filters_dealer_and_computes_available_quantity(client):
    response = client.get("/api/inventory", params={"dealer_id": "D2", "part_id": "P-OE"})

    assert response.status_code == 200
    assert response.json()["items"] == [
        {
            "location_id": "D2",
            "dealer_name": "North",
            "part_id": "P-OE",
            "part_name": "Brake pad",
            "unit_price_inr": 1000,
            "on_hand": 2,
            "reserved": 0,
            "damaged": 1,
            "reorder_point": 1,
            "available": 1,
        }
    ]


def test_parts_search_uses_fitment_interchange_inventory_and_transfer_rows(client):
    response = client.get(
        "/api/parts/search",
        params={"oem": "P-OE", "ro": "RO-1"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["offers"] == [
        {
            "dealer": "D2",
            "dealer_name": "North",
            "part": "P-OE",
            "alt": False,
            "avail": 1,
            "unit_price": 1000,
            "fee": 350,
            "eta": 45,
            "delay": 0,
            "rel": 0.95,
            "km": 18,
        },
        {
            "dealer": "D2",
            "dealer_name": "North",
            "part": "P-ALT",
            "alt": True,
            "avail": 3,
            "unit_price": 800,
            "fee": 350,
            "eta": 70,
            "delay": 25,
            "rel": 0.95,
            "km": 18,
        },
    ]
    reasons = " ".join(item["reason"] for item in payload["rejected"])
    assert "Not an approved interchange" in reasons
    assert "does not fit Maruti Swift 2020" in reasons


def test_parts_search_without_repair_order_does_not_offer_unverified_alternatives(client):
    response = client.get("/api/parts/search", params={"oem": "P-OE"})

    assert response.status_code == 200
    assert {offer["part"] for offer in response.json()["offers"]} == {"P-OE"}
    assert any(
        item["reason"]
        == "Vehicle fitment cannot be verified without a repair order"
        for item in response.json()["rejected"]
    )


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/api/repair-orders", {"dealer_id": "D1", "page": 0}),
        ("/api/repair-orders", {"dealer_id": "D1", "page_size": 101}),
        ("/api/repair-orders", {"dealer_id": "D1", "urgency": 4}),
        ("/api/inventory", {"dealer_id": " "}),
        ("/api/parts/search", {"oem": ""}),
    ],
)
def test_invalid_parameters_use_consistent_validation_error(client, path, params):
    response = client.get(path, params=params)

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert isinstance(response.json()["detail"], list)


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/api/dashboard", {"dealer_id": "UNKNOWN"}),
        ("/api/repair-orders", {"dealer_id": "UNKNOWN"}),
        ("/api/inventory", {"dealer_id": "UNKNOWN"}),
        ("/api/inventory", {"dealer_id": "D1", "part_id": "UNKNOWN"}),
        ("/api/parts/search", {"oem": "UNKNOWN"}),
        ("/api/parts/search", {"oem": "P-OE", "ro": "UNKNOWN"}),
    ],
)
def test_unknown_records_return_consistent_not_found_error(client, path, params):
    response = client.get(path, params=params)

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"
    assert isinstance(response.json()["detail"], str)


def test_database_errors_return_json_503_without_database_details(client):
    def fail_query(_connection, _cursor, _statement, _parameters, _context, _executemany):
        raise OperationalError("SELECT", {}, RuntimeError("test database failure"))

    bind = client.app.state.read_test_engine
    event.listen(bind, "before_cursor_execute", fail_query)
    try:
        response = client.get("/api/dashboard", params={"dealer_id": "D1"})
    finally:
        event.remove(bind, "before_cursor_execute", fail_query)

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Database unavailable",
        "code": "database_unavailable",
    }
