"""Part delays name the repair order (target_id) and the delayed part (part_id).

The generated dataset now records a part delay against the repair order waiting
for the part, with the part in a new part_id column. Rows written by the first
schema kept the part in target_id; they are carried over into part_id here, but
reload the disruptions table from data/generated to get the repair-order targets.

Revision ID: c4e8a1f2d7b3
Revises: b7d3c9e6a412
Create Date: 2026-12-05
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c4e8a1f2d7b3"
down_revision: Union[str, None] = "b7d3c9e6a412"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("disruptions", sa.Column("part_id", sa.Text(), nullable=True))
    op.create_foreign_key(
        "fk_disruptions_part_id_parts", "disruptions", "parts", ["part_id"], ["part_id"]
    )
    op.create_index("ix_disruptions_part_id", "disruptions", ["part_id"])
    op.execute(
        "UPDATE disruptions SET part_id = target_id "
        "WHERE type = 'part_delayed' AND part_id IS NULL "
        "AND target_id IN (SELECT part_id FROM parts)"
    )


def downgrade() -> None:
    op.drop_index("ix_disruptions_part_id", table_name="disruptions")
    op.drop_constraint("fk_disruptions_part_id_parts", "disruptions", type_="foreignkey")
    op.drop_column("disruptions", "part_id")
