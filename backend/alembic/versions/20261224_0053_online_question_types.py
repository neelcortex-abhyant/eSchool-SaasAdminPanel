"""Allow extra online-assessment question types.

Revision ID: 20261224_0053
Revises: 20261224_0052
Create Date: 2026-12-24
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "20261224_0053"
down_revision: Union[str, None] = "20261224_0052"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD = "question_type IN ('mcq')"
_NEW = "question_type IN ('mcq', 'true_false', 'assertion_reason', 'fill_blank', 'short_answer')"


def upgrade() -> None:
    op.drop_constraint("ck_online_assessment_questions_type", "online_assessment_questions", type_="check")
    op.create_check_constraint("ck_online_assessment_questions_type", "online_assessment_questions", _NEW)


def downgrade() -> None:
    op.drop_constraint("ck_online_assessment_questions_type", "online_assessment_questions", type_="check")
    op.create_check_constraint("ck_online_assessment_questions_type", "online_assessment_questions", _OLD)
