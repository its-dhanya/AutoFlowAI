from sqlalchemy import case, distinct, func, select
from sqlalchemy.orm import Session

from ..models import (
    Bay,
    DealerInventory,
    Disruption,
    HistoryOrder,
    RepairOrder,
    Technician,
)


def get_repair_order_counts(session: Session, dealer_id: str) -> dict[str, int]:
    rows = session.execute(
        select(RepairOrder.urgency_1to3, func.count())
        .where(RepairOrder.dealer_id == dealer_id)
        .group_by(RepairOrder.urgency_1to3)
    ).all()
    counts = {urgency: count for urgency, count in rows}
    return {
        "total": sum(counts.values()),
        "urgency_1": counts.get(1, 0),
        "urgency_2": counts.get(2, 0),
        "urgency_3": counts.get(3, 0),
    }


def get_inventory_counts(session: Session, dealer_id: str) -> dict[str, int]:
    rows = session.execute(
        select(
            DealerInventory.on_hand,
            DealerInventory.reserved,
            DealerInventory.damaged,
            DealerInventory.reorder_point,
        ).where(DealerInventory.location_id == dealer_id)
    ).all()
    available = [
        max(on_hand - reserved - damaged, 0)
        for on_hand, reserved, damaged, _ in rows
    ]
    return {
        "inventory_rows": len(rows),
        "low_stock_rows": sum(
            1
            for row, quantity in zip(rows, available)
            if quantity <= row.reorder_point
        ),
        "out_of_stock_rows": sum(quantity == 0 for quantity in available),
    }


def get_resource_counts(session: Session, dealer_id: str) -> dict[str, int]:
    technicians = session.scalar(
        select(func.count()).select_from(Technician).where(
            Technician.dealer_id == dealer_id
        )
    )
    bays = session.scalar(
        select(func.count()).select_from(Bay).where(Bay.dealer_id == dealer_id)
    )
    upcoming_disruptions = session.scalar(
        select(func.count()).select_from(Disruption).where(
            Disruption.dealer_id == dealer_id,
            Disruption.period == "upcoming",
        )
    )
    affected_technicians = session.scalar(
        select(func.count(distinct(Disruption.target_id))).where(
            Disruption.dealer_id == dealer_id,
            Disruption.period == "upcoming",
            Disruption.type == "tech_absent",
        )
    )
    return {
        "technicians": technicians or 0,
        "technicians_with_upcoming_absence_disruptions": affected_technicians or 0,
        "bays": bays or 0,
        "upcoming_disruptions": upcoming_disruptions or 0,
    }


def get_historical_kpis(session: Session, dealer_id: str) -> dict[str, int | float | None]:
    row = session.execute(
        select(
            func.count(HistoryOrder.ro_id),
            func.sum(
                case(
                    (HistoryOrder.completed_min <= HistoryOrder.promised_min, 1),
                    else_=0,
                )
            ),
            func.sum(case((HistoryOrder.late_min > 0, 1), else_=0)),
            func.sum(HistoryOrder.late_min),
            func.avg(HistoryOrder.completed_min - HistoryOrder.arrival_min),
        ).where(HistoryOrder.dealer_id == dealer_id)
    ).one()
    orders, on_time, late, lateness, turnaround = row
    orders = orders or 0
    on_time = on_time or 0
    return {
        "orders": orders,
        "on_time_orders": on_time,
        "late_orders": late or 0,
        "on_time_rate_pct": round(on_time * 100 / orders, 1) if orders else None,
        "average_turnaround_min": round(float(turnaround), 1) if turnaround is not None else None,
        "total_lateness_min": lateness or 0,
    }
