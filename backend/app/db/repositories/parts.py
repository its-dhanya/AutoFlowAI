from datetime import date

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ..models import (
    Dealer,
    DealerInventory,
    Disruption,
    Interchange,
    Part,
    PartFitment,
    RepairOrder,
    TransferMatrix,
    Vehicle,
)

DEFAULT_HOME_DEALER_ID = "D1"


def get_part(session: Session, part_id: str) -> Part | None:
    return session.get(Part, part_id)


def get_repair_order_context(
    session: Session,
    ro_id: str,
) -> tuple[RepairOrder, Vehicle] | None:
    row = session.execute(
        select(RepairOrder, Vehicle)
        .join(Vehicle, Vehicle.vehicle_id == RepairOrder.vehicle_id)
        .where(RepairOrder.ro_id == ro_id)
    ).one_or_none()
    return row


def find_part_offers(
    session: Session,
    required_part_id: str,
    destination_dealer_id: str,
) -> tuple[list[tuple[DealerInventory, Dealer, Part, TransferMatrix | None]], dict[str, bool]]:
    interchange_rows = session.scalars(
        select(Interchange).where(
            or_(
                Interchange.part_a == required_part_id,
                Interchange.part_b == required_part_id,
            )
        )
    ).all()
    interchange_approval = {
        (
            row.part_b
            if row.part_a == required_part_id
            else row.part_a
        ): row.oem_approved
        for row in interchange_rows
    }
    candidates = [required_part_id, *interchange_approval]

    route_condition = and_(
        TransferMatrix.from_id == DealerInventory.location_id,
        TransferMatrix.to_id == destination_dealer_id,
    )
    rows = session.execute(
        select(DealerInventory, Dealer, Part, TransferMatrix)
        .join(Dealer, Dealer.dealer_id == DealerInventory.location_id)
        .join(Part, Part.part_id == DealerInventory.part_id)
        .outerjoin(TransferMatrix, route_condition)
        .where(
            DealerInventory.part_id.in_(candidates),
            DealerInventory.location_id != destination_dealer_id,
        )
        .order_by(DealerInventory.location_id, DealerInventory.part_id)
    ).all()
    return list(rows), interchange_approval


def matching_fitments(
    session: Session,
    part_ids: list[str],
    make: str,
    model: str,
    year: int,
) -> set[str]:
    return set(
        session.scalars(
            select(PartFitment.part_id).where(
                PartFitment.part_id.in_(part_ids),
                PartFitment.make == make,
                PartFitment.model == model,
                PartFitment.year_from <= year,
                PartFitment.year_to >= year,
            )
        ).all()
    )


def get_planned_part_delays(
    session: Session,
    source_dealer_ids: set[str],
    part_ids: set[str],
    order_date: date | None,
) -> dict[tuple[str, str], int]:
    if not source_dealer_ids or not part_ids or order_date is None:
        return {}
    rows = session.execute(
        select(
            Disruption.dealer_id,
            Disruption.target_id,
            func.sum(Disruption.duration_min),
        )
        .where(
            Disruption.period == "upcoming",
            Disruption.type == "part_delayed",
            Disruption.date == order_date,
            Disruption.dealer_id.in_(source_dealer_ids),
            Disruption.target_id.in_(part_ids),
        )
        .group_by(Disruption.dealer_id, Disruption.target_id)
    ).all()
    return {(dealer_id, part_id): minutes for dealer_id, part_id, minutes in rows}
