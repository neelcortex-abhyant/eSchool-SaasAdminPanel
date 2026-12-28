"""Shared online/bank question types, validation, student view, and scoring.

Encoding stored on choices:
- matching: ``left => right``
- case: ``sub-question ||| model answer``
- ordering: choices in the correct order
"""

from __future__ import annotations

import json
import random
from typing import Any

from app.services.v1.school_academics import AcademicError

ALLOWED_QUESTION_TYPES = frozenset(
    {
        "mcq",
        "true_false",
        "assertion_reason",
        "fill_blank",
        "short_answer",
        "long_answer",
        "multiple_correct",
        "matching",
        "ordering",
        "case",
    }
)
TYPED_ANSWER_TYPES = frozenset({"fill_blank", "short_answer", "long_answer"})
PAIR_SEP = " => "
CASE_SEP = " ||| "
MAX_CHOICES = 8


def normalize_question_type(raw: Any) -> str:
    question_type = str(raw or "mcq").strip().lower() or "mcq"
    if question_type not in ALLOWED_QUESTION_TYPES:
        raise AcademicError(
            422,
            "question_type must be mcq, true_false, assertion_reason, fill_blank, "
            "short_answer, long_answer, multiple_correct, matching, ordering, or case",
        )
    return question_type


def min_choices_for(question_type: str) -> int:
    if question_type in TYPED_ANSWER_TYPES:
        return 1
    return 2


def validate_choices(choices: list, question_type: str = "mcq") -> list[dict]:
    question_type = normalize_question_type(question_type)
    minimum = min_choices_for(question_type)
    if not isinstance(choices, list) or not (minimum <= len(choices) <= MAX_CHOICES):
        raise AcademicError(422, f"choices must contain {minimum}–{MAX_CHOICES} items")
    out = []
    correct = 0
    for i, raw in enumerate(choices):
        if not isinstance(raw, dict):
            raise AcademicError(422, "each choice must be an object")
        text_v = str(raw.get("choice_text") or "").strip()
        if not text_v:
            raise AcademicError(422, "choice_text is required")
        is_correct = 1 if raw.get("is_correct") in (True, 1, "1", "true") else 0
        if question_type in {"matching", "ordering", "case"} | TYPED_ANSWER_TYPES:
            is_correct = 1
        if question_type == "matching" and PAIR_SEP not in text_v:
            raise AcademicError(422, "matching choices must look like left => right")
        if question_type == "case" and CASE_SEP not in text_v:
            raise AcademicError(422, "case sub-questions must look like question ||| answer")
        correct += is_correct
        out.append({"choice_text": text_v, "is_correct": is_correct, "sort_order": i})
    if question_type == "multiple_correct":
        if correct < 1:
            raise AcademicError(422, "mark at least one choice as correct")
    elif question_type in {"mcq", "true_false", "assertion_reason"}:
        if correct != 1:
            raise AcademicError(422, "exactly one choice must be marked is_correct")
    return out


def _norm_text(value: Any) -> str:
    return " ".join(str(value or "").strip().lower().split())


def parse_json(raw: Any) -> Any:
    if isinstance(raw, (dict, list)):
        return raw
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except (TypeError, ValueError, json.JSONDecodeError):
        return None


def split_pair(text: str) -> tuple[str, str]:
    left, _, right = str(text or "").partition(PAIR_SEP)
    return left.strip(), right.strip()


def split_case(text: str) -> tuple[str, str]:
    question, _, answer = str(text or "").partition(CASE_SEP)
    return question.strip(), answer.strip()


def student_choices(question_type: str, choices: list[dict], *, seed: int) -> list[dict]:
    """Choices a student may see. Correct flags are never included."""
    public = [{"id": c.get("id"), "choice_text": c.get("choice_text"), "sort_order": c.get("sort_order")} for c in choices]
    if question_type in TYPED_ANSWER_TYPES or question_type == "case":
        return []
    if question_type == "matching":
        lefts = [{"id": c.get("id"), "choice_text": split_pair(str(c.get("choice_text") or ""))[0], "sort_order": c.get("sort_order")} for c in choices]
        return lefts
    if question_type == "ordering":
        shuffled = list(public)
        random.Random(seed).shuffle(shuffled)
        return shuffled
    return public


def student_extras(question_type: str, choices: list[dict], *, seed: int) -> dict:
    if question_type == "matching":
        rights = [split_pair(str(c.get("choice_text") or ""))[1] for c in choices]
        random.Random(seed + 17).shuffle(rights)
        return {"match_options": rights}
    if question_type == "case":
        return {
            "case_parts": [
                {"id": c.get("id"), "question": split_case(str(c.get("choice_text") or ""))[0]}
                for c in choices
            ]
        }
    if question_type == "multiple_correct":
        return {"select_count": sum(1 for c in choices if int(c.get("is_correct") or 0) == 1)}
    return {}


def snapshot_question(question, choices: list) -> dict:
    return {
        "id": question.id,
        "version": question.version,
        "marks": float(question.marks),
        "question_type": question.question_type or "mcq",
        "correct_choice_ids": [c.id for c in choices if int(c.is_correct) == 1],
        "choices": [
            {
                "id": c.id,
                "choice_text": c.choice_text,
                "is_correct": int(c.is_correct),
                "sort_order": c.sort_order,
            }
            for c in choices
        ],
    }


def _selected_ids(answer) -> set[int]:
    ids: set[int] = set()
    if answer is None:
        return ids
    if getattr(answer, "choice_id", None) is not None:
        ids.add(int(answer.choice_id))
    parsed = parse_json(getattr(answer, "answer_text", None))
    if isinstance(parsed, list):
        for item in parsed:
            try:
                ids.add(int(item))
            except (TypeError, ValueError):
                continue
    return ids


def score_answer(qmeta: dict, answer) -> float:
    marks = float(qmeta.get("marks") or 0)
    qtype = str(qmeta.get("question_type") or "mcq")
    choices = list(qmeta.get("choices") or [])
    if not choices:
        correct_ids = {int(x) for x in (qmeta.get("correct_choice_ids") or [])}
        if answer is not None and getattr(answer, "choice_id", None) is not None and int(answer.choice_id) in correct_ids:
            return marks
        return 0.0
    text = str(getattr(answer, "answer_text", None) or "") if answer is not None else ""
    if qtype in TYPED_ANSWER_TYPES:
        models = [_norm_text(c.get("choice_text")) for c in choices if str(c.get("choice_text") or "").strip()]
        return marks if _norm_text(text) and _norm_text(text) in models else 0.0
    if qtype == "multiple_correct":
        expected = {int(c["id"]) for c in choices if int(c.get("is_correct") or 0) == 1}
        got = _selected_ids(answer)
        return marks if expected and got == expected else 0.0
    if qtype == "matching":
        mapping = parse_json(text) if text else {}
        if not isinstance(mapping, dict) or not choices:
            return 0.0
        hits = 0
        for choice in choices:
            left, right = split_pair(str(choice.get("choice_text") or ""))
            given = mapping.get(str(choice.get("id"))) or mapping.get(left)
            if _norm_text(given) == _norm_text(right):
                hits += 1
        return round(marks * hits / len(choices), 2)
    if qtype == "ordering":
        expected = [int(c["id"]) for c in sorted(choices, key=lambda c: (int(c.get("sort_order") or 0), int(c.get("id") or 0)))]
        parsed = parse_json(text)
        got = []
        if isinstance(parsed, list):
            for item in parsed:
                try:
                    got.append(int(item))
                except (TypeError, ValueError):
                    continue
        return marks if got == expected else 0.0
    if qtype == "case":
        mapping = parse_json(text) if text else {}
        if not isinstance(mapping, dict) or not choices:
            return 0.0
        hits = 0
        for choice in choices:
            _prompt, model = split_case(str(choice.get("choice_text") or ""))
            given = mapping.get(str(choice.get("id")))
            if _norm_text(given) == _norm_text(model):
                hits += 1
        return round(marks * hits / len(choices), 2)
    correct_ids = {int(x) for x in (qmeta.get("correct_choice_ids") or [])}
    if answer is not None and getattr(answer, "choice_id", None) is not None and int(answer.choice_id) in correct_ids:
        return marks
    return 0.0
