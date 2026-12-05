"""Day-by-day history and disruption breakdowns for the Analytics charts (two queries each, aggregated in SQL)."""
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..models import Disruption, HistoryOrder


def history_by_day(session: Session, dealer_id: str, days: int) -> list[dict]:
    rows = session.execute(
        select(
            HistoryOrder.date,
            func.count(),
            func.sum(case((HistoryOrder.late_min > 0, 1), else_=0)),
            func.sum(HistoryOrder.late_min),
            func.avg(HistoryOrder.completed_min - HistoryOrder.arrival_min),
        )
        .where(HistoryOrder.dealer_id == dealer_id)
        .group_by(HistoryOrder.date)
        .order_by(HistoryOrder.date.desc())
        .limit(days)
    ).all()
    out = []
    for day, orders, late, lateness, turnaround in reversed(rows):
        late = int(late or 0)
        out.append({
            "date": day.isoformat() if hasattr(day, "isoformat") else str(day),
            "orders": int(orders),
            "on_time": int(orders) - late,
            "late": late,
            "lateness_min": int(lateness or 0),
            "on_time_rate_pct": round(100 * (int(orders) - late) / orders, 1) if orders else None,
            "avg_turnaround_min": round(float(turnaround), 1) if turnaround is not None else None,
        })
    return out


def disruption_breakdown(session: Session, dealer_id: str) -> dict:
    by_type = session.execute(
        select(Disruption.period, Disruption.type, func.count(), func.sum(Disruption.duration_min))
        .where(Disruption.dealer_id == dealer_id)
        .group_by(Disruption.period, Disruption.type)
        .order_by(Disruption.period, Disruption.type)
    ).all()
    by_cause = session.execute(
        select(Disruption.cause, func.count())
        .where(Disruption.dealer_id == dealer_id)
        .group_by(Disruption.cause)
        .order_by(func.count().desc())
        .limit(8)
    ).all()
    return {
        "by_type": [{"period": p, "type": t, "count": int(n), "minutes": int(m or 0)} for p, t, n, m in by_type],
        "by_cause": [{"cause": c, "count": int(n)} for c, n in by_cause],
    }
