"""Values people enter for a school's extra (custom) fields.

Revision ID: 20261220_0051
Revises: 20261217_0050
Create Date: 2026-12-20

Adds school_form_field_values: one row per (field, person record). Field definitions in
school_form_fields are unchanged. Additive only; no existing rows are touched.
Do not apply to production without explicit approval.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261220_0051"
down_revision: Union[str, None] = "20261217_0050"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "school_form_field_values",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id"), nullable=False),
        sa.Column("field_id", sa.Integer(), sa.ForeignKey("school_form_fields.id"), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("value_text", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("field_id", "entity_type", "entity_id", name="uq_school_form_field_values_field_entity"),
    )
    op.create_index("ix_school_form_field_values_school_id", "school_form_field_values", ["school_id"])
    op.create_index("ix_school_form_field_values_field_id", "school_form_field_values", ["field_id"])
    op.create_index(
        "ix_school_form_field_values_school_entity",
        "school_form_field_values",
        ["school_id", "entity_type", "entity_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_school_form_field_values_school_entity", table_name="school_form_field_values")
    op.drop_index("ix_school_form_field_values_field_id", table_name="school_form_field_values")
    op.drop_index("ix_school_form_field_values_school_id", table_name="school_form_field_values")
    op.drop_table("school_form_field_values")
