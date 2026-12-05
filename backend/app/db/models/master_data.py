"""Master data models imported from the generated source datasets."""
from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Index, Integer, SmallInteger, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..base import Base

if TYPE_CHECKING:
    from .history import HistoryOrder
    from .operations import (
        Bay,
        DealerInventory,
        PartFitment,
        RepairOrder,
        RepairOrderPart,
        Technician,
        TransferMatrix,
    )


class Dealer(Base):
    __tablename__ = "dealers"

    dealer_id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    x_km: Mapped[int] = mapped_column(Integer, nullable=False)
    y_km: Mapped[int] = mapped_column(Integer, nullable=False)

    technicians: Mapped[list[Technician]] = relationship(back_populates="dealer")
    bays: Mapped[list[Bay]] = relationship(back_populates="dealer")
    vehicles: Mapped[list[Vehicle]] = relationship(back_populates="home_dealer")
    parts_unique_to_dealer: Mapped[list[Part]] = relationship(
        back_populates="unique_to_dealer_dealer",
    )
    inventory: Mapped[list[DealerInventory]] = relationship(back_populates="dealer")
    repair_orders: Mapped[list[RepairOrder]] = relationship(back_populates="dealer")
    transfer_routes_from: Mapped[list[TransferMatrix]] = relationship(
        foreign_keys="TransferMatrix.from_id",
        back_populates="source_dealer",
    )
    transfer_routes_to: Mapped[list[TransferMatrix]] = relationship(
        foreign_keys="TransferMatrix.to_id",
        back_populates="destination_dealer",
    )
    history_orders: Mapped[list[HistoryOrder]] = relationship(back_populates="dealer")


class Technician(Base):
    __tablename__ = "technicians"
    __table_args__ = (Index("ix_technicians_dealer_id", "dealer_id"),)

    tech_id: Mapped[str] = mapped_column(Text, primary_key=True)
    dealer_id: Mapped[str] = mapped_column(ForeignKey("dealers.dealer_id"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    skills: Mapped[str] = mapped_column(Text, nullable=False)
    level_1to3: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    shift_start_min: Mapped[int] = mapped_column(Integer, nullable=False)
    shift_end_min: Mapped[int] = mapped_column(Integer, nullable=False)

    dealer: Mapped[Dealer] = relationship(back_populates="technicians")


class Bay(Base):
    __tablename__ = "bays"
    __table_args__ = (Index("ix_bays_dealer_id", "dealer_id"),)

    bay_id: Mapped[str] = mapped_column(Text, primary_key=True)
    dealer_id: Mapped[str] = mapped_column(ForeignKey("dealers.dealer_id"), nullable=False)
    bay_type: Mapped[str] = mapped_column(Text, nullable=False)

    dealer: Mapped[Dealer] = relationship(back_populates="bays")


class Vehicle(Base):
    __tablename__ = "vehicles"
    __table_args__ = (Index("ix_vehicles_home_dealer_id", "home_dealer_id"),)

    vehicle_id: Mapped[str] = mapped_column(Text, primary_key=True)
    make: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(Text, nullable=False)
    model_code: Mapped[str] = mapped_column(Text, nullable=False)
    year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    mileage_km: Mapped[int] = mapped_column(Integer, nullable=False)
    home_dealer_id: Mapped[str] = mapped_column(ForeignKey("dealers.dealer_id"), nullable=False)

    home_dealer: Mapped[Dealer] = relationship(back_populates="vehicles")
    repair_orders: Mapped[list[RepairOrder]] = relationship(back_populates="vehicle")
    history_orders: Mapped[list[HistoryOrder]] = relationship(back_populates="vehicle")


class Part(Base):
    __tablename__ = "parts"
    __table_args__ = (Index("ix_parts_unique_to_dealer", "unique_to_dealer"),)

    part_id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    variant: Mapped[str] = mapped_column(Text, nullable=False)
    unit_price_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    scope: Mapped[str] = mapped_column(Text, nullable=False)
    unique_to_dealer: Mapped[str | None] = mapped_column(
        ForeignKey("dealers.dealer_id"),
        nullable=True,
    )

    unique_to_dealer_dealer: Mapped[Dealer | None] = relationship(
        back_populates="parts_unique_to_dealer",
    )
    inventory: Mapped[list[DealerInventory]] = relationship(back_populates="part")
    fitments: Mapped[list[PartFitment]] = relationship(back_populates="part")
    repair_order_lines: Mapped[list[RepairOrderPart]] = relationship(back_populates="part")

