"""Store private supporting documents for individual leave applications.

Revision ID: 20261228_0055
Revises: 20261224_0054
Create Date: 2026-12-28
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261228_0055"
down_revision: Union[str, None] = "20261224_0054"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "leave_attachments",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id"), nullable=False),
        sa.Column("leave_id", sa.Integer(), sa.ForeignKey("leaves.id", ondelete="CASCADE"), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(128), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_leave_attachments_school_id", "leave_attachments", ["school_id"])
    op.create_index("ix_leave_attachments_leave_id", "leave_attachments", ["leave_id"])


def downgrade() -> None:
    op.drop_index("ix_leave_attachments_leave_id", table_name="leave_attachments")
    op.drop_index("ix_leave_attachments_school_id", table_name="leave_attachments")
    op.drop_table("leave_attachments")
