"""Unit tests for teacher/staff Flutter compat helpers (no DB)."""

from __future__ import annotations

from types import SimpleNamespace

from app.services.mobile_teacher_staff_compat import _first_int, create_lesson, update_profile


class _DB:
    def __init__(self):
        self.committed = False

    def commit(self):
        self.committed = True

    def refresh(self, obj):
        return obj

    def scalar(self, _stmt):
        return None

    def get(self, *_a, **_k):
        return None


def test_first_int_from_list():
    assert _first_int(["12", "13"]) == 12
    assert _first_int("7") == 7
    assert _first_int(None) == 0


def test_create_lesson_validates_required(monkeypatch):
    from app.services import mobile_teacher_staff_compat as mod

    monkeypatch.setattr(mod, "_resolve_subject_id", lambda *a, **k: None)
    out = create_lesson(_DB(), SimpleNamespace(id=1), SimpleNamespace(id=2), {"name": "X"})
    assert out["error"] is True


def test_update_profile_allowlist_blocks_role_school():
    user = SimpleNamespace(
        id=1,
        school_id=9,
        first_name="A",
        last_name="B",
        email="a@b.c",
        mobile="1",
        image="",
        gender="male",
        dob=None,
        current_address=None,
        permanent_address=None,
        updated_at=None,
    )
    db = _DB()
    school = SimpleNamespace(id=9, name="Demo", domain=None)
    out = update_profile(
        db,
        school,
        user,
        {
            "first_name": "Ann",
            "school_id": 999,
            "role": "Super Admin",
            "email": "ann@b.c",
        },
    )
    assert out["error"] is False
    assert user.first_name == "Ann"
    assert user.school_id == 9
    assert user.email == "ann@b.c"
    assert db.committed is True
