"""Offline unit checks for student-login school_code helpers."""

from __future__ import annotations

from app.services.mobile_auth import is_valid_school_code, normalize_school_code


def test_normalize_school_code_strips_and_uppercases():
    assert normalize_school_code("  demo-a_1  ") == "DEMO-A_1"


def test_is_valid_school_code_allows_hyphen_underscore():
    assert is_valid_school_code("DEMO")
    assert is_valid_school_code("SCH-2024")
    assert is_valid_school_code("SCH_2024")
    assert is_valid_school_code("A-B_C1")


def test_is_valid_school_code_rejects_empty_and_symbols():
    assert not is_valid_school_code("")
    assert not is_valid_school_code("DEMO!")
    assert not is_valid_school_code("SCH 2024")
    assert not is_valid_school_code("SCH.2024")
