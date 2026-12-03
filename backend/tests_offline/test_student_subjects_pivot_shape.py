"""Subjects + class_section payloads must match Flutter Student app expectations."""

from __future__ import annotations

from types import SimpleNamespace

from app.api.student_reads import _subject_payload
from app.services.mobile_auth import _class_section_payload


def test_subject_payload_includes_pivot_class_id():
    row = SimpleNamespace(
        id=9,
        name="English",
        code="ENG",
        bg_color="#fff",
        image="",
        medium_id=1,
        type="Theory",
        school_id=1,
    )
    payload = _subject_payload(row, class_id=2, class_subject_id=15)
    assert payload["pivot"]["class_id"] == 2
    assert payload["pivot"]["subject_id"] == 9
    assert payload["class_subject_id"] == 15


def test_class_section_payload_sets_full_name(monkeypatch):
    class FakeDB:
        def get(self, model, pk):
            name = getattr(model, "__name__", str(model))
            if "ClassSection" in name or pk == 5:
                if model.__name__ == "ClassSection" or "ClassSection" in str(model):
                    return SimpleNamespace(
                        id=5, class_id=2, section_id=1, medium_id=2, school_id=1
                    )
            if model.__name__ == "SchoolClass" or "SchoolClass" in str(model):
                return SimpleNamespace(id=2, name="Class 5")
            if model.__name__ == "Section" or "Section" in str(model):
                return SimpleNamespace(id=1, name="A")
            return None

    # Bind real model classes from tables for isinstance-free get dispatch.
    from app.models.tables import ClassSection, SchoolClass, Section

    class DB:
        def get(self, model, pk):
            if model is ClassSection:
                return SimpleNamespace(
                    id=5, class_id=2, section_id=1, medium_id=2, school_id=1
                )
            if model is SchoolClass:
                return SimpleNamespace(id=2, name="Class 5")
            if model is Section:
                return SimpleNamespace(id=1, name="A")
            return None

    payload = _class_section_payload(DB(), 5)
    assert payload["full_name"] == "Class 5 - A"
    assert payload["name"] == "Class 5 - A"
    assert payload["class_id"] == 2
    assert payload["class"]["name"] == "Class 5"
    assert payload["section"]["name"] == "A"
