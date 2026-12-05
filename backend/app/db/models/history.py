"""Historical source-data models."""
from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import Date, ForeignKey, Index, Integer, SmallInteger, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..base import Base
from .master_data import Dealer, Vehicle

if TYPE_CHECKING:
    from .operations import Disruption


class HistoryOrder(Base):
    __tablename__ = "history_orders"
    __table_args__ = (
        Index("ix_history_orders_dealer_date", "dealer_id", "date"),
        Index("ix_history_orders_vehicle_id", "vehicle_id"),
        Index("ix_history_orders_disruption_id", "disruption_id"),
    )

    ro_id: Mapped[str] = mapped_column(Text, primary_key=True)
    dealer_id: Mapped[str] = mapped_column(ForeignKey("dealers.dealer_id"), nullable=False)
    vehicle_id: Mapped[str] = mapped_column(ForeignKey("vehicles.vehicle_id"), nullable=False)
    job: Mapped[str] = mapped_column(Text, nullable=False)
    urgency_1to3: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    arrival_min: Mapped[int] = mapped_column(Integer, nullable=False)
    planned_duration_min: Mapped[int] = mapped_column(Integer, nullable=False)
    actual_duration_min: Mapped[int] = mapped_column(Integer, nullable=False)
    promised_min: Mapped[int] = mapped_column(Integer, nullable=False)
    completed_min: Mapped[int] = mapped_column(Integer, nullable=False)
    late_min: Mapped[int] = mapped_column(Integer, nullable=False)
    delay_cause: Mapped[str] = mapped_column(Text, nullable=False)
    delay_min: Mapped[int] = mapped_column(Integer, nullable=False)
    disruption_id: Mapped[str | None] = mapped_column(
        ForeignKey("disruptions.disruption_id"),
        nullable=True,
    )

    dealer: Mapped[Dealer] = relationship(back_populates="history_orders")
    vehicle: Mapped[Vehicle] = relationship(back_populates="history_orders")
    disruption: Mapped[Disruption | None] = relationship()
