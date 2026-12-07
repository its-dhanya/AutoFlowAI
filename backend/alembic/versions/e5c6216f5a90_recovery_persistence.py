"""Persist approved recovery plans and disruption replans.

Revision ID: e5c6216f5a90
Revises: c4e8a1f2d7b3
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e5c6216f5a90"
down_revision: Union[str, None] = "c4e8a1f2d7b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "recovery_approvals",
        sa.Column("approval_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("dealer_id", sa.Text(), nullable=False),
        sa.Column("day_index", sa.Integer(), nullable=False),
        sa.Column("service_date", sa.Text(), nullable=True),
        sa.Column("policy", sa.Text(), nullable=False),
        sa.Column("trigger", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("reservations", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("approval_id"),
    )
    op.create_index(
        "uq_recovery_approvals_current_scope",
        "recovery_approvals",
        ["dealer_id", "day_index"],
        unique=True,
        postgresql_where=sa.text("status IN ('active', 'pending_replan')"),
        sqlite_where=sa.text("status IN ('active', 'pending_replan')"),
    )
    op.create_index(
        "ix_recovery_approvals_scope_created",
        "recovery_approvals",
        ["dealer_id", "day_index", "created_at"],
    )

    op.create_table(
        "recovery_replans",
        sa.Column("replan_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("approval_id", sa.Integer(), nullable=True),
        sa.Column("resolved_approval_id", sa.Integer(), nullable=True),
        sa.Column("dealer_id", sa.Text(), nullable=False),
        sa.Column("day_index", sa.Integer(), nullable=False),
        sa.Column("service_date", sa.Text(), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("previous_state", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["approval_id"], ["recovery_approvals.approval_id"]),
        sa.ForeignKeyConstraint(["resolved_approval_id"], ["recovery_approvals.approval_id"]),
        sa.PrimaryKeyConstraint("replan_id"),
    )
    op.create_index(
        "ix_recovery_replans_scope_status",
        "recovery_replans",
        ["dealer_id", "day_index", "status"],
    )
    op.create_index("ix_recovery_replans_approval", "recovery_replans", ["approval_id"])


def downgrade() -> None:
    op.drop_table("recovery_replans")
    op.drop_table("recovery_approvals")
