"""Operational source-data models from the generated datasets.

These are imported snapshots only; mutable schedule and reservation state is
intentionally outside this model set.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, JSON, Numeric, SmallInteger, Text, func, text
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from ..base import Base
from .master_data import Bay, Dealer, Part, Technician, Vehicle

if TYPE_CHECKING:
    from .history import HistoryOrder


class TransferMatrix(Base):
    __tablename__ = "transfer_matrix"
    __table_args__ = (Index("ix_transfer_matrix_to_from", "to_id", "from_id"),)

    from_id: Mapped[str] = mapped_column(ForeignKey("dealers.dealer_id"), primary_key=True)
    to_id: Mapped[str] = mapped_column(ForeignKey("dealers.dealer_id"), primary_key=True)
    km: Mapped[int] = mapped_column(Integer, nullable=False)
    eta_min: Mapped[int] = mapped_column(Integer, nullable=False)
    fee_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    reliability: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False)

    source_dealer: Mapped[Dealer] = relationship(
        foreign_keys=[from_id],
        back_populates="transfer_routes_from",
    )
    destination_dealer: Mapped[Dealer] = relationship(
        foreign_keys=[to_id],
        back_populates="transfer_routes_to",
    )


class PartFitment(Base):
    __tablename__ = "part_fitment"
    __table_args__ = (
        Index("ix_part_fitment_vehicle", "make", "model", "year_from", "year_to"),
    )

    part_id: Mapped[str] = mapped_column(ForeignKey("parts.part_id"), primary_key=True)
    make: Mapped[str] = mapped_column(Text, primary_key=True)
    model: Mapped[str] = mapped_column(Text, primary_key=True)
    year_from: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    year_to: Mapped[int] = mapped_column(SmallInteger, primary_key=True)

    part: Mapped[Part] = relationship(back_populates="fitments")


class Interchange(Base):
    __tablename__ = "interchange"
    __table_args__ = (Index("ix_interchange_part_b", "part_b"),)

    part_a: Mapped[str] = mapped_column(ForeignKey("parts.part_id"), primary_key=True)
    part_b: Mapped[str] = mapped_column(ForeignKey("parts.part_id"), primary_key=True)
    oem_approved: Mapped[bool] = mapped_column(Boolean, nullable=False)

    original_part: Mapped[Part] = relationship(foreign_keys=[part_a])
    replacement_part: Mapped[Part] = relationship(foreign_keys=[part_b])


class DealerInventory(Base):
    __tablename__ = "dealer_inventory"
    __table_args__ = (Index("ix_dealer_inventory_part_id", "part_id"),)

    location_id: Mapped[str] = mapped_column(ForeignKey("dealers.dealer_id"), primary_key=True)
    part_id: Mapped[str] = mapped_column(ForeignKey("parts.part_id"), primary_key=True)
    on_hand: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved: Mapped[int] = mapped_column(Integer, nullable=False)
    damaged: Mapped[int] = mapped_column(Integer, nullable=False)
    reorder_point: Mapped[int] = mapped_column(Integer, nullable=False)
    scope: Mapped[str] = mapped_column(Text, nullable=False)

    dealer: Mapped[Dealer] = relationship(back_populates="inventory")
    part: Mapped[Part] = relationship(back_populates="inventory")


class RepairOrder(Base):
    __tablename__ = "repair_orders"
    __table_args__ = (
        Index("ix_repair_orders_dealer_day", "dealer_id", "day_index"),
        Index("ix_repair_orders_vehicle_id", "vehicle_id"),
    )

    ro_id: Mapped[str] = mapped_column(Text, primary_key=True)
    dealer_id: Mapped[str] = mapped_column(ForeignKey("dealers.dealer_id"), nullable=False)
    vehicle_id: Mapped[str] = mapped_column(ForeignKey("vehicles.vehicle_id"), nullable=False)
    job: Mapped[str] = mapped_column(Text, nullable=False)
    skill: Mapped[str] = mapped_column(Text, nullable=False)
    duration_min: Mapped[int] = mapped_column(Integer, nullable=False)
    bay_types: Mapped[str] = mapped_column(Text, nullable=False)
    urgency_1to3: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    day_index: Mapped[int] = mapped_column(Integer, nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    arrival_min: Mapped[int] = mapped_column(Integer, nullable=False)
    promised_min: Mapped[int] = mapped_column(Integer, nullable=False)

    dealer: Mapped[Dealer] = relationship(back_populates="repair_orders")
    vehicle: Mapped[Vehicle] = relationship(back_populates="repair_orders")
    required_parts: Mapped[list[RepairOrderPart]] = relationship(back_populates="repair_order")


class RepairOrderPart(Base):
    __tablename__ = "ro_parts"
    __table_args__ = (Index("ix_ro_parts_part_id", "part_id"),)

    ro_id: Mapped[str] = mapped_column(ForeignKey("repair_orders.ro_id"), primary_key=True)
    part_id: Mapped[str] = mapped_column(ForeignKey("parts.part_id"), primary_key=True)
    qty: Mapped[int] = mapped_column(Integer, nullable=False)

    repair_order: Mapped[RepairOrder] = relationship(back_populates="required_parts")
    part: Mapped[Part] = relationship(back_populates="repair_order_lines")


class RecoveryApproval(Base):
    """Audit record for an approved plan; status distinguishes active, released, and superseded.

    ``released`` means an explicit release ended the plan. ``superseded`` means a replacement
    approval or reset displaced it. Historical rows are retained in either case.
    """

    __tablename__ = "recovery_approvals"
    __table_args__ = (
        Index(
            "uq_recovery_approvals_current_scope",
            "dealer_id",
            "day_index",
            unique=True,
            postgresql_where=text("status IN ('active', 'pending_replan')"),
            sqlite_where=text("status IN ('active', 'pending_replan')"),
        ),
        Index("ix_recovery_approvals_scope_created", "dealer_id", "day_index", "created_at"),
    )

    approval_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dealer_id: Mapped[str] = mapped_column(Text, nullable=False)
    day_index: Mapped[int] = mapped_column(Integer, nullable=False)
    service_date: Mapped[str | None] = mapped_column(Text, nullable=True)
    policy: Mapped[str] = mapped_column(Text, nullable=False)
    trigger: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    reservations: Mapped[list] = mapped_column(JSON, nullable=False)
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class RecoveryReplan(Base):
    """A disruption replan proposal and its approval/dismissal audit status."""

    __tablename__ = "recovery_replans"
    __table_args__ = (
        Index("ix_recovery_replans_scope_status", "dealer_id", "day_index", "status"),
        Index("ix_recovery_replans_approval", "approval_id"),
    )

    replan_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    approval_id: Mapped[int | None] = mapped_column(ForeignKey("recovery_approvals.approval_id"), nullable=True)
    resolved_approval_id: Mapped[int | None] = mapped_column(
        ForeignKey("recovery_approvals.approval_id"), nullable=True
    )
    dealer_id: Mapped[str] = mapped_column(Text, nullable=False)
    day_index: Mapped[int] = mapped_column(Integer, nullable=False)
    service_date: Mapped[str | None] = mapped_column(Text, nullable=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    previous_state: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    resolved_at: Mapped[object | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Disruption(Base):
    __tablename__ = "disruptions"
    __table_args__ = (
        Index("ix_disruptions_dealer_date_type", "dealer_id", "date", "type"),
        Index("ix_disruptions_part_id", "part_id"),
    )

    disruption_id: Mapped[str] = mapped_column(Text, primary_key=True)
    period: Mapped[str] = mapped_column(Text, nullable=False)
    dealer_id: Mapped[str] = mapped_column(ForeignKey("dealers.dealer_id"), nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    target_id: Mapped[str] = mapped_column(Text, nullable=False)
    # part_delayed only: the part whose shipment is late. target_id is then the repair order waiting for it,
    # and dealer_id the dealer shipping it.
    part_id: Mapped[str | None] = mapped_column(ForeignKey("parts.part_id"), nullable=True)
    day_index: Mapped[int] = mapped_column(Integer, nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    start_min: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_min: Mapped[int] = mapped_column(Integer, nullable=False)
    cause: Mapped[str] = mapped_column(Text, nullable=False)
    surprise: Mapped[bool] = mapped_column(Boolean, nullable=False)

    dealer: Mapped[Dealer] = relationship()


_DISRUPTION_TARGET_MODELS = {
    "tech_absent": Technician,
    "bay_down": Bay,
    "part_delayed": RepairOrder,
}


def validate_disruption_target(session: Session, disruption: Disruption) -> None:
    """Validate target_id against the table selected by disruption.type.

    target_id intentionally has no conventional foreign key because its target
    table depends on the type. Technician and bay targets must belong to the
    disruption's dealer. A part delay targets the repair order waiting for the
    part and must name that part in part_id; its dealer is the one shipping it,
    so it is not checked against the repair order's dealer.
    """
    target_model = _DISRUPTION_TARGET_MODELS.get(disruption.type)
    if target_model is None:
        raise ValueError(f"Unsupported disruption type: {disruption.type}")

    target = session.get(target_model, disruption.target_id)
    if target is None:
        raise ValueError(
            f"Disruption target {disruption.target_id!r} does not exist for "
            f"type {disruption.type!r}"
        )
    if disruption.type in ("tech_absent", "bay_down") and target.dealer_id != disruption.dealer_id:
        raise ValueError(
            f"Disruption target {disruption.target_id!r} does not belong to "
            f"dealer {disruption.dealer_id!r}"
        )
    if disruption.type == "part_delayed":
        if not disruption.part_id or session.get(Part, disruption.part_id) is None:
            raise ValueError(
                f"Part delay {disruption.disruption_id!r} must name a known part in part_id"
            )
    elif disruption.part_id is not None:
        raise ValueError(
            f"Only part_delayed disruptions may set part_id (got {disruption.part_id!r})"
        )
