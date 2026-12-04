"""Create the generated source-data schema.

Revision ID: b7d3c9e6a412
Revises:
Create Date: 2026-12-04
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b7d3c9e6a412"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "dealers",
        sa.Column("dealer_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("x_km", sa.Integer(), nullable=False),
        sa.Column("y_km", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("dealer_id"),
    )
    op.create_table(
        "bays",
        sa.Column("bay_id", sa.Text(), nullable=False),
        sa.Column("dealer_id", sa.Text(), nullable=False),
        sa.Column("bay_type", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["dealer_id"], ["dealers.dealer_id"]),
        sa.PrimaryKeyConstraint("bay_id"),
    )
    op.create_table(
        "disruptions",
        sa.Column("disruption_id", sa.Text(), nullable=False),
        sa.Column("period", sa.Text(), nullable=False),
        sa.Column("dealer_id", sa.Text(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("target_id", sa.Text(), nullable=False),
        sa.Column("day_index", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("start_min", sa.Integer(), nullable=False),
        sa.Column("duration_min", sa.Integer(), nullable=False),
        sa.Column("cause", sa.Text(), nullable=False),
        sa.Column("surprise", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["dealer_id"], ["dealers.dealer_id"]),
        sa.PrimaryKeyConstraint("disruption_id"),
    )
    op.create_table(
        "parts",
        sa.Column("part_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("variant", sa.Text(), nullable=False),
        sa.Column("unit_price_inr", sa.Integer(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("unique_to_dealer", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["unique_to_dealer"], ["dealers.dealer_id"]),
        sa.PrimaryKeyConstraint("part_id"),
    )
    op.create_table(
        "technicians",
        sa.Column("tech_id", sa.Text(), nullable=False),
        sa.Column("dealer_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("skills", sa.Text(), nullable=False),
        sa.Column("level_1to3", sa.SmallInteger(), nullable=False),
        sa.Column("shift_start_min", sa.Integer(), nullable=False),
        sa.Column("shift_end_min", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["dealer_id"], ["dealers.dealer_id"]),
        sa.PrimaryKeyConstraint("tech_id"),
    )
    op.create_table(
        "transfer_matrix",
        sa.Column("from_id", sa.Text(), nullable=False),
        sa.Column("to_id", sa.Text(), nullable=False),
        sa.Column("km", sa.Integer(), nullable=False),
        sa.Column("eta_min", sa.Integer(), nullable=False),
        sa.Column("fee_inr", sa.Integer(), nullable=False),
        sa.Column("reliability", sa.Numeric(precision=3, scale=2), nullable=False),
        sa.ForeignKeyConstraint(["from_id"], ["dealers.dealer_id"]),
        sa.ForeignKeyConstraint(["to_id"], ["dealers.dealer_id"]),
        sa.PrimaryKeyConstraint("from_id", "to_id"),
    )
    op.create_table(
        "vehicles",
        sa.Column("vehicle_id", sa.Text(), nullable=False),
        sa.Column("make", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("model_code", sa.Text(), nullable=False),
        sa.Column("year", sa.SmallInteger(), nullable=False),
        sa.Column("mileage_km", sa.Integer(), nullable=False),
        sa.Column("home_dealer_id", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["home_dealer_id"], ["dealers.dealer_id"]),
        sa.PrimaryKeyConstraint("vehicle_id"),
    )
    op.create_table(
        "dealer_inventory",
        sa.Column("location_id", sa.Text(), nullable=False),
        sa.Column("part_id", sa.Text(), nullable=False),
        sa.Column("on_hand", sa.Integer(), nullable=False),
        sa.Column("reserved", sa.Integer(), nullable=False),
        sa.Column("damaged", sa.Integer(), nullable=False),
        sa.Column("reorder_point", sa.Integer(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["location_id"], ["dealers.dealer_id"]),
        sa.ForeignKeyConstraint(["part_id"], ["parts.part_id"]),
        sa.PrimaryKeyConstraint("location_id", "part_id"),
    )
    op.create_table(
        "history_orders",
        sa.Column("ro_id", sa.Text(), nullable=False),
        sa.Column("dealer_id", sa.Text(), nullable=False),
        sa.Column("vehicle_id", sa.Text(), nullable=False),
        sa.Column("job", sa.Text(), nullable=False),
        sa.Column("urgency_1to3", sa.SmallInteger(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("arrival_min", sa.Integer(), nullable=False),
        sa.Column("planned_duration_min", sa.Integer(), nullable=False),
        sa.Column("actual_duration_min", sa.Integer(), nullable=False),
        sa.Column("promised_min", sa.Integer(), nullable=False),
        sa.Column("completed_min", sa.Integer(), nullable=False),
        sa.Column("late_min", sa.Integer(), nullable=False),
        sa.Column("delay_cause", sa.Text(), nullable=False),
        sa.Column("delay_min", sa.Integer(), nullable=False),
        sa.Column("disruption_id", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["dealer_id"], ["dealers.dealer_id"]),
        sa.ForeignKeyConstraint(["disruption_id"], ["disruptions.disruption_id"]),
        sa.ForeignKeyConstraint(["vehicle_id"], ["vehicles.vehicle_id"]),
        sa.PrimaryKeyConstraint("ro_id"),
    )
    op.create_table(
        "interchange",
        sa.Column("part_a", sa.Text(), nullable=False),
        sa.Column("part_b", sa.Text(), nullable=False),
        sa.Column("oem_approved", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["part_a"], ["parts.part_id"]),
        sa.ForeignKeyConstraint(["part_b"], ["parts.part_id"]),
        sa.PrimaryKeyConstraint("part_a", "part_b"),
    )
    op.create_table(
        "part_fitment",
        sa.Column("part_id", sa.Text(), nullable=False),
        sa.Column("make", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("year_from", sa.SmallInteger(), nullable=False),
        sa.Column("year_to", sa.SmallInteger(), nullable=False),
        sa.ForeignKeyConstraint(["part_id"], ["parts.part_id"]),
        sa.PrimaryKeyConstraint("part_id", "make", "model", "year_from", "year_to"),
    )
    op.create_table(
        "repair_orders",
        sa.Column("ro_id", sa.Text(), nullable=False),
        sa.Column("dealer_id", sa.Text(), nullable=False),
        sa.Column("vehicle_id", sa.Text(), nullable=False),
        sa.Column("job", sa.Text(), nullable=False),
        sa.Column("skill", sa.Text(), nullable=False),
        sa.Column("duration_min", sa.Integer(), nullable=False),
        sa.Column("bay_types", sa.Text(), nullable=False),
        sa.Column("urgency_1to3", sa.SmallInteger(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("day_index", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("arrival_min", sa.Integer(), nullable=False),
        sa.Column("promised_min", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["dealer_id"], ["dealers.dealer_id"]),
        sa.ForeignKeyConstraint(["vehicle_id"], ["vehicles.vehicle_id"]),
        sa.PrimaryKeyConstraint("ro_id"),
    )
    op.create_table(
        "ro_parts",
        sa.Column("ro_id", sa.Text(), nullable=False),
        sa.Column("part_id", sa.Text(), nullable=False),
        sa.Column("qty", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["part_id"], ["parts.part_id"]),
        sa.ForeignKeyConstraint(["ro_id"], ["repair_orders.ro_id"]),
        sa.PrimaryKeyConstraint("ro_id", "part_id"),
    )

    op.create_index("ix_bays_dealer_id", "bays", ["dealer_id"], unique=False)
    op.create_index(
        "ix_disruptions_dealer_date_type",
        "disruptions",
        ["dealer_id", "date", "type"],
        unique=False,
    )
    op.create_index("ix_parts_unique_to_dealer", "parts", ["unique_to_dealer"], unique=False)
    op.create_index("ix_technicians_dealer_id", "technicians", ["dealer_id"], unique=False)
    op.create_index(
        "ix_transfer_matrix_to_from",
        "transfer_matrix",
        ["to_id", "from_id"],
        unique=False,
    )
    op.create_index(
        "ix_vehicles_home_dealer_id",
        "vehicles",
        ["home_dealer_id"],
        unique=False,
    )
    op.create_index(
        "ix_dealer_inventory_part_id",
        "dealer_inventory",
        ["part_id"],
        unique=False,
    )
    op.create_index(
        "ix_history_orders_vehicle_id",
        "history_orders",
        ["vehicle_id"],
        unique=False,
    )
    op.create_index(
        "ix_history_orders_disruption_id",
        "history_orders",
        ["disruption_id"],
        unique=False,
    )
    op.create_index(
        "ix_history_orders_dealer_date",
        "history_orders",
        ["dealer_id", "date"],
        unique=False,
    )
    op.create_index("ix_interchange_part_b", "interchange", ["part_b"], unique=False)
    op.create_index(
        "ix_part_fitment_vehicle",
        "part_fitment",
        ["make", "model", "year_from", "year_to"],
        unique=False,
    )
    op.create_index(
        "ix_repair_orders_dealer_day",
        "repair_orders",
        ["dealer_id", "day_index"],
        unique=False,
    )
    op.create_index(
        "ix_repair_orders_vehicle_id",
        "repair_orders",
        ["vehicle_id"],
        unique=False,
    )
    op.create_index("ix_ro_parts_part_id", "ro_parts", ["part_id"], unique=False)


def downgrade() -> None:
    op.drop_table("ro_parts")
    op.drop_table("repair_orders")
    op.drop_table("part_fitment")
    op.drop_table("interchange")
    op.drop_table("history_orders")
    op.drop_table("dealer_inventory")
    op.drop_table("vehicles")
    op.drop_table("transfer_matrix")
    op.drop_table("technicians")
    op.drop_table("parts")
    op.drop_table("disruptions")
    op.drop_table("bays")
    op.drop_table("dealers")
