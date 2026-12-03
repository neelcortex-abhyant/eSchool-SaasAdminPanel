"""Flutter dashboard vs Select Subjects navigation depends on elective_subject key presence."""

from __future__ import annotations

from types import SimpleNamespace

from app.api import student_reads as reads
from app.api.student_reads import _elective_subject_item, _subject_payload, _subjects_bundle
from app.models.tables import ClassSection, ClassSubject, StudentElective, Subject


class _ScalarList:
    def __init__(self, rows):
        self._rows = rows

    def __iter__(self):
        return iter(self._rows)


class _FakeDB:
    def __init__(self, *, link, maps, subjects_by_id, selected=None):
        self.link = link
        self.maps = maps
        self.subjects_by_id = subjects_by_id
        self.selected = selected or []
        self._scalar_calls = 0

    def get(self, model, pk):
        if model is ClassSection:
            return self.link
        if model is Subject:
            return self.subjects_by_id.get(pk)
        return None

    def scalars(self, _stmt):
        self._scalar_calls += 1
        # First query: ClassSubject maps; second (if any): StudentElective
        if self._scalar_calls == 1:
            return _ScalarList(self.maps)
        return _ScalarList(self.selected)


def _student(**kwargs):
    base = dict(id=12, class_section_id=2, session_year_id=2, school_id=1)
    base.update(kwargs)
    return SimpleNamespace(**base)


def test_omit_elective_subject_key_when_class_has_no_electives():
    """Vishal / Class 5-A case: empty or theory-only class_subjects must not force Select Subjects."""
    link = SimpleNamespace(id=2, class_id=2, deleted_at=None)
    maps = [
        SimpleNamespace(id=10, subject_id=1, school_id=1, deleted_at=None),
        SimpleNamespace(id=11, subject_id=2, school_id=1, deleted_at=None),
    ]
    subjects = {
        1: SimpleNamespace(
            id=1,
            name="English",
            code="ENG",
            bg_color="#fff",
            image="",
            medium_id=1,
            type="Theory",
            school_id=1,
            deleted_at=None,
        ),
        2: SimpleNamespace(
            id=2,
            name="Mathematics",
            code="MATH",
            bg_color="#fff",
            image="",
            medium_id=1,
            type="Theory",
            school_id=1,
            deleted_at=None,
        ),
    }
    db = _FakeDB(link=link, maps=maps, subjects_by_id=subjects)
    bundle = _subjects_bundle(db, 1, _student())
    assert "core_subject" in bundle
    assert len(bundle["core_subject"]) == 2
    assert "elective_subject" not in bundle
    assert bundle["core_subject"][0]["pivot"]["class_id"] == 2


def test_omit_elective_subject_when_no_class_subject_mappings():
    link = SimpleNamespace(id=2, class_id=2, deleted_at=None)
    db = _FakeDB(link=link, maps=[], subjects_by_id={})
    bundle = _subjects_bundle(db, 1, _student())
    assert bundle == {"core_subject": []}
    assert "elective_subject" not in bundle


def test_empty_elective_subject_list_when_electives_exist_but_unselected():
    link = SimpleNamespace(id=2, class_id=2, deleted_at=None)
    maps = [
        SimpleNamespace(id=20, subject_id=9, school_id=1, deleted_at=None),
    ]
    subjects = {
        9: SimpleNamespace(
            id=9,
            name="Music",
            code="MUS",
            bg_color="#fff",
            image="",
            medium_id=1,
            type="Elective",
            school_id=1,
            deleted_at=None,
        ),
    }
    db = _FakeDB(link=link, maps=maps, subjects_by_id=subjects, selected=[])
    bundle = _subjects_bundle(db, 1, _student())
    assert bundle["core_subject"] == []
    assert "elective_subject" in bundle
    assert bundle["elective_subject"] == []


def test_selected_electives_use_class_subject_shape():
    link = SimpleNamespace(id=2, class_id=2, deleted_at=None)
    maps = [
        SimpleNamespace(id=20, subject_id=9, school_id=1, deleted_at=None),
        SimpleNamespace(id=21, subject_id=1, school_id=1, deleted_at=None),
    ]
    subjects = {
        9: SimpleNamespace(
            id=9,
            name="Music",
            code="MUS",
            bg_color="#fff",
            image="",
            medium_id=1,
            type="Elective",
            school_id=1,
            deleted_at=None,
        ),
        1: SimpleNamespace(
            id=1,
            name="English",
            code="ENG",
            bg_color="#fff",
            image="",
            medium_id=1,
            type="Theory",
            school_id=1,
            deleted_at=None,
        ),
    }
    selected = [SimpleNamespace(subject_id=9, deleted_at=None)]
    db = _FakeDB(link=link, maps=maps, subjects_by_id=subjects, selected=selected)
    bundle = _subjects_bundle(db, 1, _student())
    assert len(bundle["core_subject"]) == 1
    assert bundle["core_subject"][0]["name"] == "English"
    assert len(bundle["elective_subject"]) == 1
    item = bundle["elective_subject"][0]
    assert item["class_subject_id"] == 20
    assert item["class_subject"]["subject"]["pivot"]["class_id"] == 2
    assert item["class_subject"]["subject"]["name"] == "Music"


def test_elective_item_helper_shape():
    subject = SimpleNamespace(
        id=9,
        name="Music",
        code="MUS",
        bg_color="#fff",
        image="",
        medium_id=1,
        type="Elective",
        school_id=1,
    )
    item = _elective_subject_item(subject, class_id=2, class_subject_id=20)
    assert item["class_subject_id"] == 20
    assert item["class_subject"]["subject"]["pivot"]["subject_id"] == 9


def test_null_student_omits_elective_key():
    bundle = _subjects_bundle(SimpleNamespace(), 1, None)
    assert bundle == {"core_subject": []}
    assert "elective_subject" not in bundle


def test_flutter_does_class_have_electives_contract():
    """Mirror Dart: doesClassHaveElectiveSubjects = data['elective_subject'] != null."""

    def flag(data: dict) -> bool:
        return data.get("elective_subject", None) is not None  # key presence

    no_electives = {"core_subject": []}
    assert flag(no_electives) is False

    unselected = {"core_subject": [], "elective_subject": []}
    assert flag(unselected) is True

    # Accidental always-empty list (previous bug) would force Select Subjects:
    buggy = {"core_subject": [{"id": 1}], "elective_subject": []}
    assert flag(buggy) is True
