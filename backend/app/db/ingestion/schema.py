"""Explicit source CSV to ORM table mapping and dependency order."""
from dataclasses import dataclass

from sqlalchemy.orm import DeclarativeBase

from ..models import (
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


@dataclass(frozen=True)
class TableSpec:
    table_name: str
    filename: str
    model: type[DeclarativeBase]


TABLE_SPECS = (
    TableSpec("dealers", "dealers.csv", Dealer),
    TableSpec("parts", "parts.csv", Part),
    TableSpec("vehicles", "vehicles.csv", Vehicle),
    TableSpec("technicians", "technicians.csv", Technician),
    TableSpec("bays", "bays.csv", Bay),
    TableSpec("transfer_matrix", "transfer_matrix.csv", TransferMatrix),
    TableSpec("part_fitment", "part_fitment.csv", PartFitment),
    TableSpec("interchange", "interchange.csv", Interchange),
    TableSpec("dealer_inventory", "dealer_inventory.csv", DealerInventory),
    TableSpec("repair_orders", "repair_orders.csv", RepairOrder),
    TableSpec("disruptions", "disruptions.csv", Disruption),
    TableSpec("ro_parts", "ro_parts.csv", RepairOrderPart),
    TableSpec("history_orders", "history_orders.csv", HistoryOrder),
)

TABLE_ORDER = tuple(spec.table_name for spec in TABLE_SPECS)
SPEC_BY_NAME = {spec.table_name: spec for spec in TABLE_SPECS}
