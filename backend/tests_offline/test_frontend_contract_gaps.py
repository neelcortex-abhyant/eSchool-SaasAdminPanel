"""Regression tests for admin-web contract bugs confirmed in NOTE_FOR_NITISH."""

from __future__ import annotations

import pytest

from app.services.mobile_teacher_staff_compat import _attendance_rows_from_body, _lenient_iso_date
from app.services.v1.school_academics import AcademicError, parse_attendance_type
from app.services.v1.school_offline_exams import school_min_pass_percent


def test_absent_zero_is_not_stored_as_present():
    assert parse_attendance_type(0) == 0
    assert parse_attendance_type("0") == 0
    assert parse_attendance_type(1) == 1
    assert parse_attendance_type(2) == 2
    assert parse_attendance_type(3) == 3
    assert parse_attendance_type(None) == 1
    assert parse_attendance_type("") == 1
    with pytest.raises(AcademicError) as exc:
        parse_attendance_type(9)
    assert exc.value.status_code == 422


def test_teacher_attendance_accepts_bracket_keys_and_unpadded_dates():
    rows = _attendance_rows_from_body(
        {
            "attendance[0][student_id]": "101",
            "attendance[0][type]": "0",
            "attendance[1][student_id]": "102",
            "attendance[1][type]": "2",
        }
    )
    assert rows == [
        {"student_id": "101", "type": "0"},
        {"student_id": "102", "type": "2"},
    ]
    assert _lenient_iso_date("2026-1-5") == __import__("datetime").date(2026, 1, 5)
    assert _attendance_rows_from_body({"attendance": '[{"student_id": 1, "type": "0"}]'}) == [
        {"student_id": 1, "type": "0"}
    ]


def test_default_pass_floor_without_scale():
    class _Query:
        def filter(self, *args, **kwargs):
            return self

        def first(self):
            return None

    class _Db:
        def query(self, *args, **kwargs):
            return _Query()

    assert school_min_pass_percent(_Db(), 1) == 33.0


def test_student_attendance_reads_student_row_id():
    import inspect

    from app.api import student_reads

    source = inspect.getsource(student_reads.student_attendance)
    parent = inspect.getsource(student_reads.parent_attendance)
    assert "student.id" in source
    assert "student.user_id" not in source
    assert "child.id" in parent
    assert "child.user_id" not in parent
