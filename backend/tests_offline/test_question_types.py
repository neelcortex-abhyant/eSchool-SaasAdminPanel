"""Question type validation and scoring used by bank and online exams."""

from types import SimpleNamespace

from app.services.v1.question_types import score_answer, validate_choices


def test_fill_blank_accepts_one_model_answer():
    rows = validate_choices([{"choice_text": "15", "is_correct": True}], "fill_blank")
    assert rows[0]["choice_text"] == "15"


def test_multiple_correct_requires_a_correct_choice():
    rows = validate_choices(
        [
            {"choice_text": "2", "is_correct": True},
            {"choice_text": "3", "is_correct": False},
            {"choice_text": "4", "is_correct": True},
        ],
        "multiple_correct",
    )
    assert sum(row["is_correct"] for row in rows) == 2


def test_matching_and_case_scoring():
    matching = {
        "marks": 2,
        "question_type": "matching",
        "choices": [
            {"id": 1, "choice_text": "Lens => Refracts", "is_correct": 1, "sort_order": 0},
            {"id": 2, "choice_text": "Mirror => Reflects", "is_correct": 1, "sort_order": 1},
        ],
    }
    answer = SimpleNamespace(choice_id=None, answer_text='{"1":"Refracts","2":"Reflects"}')
    assert score_answer(matching, answer) == 2

    case = {
        "marks": 2,
        "question_type": "case",
        "choices": [
            {"id": 8, "choice_text": "Why bent? ||| Refraction", "is_correct": 1, "sort_order": 0},
            {"id": 9, "choice_text": "Speed? ||| Changes", "is_correct": 1, "sort_order": 1},
        ],
    }
    partial = SimpleNamespace(choice_id=None, answer_text='{"8":"Refraction","9":"same"}')
    assert score_answer(case, partial) == 1
