"""Import and register all generated source-data ORM models."""
from .history import HistoryOrder
from .master_data import Bay, Dealer, Part, Technician, Vehicle
from .operations import (
    DealerInventory,
    Disruption,
    Interchange,
    PartFitment,
    RecoveryApproval,
    RecoveryReplan,
    RepairOrder,
    RepairOrderPart,
    TransferMatrix,
    validate_disruption_target,
)

__all__ = [
    "Bay",
    "Dealer",
    "DealerInventory",
    "Disruption",
    "HistoryOrder",
    "Interchange",
    "Part",
    "PartFitment",
    "RecoveryApproval",
    "RecoveryReplan",
    "RepairOrder",
    "RepairOrderPart",
    "Technician",
    "TransferMatrix",
    "Vehicle",
    "validate_disruption_target",
]
