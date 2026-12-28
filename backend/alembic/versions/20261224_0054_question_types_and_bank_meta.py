"""Widen question types and store richer student answers plus bank metadata.

Revision ID: 20261224_0054
Revises: 20261224_0053
Create Date: 2026-12-24
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261224_0054"
down_revision: Union[str, None] = "20261224_0053"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD = "question_type IN ('mcq', 'true_false', 'assertion_reason', 'fill_blank', 'short_answer')"
_NEW = (
    "question_type IN ('mcq', 'true_false', 'assertion_reason', 'fill_blank', 'short_answer', "
    "'long_answer', 'multiple_correct', 'matching', 'ordering', 'case')"
)


def upgrade() -> None:
    op.drop_constraint("ck_online_assessment_questions_type", "online_assessment_questions", type_="check")
    op.create_check_constraint("ck_online_assessment_questions_type", "online_assessment_questions", _NEW)
    op.add_column("online_assessment_answers", sa.Column("answer_text", sa.Text(), nullable=True))
    op.add_column("question_bank_questions", sa.Column("difficulty", sa.String(length=32), nullable=True))
    op.add_column("question_bank_questions", sa.Column("class_section_id", sa.Integer(), nullable=True))
    op.create_index("ix_question_bank_questions_class_section", "question_bank_questions", ["class_section_id"])


def downgrade() -> None:
    op.drop_index("ix_question_bank_questions_class_section", table_name="question_bank_questions")
    op.drop_column("question_bank_questions", "class_section_id")
    op.drop_column("question_bank_questions", "difficulty")
    op.drop_column("online_assessment_answers", "answer_text")
    op.drop_constraint("ck_online_assessment_questions_type", "online_assessment_questions", type_="check")
    op.create_check_constraint("ck_online_assessment_questions_type", "online_assessment_questions", _OLD)
