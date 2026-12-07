import csv
from datetime import date
from pathlib import Path

import pytest

from sqlalchemy import Boolean, Date, Integer, Numeric, SmallInteger, Text
from sqlalchemy.orm import configure_mappers

from backend.app.db.base import Base
from backend.app.db.models import (
    Bay,
    Dealer,
    DealerInventory,
    Disruption,
    HistoryOrder,
    Interchange,
    Part,
    PartFitment,
    RecoveryApproval,
    RecoveryReplan,
    RepairOrder,
    RepairOrderPart,
    Technician,
    TransferMatrix,
    Vehicle,
    validate_disruption_target,
)


EXPECTED_MODELS = {
    "dealers": Dealer,
    "transfer_matrix": TransferMatrix,
    "technicians": Technician,
    "bays": Bay,
    "vehicles": Vehicle,
    "parts": Part,
    "part_fitment": PartFitment,
    "interchange": Interchange,
    "dealer_inventory": DealerInventory,
    "repair_orders": RepairOrder,
    "ro_parts": RepairOrderPart,
    "disruptions": Disruption,
    "history_orders": HistoryOrder,
}

PERSISTENCE_MODELS = {
    "recovery_approvals": RecoveryApproval,
    "recovery_replans": RecoveryReplan,
}


def test_all_generated_dataset_models_are_registered():
    assert set(Base.metadata.tables) == set(EXPECTED_MODELS) | set(PERSISTENCE_MODELS)
    for table_name, model in EXPECTED_MODELS.items():
        assert model.__table__ is Base.metadata.tables[table_name]
    for table_name, model in PERSISTENCE_MODELS.items():
        assert model.__table__ is Base.metadata.tables[table_name]


def test_model_columns_match_generated_csv_headers():
    generated_dir = Path(__file__).resolve().parents[1] / "data" / "generated"
    for table_name, model in EXPECTED_MODELS.items():
        with (generated_dir / f"{table_name}.csv").open(
            newline="",
            encoding="utf-8-sig",
        ) as csv_file:
            headers = next(csv.reader(csv_file))
        assert set(model.__table__.columns.keys()) == set(headers)


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        (Dealer, {"dealer_id"}),
        (TransferMatrix, {"from_id", "to_id"}),
        (Technician, {"tech_id"}),
        (Bay, {"bay_id"}),
        (Vehicle, {"vehicle_id"}),
        (Part, {"part_id"}),
        (PartFitment, {"part_id", "make", "model", "year_from", "year_to"}),
        (Interchange, {"part_a", "part_b"}),
        (DealerInventory, {"location_id", "part_id"}),
        (RepairOrder, {"ro_id"}),
        (RepairOrderPart, {"ro_id", "part_id"}),
        (Disruption, {"disruption_id"}),
        (HistoryOrder, {"ro_id"}),
    ],
)
def test_primary_keys_match_dataset_keys(model, expected):
    assert {column.name for column in model.__table__.primary_key.columns} == expected


def test_foreign_keys_reference_registered_source_tables():
    expected = {
        "technicians.dealer_id": "dealers.dealer_id",
        "bays.dealer_id": "dealers.dealer_id",
        "vehicles.home_dealer_id": "dealers.dealer_id",
        "parts.unique_to_dealer": "dealers.dealer_id",
        "transfer_matrix.from_id": "dealers.dealer_id",
        "transfer_matrix.to_id": "dealers.dealer_id",
        "part_fitment.part_id": "parts.part_id",
        "interchange.part_a": "parts.part_id",
        "interchange.part_b": "parts.part_id",
        "dealer_inventory.location_id": "dealers.dealer_id",
        "dealer_inventory.part_id": "parts.part_id",
        "repair_orders.dealer_id": "dealers.dealer_id",
        "repair_orders.vehicle_id": "vehicles.vehicle_id",
        "ro_parts.ro_id": "repair_orders.ro_id",
        "ro_parts.part_id": "parts.part_id",
        "disruptions.dealer_id": "dealers.dealer_id",
        "disruptions.part_id": "parts.part_id",
        "history_orders.dealer_id": "dealers.dealer_id",
        "history_orders.vehicle_id": "vehicles.vehicle_id",
        "history_orders.disruption_id": "disruptions.disruption_id",
        "recovery_replans.approval_id": "recovery_approvals.approval_id",
        "recovery_replans.resolved_approval_id": "recovery_approvals.approval_id",
    }

    actual = {}
    for table in Base.metadata.tables.values():
        for column in table.columns:
            for foreign_key in column.foreign_keys:
                actual[f"{table.name}.{column.name}"] = str(foreign_key.target_fullname)

    assert actual == expected
    assert not Disruption.__table__.c.target_id.foreign_keys


def test_only_actual_nullable_csv_columns_are_nullable():
    nullable_columns = {
        f"{table.name}.{column.name}"
        for table in (Base.metadata.tables[name] for name in EXPECTED_MODELS)
        for column in table.columns
        if column.nullable
    }
    assert nullable_columns == {
        "parts.unique_to_dealer",
        "disruptions.part_id",
        "history_orders.disruption_id",
    }


def test_csv_columns_use_postgresql_compatible_types():
    assert isinstance(Dealer.__table__.c.x_km.type, Integer)
    assert isinstance(Technician.__table__.c.level_1to3.type, SmallInteger)
    assert isinstance(TransferMatrix.__table__.c.reliability.type, Numeric)
    assert isinstance(RepairOrder.__table__.c.date.type, Date)
    assert isinstance(Interchange.__table__.c.oem_approved.type, Boolean)
    assert isinstance(Disruption.__table__.c.surprise.type, Boolean)
    assert isinstance(Technician.__table__.c.skills.type, Text)
    assert isinstance(RepairOrder.__table__.c.bay_types.type, Text)


def test_relationship_mappers_configure_without_circular_imports():
    configure_mappers()
    assert "technicians" in Dealer.__mapper__.relationships
    assert "bays" in Dealer.__mapper__.relationships
    assert "vehicles" in Dealer.__mapper__.relationships
    assert "inventory" in Dealer.__mapper__.relationships
    assert "repair_orders" in Dealer.__mapper__.relationships
    assert "repair_orders" in Vehicle.__mapper__.relationships
    assert "required_parts" in RepairOrder.__mapper__.relationships
    assert "inventory" in Part.__mapper__.relationships
    assert "fitments" in Part.__mapper__.relationships


def test_disruption_target_validation_is_type_aware():
    technician = Technician(
        tech_id="D1-T01",
        dealer_id="D1",
        name="Ravi",
        skills="brakes|general",
        level_1to3=2,
        shift_start_min=0,
        shift_end_min=540,
    )
    bay = Bay(bay_id="D1-B01", dealer_id="D1", bay_type="lift")
    part = Part(
        part_id="PART-1",
        name="Part",
        category="CAT",
        variant="OE",
        unit_price_inr=100,
        scope="common",
    )

    order = RepairOrder(ro_id="RO-1", dealer_id="D1")

    class FakeSession:
        objects = {
            (Technician, "D1-T01"): technician,
            (Bay, "D1-B01"): bay,
            (Part, "PART-1"): part,
            (RepairOrder, "RO-1"): order,
        }

        def get(self, model, key):
            return self.objects.get((model, key))

    session = FakeSession()
    validate_disruption_target(
        session,
        Disruption(
            disruption_id="X1",
            period="upcoming",
            dealer_id="D1",
            type="tech_absent",
            target_id="D1-T01",
            day_index=0,
            date=date(2026, 12, 8),
            start_min=0,
            duration_min=600,
            cause="Sick leave",
            surprise=True,
        ),
    )
    validate_disruption_target(
        session,
        Disruption(
            disruption_id="X2",
            period="upcoming",
            dealer_id="D1",
            type="bay_down",
            target_id="D1-B01",
            day_index=0,
            date=date(2026, 12, 8),
            start_min=0,
            duration_min=60,
            cause="Repair",
            surprise=False,
        ),
    )
    validate_disruption_target(
        session,
        Disruption(
            disruption_id="X3",
            period="upcoming",
            dealer_id="D2",
            type="part_delayed",
            target_id="RO-1",
            part_id="PART-1",
            day_index=0,
            date=date(2026, 12, 8),
            start_min=0,
            duration_min=120,
            cause="Transport",
            surprise=True,
        ),
    )
    # a part delay must name the part it delays, and only part delays may name a part
    with pytest.raises(ValueError, match="must name a known part"):
        validate_disruption_target(
            session,
            Disruption(disruption_id="X3b", period="upcoming", dealer_id="D2", type="part_delayed",
                       target_id="RO-1", part_id=None, day_index=0, date=date(2026, 12, 8),
                       start_min=0, duration_min=120, cause="Transport", surprise=True),
        )
    with pytest.raises(ValueError, match="Only part_delayed"):
        validate_disruption_target(
            session,
            Disruption(disruption_id="X3c", period="upcoming", dealer_id="D1", type="bay_down",
                       target_id="D1-B01", part_id="PART-1", day_index=0, date=date(2026, 12, 8),
                       start_min=0, duration_min=60, cause="Repair", surprise=False),
        )

    with pytest.raises(ValueError, match="Unsupported disruption type"):
        validate_disruption_target(
            session,
            Disruption(
                disruption_id="X4",
                period="upcoming",
                dealer_id="D1",
                type="unknown",
                target_id="X",
                day_index=0,
                date=date(2026, 12, 8),
                start_min=0,
                duration_min=60,
                cause="Unknown",
                surprise=False,
            ),
        )

    with pytest.raises(ValueError, match="does not exist"):
        validate_disruption_target(
            session,
            Disruption(
                disruption_id="X5",
                period="upcoming",
                dealer_id="D1",
                type="tech_absent",
                target_id="missing-tech",
                day_index=0,
                date=date(2026, 12, 8),
                start_min=0,
                duration_min=60,
                cause="Sick leave",
                surprise=False,
            ),
        )

    with pytest.raises(ValueError, match="does not belong"):
        validate_disruption_target(
            session,
            Disruption(
                disruption_id="X6",
                period="upcoming",
                dealer_id="D2",
                type="tech_absent",
                target_id="D1-T01",
                day_index=0,
                date=date(2026, 12, 8),
                start_min=0,
                duration_min=60,
                cause="Sick leave",
                surprise=False,
            ),
        )
