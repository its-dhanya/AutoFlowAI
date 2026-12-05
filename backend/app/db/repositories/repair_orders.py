from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from ..models import RepairOrder, RepairOrderPart, Vehicle


def list_repair_orders(
    session: Session,
    dealer_id: str,
    page: int,
    page_size: int,
    urgency: int | None,
    query: str | None,
    day_index: int | None = None,
) -> tuple[list[RepairOrder], int]:
    statement = (
        select(RepairOrder)
        .join(RepairOrder.vehicle)
        .options(
            joinedload(RepairOrder.vehicle),
            selectinload(RepairOrder.required_parts).joinedload(RepairOrderPart.part),
        )
        .where(RepairOrder.dealer_id == dealer_id)
    )
    filters = []
    if urgency is not None:
        filters.append(RepairOrder.urgency_1to3 == urgency)
    if day_index is not None:
        filters.append(RepairOrder.day_index == day_index)
    normalized_query = (query or "").strip()
    if normalized_query:
        pattern = f"%{normalized_query}%"
        filters.append(
            or_(
                RepairOrder.ro_id.ilike(pattern),
                RepairOrder.job.ilike(pattern),
                RepairOrder.reason.ilike(pattern),
                Vehicle.make.ilike(pattern),
                Vehicle.model.ilike(pattern),
            )
        )
    if filters:
        statement = statement.where(and_(*filters))

    count_statement = (
        select(func.count(RepairOrder.ro_id))
        .join(RepairOrder.vehicle)
        .where(RepairOrder.dealer_id == dealer_id)
    )
    if filters:
        count_statement = count_statement.where(and_(*filters))
    total = session.scalar(count_statement) or 0
    items = session.scalars(
        statement.order_by(
            RepairOrder.date,
            RepairOrder.arrival_min,
            RepairOrder.ro_id,
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return items, total
