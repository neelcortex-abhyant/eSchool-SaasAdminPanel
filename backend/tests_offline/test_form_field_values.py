"""Extra (custom) field values: validation of what people enter, and of field definitions."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.services.v1 import school_settings_cms as cms
from app.services.v1.school_academics import AcademicError


def _field(field_type, required=0, options=None, label="Blood group"):
    return SimpleNamespace(id=1, field_type=field_type, required=required, label=label, options_json=json.dumps(options) if options is not None else None)


@pytest.mark.parametrize(
    ("field", "raw", "stored"),
    [
        (_field("text"), "  O+  ", "O+"),
        (_field("number"), "42", "42"),
        (_field("number"), "4.5", "4.5"),
        (_field("date"), "2026-12-20", "2026-12-20"),
        (_field("boolean"), True, "1"),
        (_field("boolean"), "no", "0"),
        (_field("select", options=["A+", "O+"]), "o+", "O+"),
        (_field("text"), "", None),
    ],
)
def test_values_are_normalised(field, raw, stored):
    assert cms._coerce_field_value(field, raw) == stored


@pytest.mark.parametrize(
    ("field", "raw", "message"),
    [
        (_field("number"), "abc", "must be a number"),
        (_field("date"), "20/12/2026", "must be a date"),
        (_field("boolean"), "maybe", "yes or no"),
        (_field("select", options=["A+", "O+"]), "B+", "choose one of A+, O+"),
        (_field("text", required=1), "  ", "is required"),
    ],
)
def test_bad_values_are_refused(field, raw, message):
    with pytest.raises(AcademicError) as caught:
        cms._coerce_field_value(field, raw)
    assert caught.value.status_code == 422
    assert message in caught.value.detail


@pytest.mark.parametrize("key", ["blood group", "1st", "Blood-Group", "x" * 65, ""])
def test_field_key_rules(key):
    with pytest.raises(AcademicError):
        cms._clean_field_key(key)


def test_field_key_is_lowercased():
    assert cms._clean_field_key(" Bus_Pass ") == "bus_pass"


def test_choices_are_trimmed_and_required():
    assert cms._clean_options("select", [" A+ ", "", "a+", "O+"]) == ["A+", "O+"]
    with pytest.raises(AcademicError):
        cms._clean_options("select", ["", "  "])
    assert cms._clean_options("text", None) is None


@pytest.mark.parametrize("key", ["fee reminder", "Fee!", "1abc", ""])
def test_template_key_rules(key):
    with pytest.raises(AcademicError):
        cms._clean_template_key(key)


def test_template_key_and_locale_normalised():
    assert cms._clean_template_key(" Fee_Reminder ") == "fee_reminder"
    assert cms._clean_locale(None) == "en"
    assert cms._clean_locale("HI") == "hi"
    with pytest.raises(AcademicError):
        cms._clean_locale("fr")
