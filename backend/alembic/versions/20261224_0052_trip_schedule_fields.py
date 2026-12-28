"""Trip schedule date, departure time, and helper.

Revision ID: 20261224_0052
Revises: 20261224_0051
Create Date: 2026-12-24
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261224_0052"
down_revision: Union[str, None] = "20261224_0051"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("transport_trips", sa.Column("helper_staff_id", sa.Integer(), nullable=True))
    op.add_column("transport_trips", sa.Column("scheduled_date", sa.Date(), nullable=True))
    op.add_column("transport_trips", sa.Column("scheduled_start", sa.String(length=8), nullable=True))
    op.create_index("ix_transport_trips_helper_staff_id", "transport_trips", ["helper_staff_id"])
    op.create_foreign_key(
        "fk_transport_trips_helper_staff_id",
        "transport_trips",
        "staffs",
        ["helper_staff_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint("fk_transport_trips_helper_staff_id", "transport_trips", type_="foreignkey")
    op.drop_index("ix_transport_trips_helper_staff_id", table_name="transport_trips")
    op.drop_column("transport_trips", "scheduled_start")
    op.drop_column("transport_trips", "scheduled_date")
    op.drop_column("transport_trips", "helper_staff_id")
