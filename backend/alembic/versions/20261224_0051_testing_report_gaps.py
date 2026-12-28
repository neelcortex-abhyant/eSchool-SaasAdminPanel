"""Leave remarks, custom field values, and school email send history.

Revision ID: 20261224_0051
Revises: 20261217_0050
Create Date: 2026-12-24
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261224_0051"
down_revision: Union[str, None] = "20261217_0050"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("leaves", sa.Column("remarks", sa.String(length=255), nullable=True))
    op.create_table(
        "school_form_field_values",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id"), nullable=False),
        sa.Column("field_id", sa.Integer(), sa.ForeignKey("school_form_fields.id"), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_school_form_field_values_school_id", "school_form_field_values", ["school_id"])
    op.create_index("ix_school_form_field_values_field_id", "school_form_field_values", ["field_id"])
    op.create_index(
        "uq_school_form_field_values_entity_field",
        "school_form_field_values",
        ["school_id", "field_id", "entity_type", "entity_id"],
        unique=True,
    )
    op.create_table(
        "school_email_sends",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id"), nullable=False),
        sa.Column("template_id", sa.Integer(), sa.ForeignKey("school_email_templates.id"), nullable=True),
        sa.Column("audience", sa.String(length=32), nullable=False),
        sa.Column("recipient_email", sa.String(length=255), nullable=False),
        sa.Column("recipient_name", sa.String(length=255), nullable=True),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("error", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_school_email_sends_school_id", "school_email_sends", ["school_id"])
    op.create_index("ix_school_email_sends_status", "school_email_sends", ["school_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_school_email_sends_status", table_name="school_email_sends")
    op.drop_index("ix_school_email_sends_school_id", table_name="school_email_sends")
    op.drop_table("school_email_sends")
    op.drop_index("uq_school_form_field_values_entity_field", table_name="school_form_field_values")
    op.drop_index("ix_school_form_field_values_field_id", table_name="school_form_field_values")
    op.drop_index("ix_school_form_field_values_school_id", table_name="school_form_field_values")
    op.drop_table("school_form_field_values")
    op.drop_column("leaves", "remarks")
