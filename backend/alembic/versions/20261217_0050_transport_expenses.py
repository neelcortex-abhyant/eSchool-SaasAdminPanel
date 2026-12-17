"""Staff-app transport expenses.

Revision ID: 20261217_0050
Revises: 20261126_0049
Create Date: 2026-12-17

Adds transport_expenses for the staff app expense form.
Indexes match the model, including branch_id and created_by_user_id.
Does not change existing expense rows or attendance history.
Do not apply to production without explicit approval.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261217_0050"
down_revision: Union[str, None] = "20261126_0049"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "transport_expenses",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id"), nullable=False),
        sa.Column("branch_id", sa.Integer(), nullable=False),
        sa.Column("vehicle_id", sa.Integer(), sa.ForeignKey("transport_vehicles.id"), nullable=False),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("expense_categories.id"), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("ref_no", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("amount", sa.Float(), nullable=False, server_default="0"),
        sa.Column("expense_date", sa.Date(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_transport_expenses_school_id", "transport_expenses", ["school_id"])
    op.create_index("ix_transport_expenses_school_date", "transport_expenses", ["school_id", "expense_date"])
    op.create_index("ix_transport_expenses_vehicle_id", "transport_expenses", ["vehicle_id"])
    op.create_index("ix_transport_expenses_category_id", "transport_expenses", ["category_id"])
    op.create_index("ix_transport_expenses_branch_id", "transport_expenses", ["branch_id"])
    op.create_index("ix_transport_expenses_created_by_user_id", "transport_expenses", ["created_by_user_id"])


def downgrade() -> None:
    op.drop_index("ix_transport_expenses_created_by_user_id", table_name="transport_expenses")
    op.drop_index("ix_transport_expenses_branch_id", table_name="transport_expenses")
    op.drop_index("ix_transport_expenses_category_id", table_name="transport_expenses")
    op.drop_index("ix_transport_expenses_vehicle_id", table_name="transport_expenses")
    op.drop_index("ix_transport_expenses_school_date", table_name="transport_expenses")
    op.drop_index("ix_transport_expenses_school_id", table_name="transport_expenses")
    op.drop_table("transport_expenses")
