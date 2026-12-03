"""Security regression: diary ownership IDOR + payroll-create RBAC (no Neon)."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.api import deps, teacher_staff_flutter as flutter_api
from app.core.responses import ok
from app.main import app
from app.services import mobile_auth
from app.services import mobile_portal as portal
from app.services import mobile_teacher_staff_compat as compat


def _school(sid=1):
    return SimpleNamespace(id=sid, code="DEMO")


def _user(uid=10, school_id=1):
    return SimpleNamespace(id=uid, school_id=school_id)


def _student(*, sid, user_id, school_id=1, class_section_id=2):
    return SimpleNamespace(
        id=sid,
        user_id=user_id,
        school_id=school_id,
        class_section_id=class_section_id,
        deleted_at=None,
    )


def _patch_diary_rows(monkeypatch, diaries):
    def diary_rows(db, school, *, student_id, page=1, class_section_id=None):
        rows = [d for d in diaries if d["school_id"] == school.id]
        if student_id is not None:
            rows = [d for d in rows if d["student_id"] == int(student_id)]
        return ok(
            "Data Fetched Successfully",
            {
                "current_page": 1,
                "data": rows,
                "total": len(rows),
            },
        )

    monkeypatch.setattr(compat, "_diary_rows", diary_rows)


def _standard_diaries():
    return [
        {"id": 1, "student_id": 101, "school_id": 1},
        {"id": 2, "student_id": 202, "school_id": 1},
        {"id": 3, "student_id": 303, "school_id": 1},
    ]


def test_student_self_access_without_id(monkeypatch):
    own = _student(sid=101, user_id=10)
    _patch_diary_rows(monkeypatch, _standard_diaries())
    monkeypatch.setattr(mobile_auth, "user_roles", lambda db, uid: {"Student"})
    monkeypatch.setattr(portal, "student_for_user", lambda db, user, school_id: own)

    out = compat.list_diaries(SimpleNamespace(), _school(), _user(10), student_id=None)
    assert out["error"] is False
    assert {row["student_id"] for row in out["data"]["data"]} == {101}


def test_student_denied_other_student_id(monkeypatch):
    own = _student(sid=101, user_id=10)
    _patch_diary_rows(monkeypatch, _standard_diaries())
    monkeypatch.setattr(mobile_auth, "user_roles", lambda db, uid: {"Student"})
    monkeypatch.setattr(portal, "student_for_user", lambda db, user, school_id: own)

    out = compat.list_diaries(SimpleNamespace(), _school(), _user(10), student_id=202)
    assert out["error"] is True
    assert "Unauthorized" in str(out.get("message", ""))


def test_parent_linked_child_access(monkeypatch):
    linked = _student(sid=303, user_id=30)
    _patch_diary_rows(monkeypatch, _standard_diaries())
    monkeypatch.setattr(mobile_auth, "user_roles", lambda db, uid: {"Guardian"})
    monkeypatch.setattr(
        portal,
        "resolve_child_for_guardian",
        lambda db, user, school, child_id: linked if int(child_id) == 303 else None,
    )

    out = compat.list_diaries(SimpleNamespace(), _school(), _user(50), student_id=303)
    assert out["error"] is False
    assert {row["student_id"] for row in out["data"]["data"]} == {303}


def test_parent_unrelated_child_denied(monkeypatch):
    _patch_diary_rows(monkeypatch, _standard_diaries())
    monkeypatch.setattr(mobile_auth, "user_roles", lambda db, uid: {"Parent"})
    monkeypatch.setattr(portal, "resolve_child_for_guardian", lambda *a, **k: None)

    out = compat.list_diaries(SimpleNamespace(), _school(), _user(50), child_id=202)
    assert out["error"] is True


def test_parent_missing_id_never_school_wide(monkeypatch):
    _patch_diary_rows(monkeypatch, _standard_diaries())
    monkeypatch.setattr(mobile_auth, "user_roles", lambda db, uid: {"Guardian"})

    out = compat.list_diaries(SimpleNamespace(), _school(), _user(50))
    assert out["error"] is True
    assert "required" in str(out.get("message", "")).lower() or out["error"] is True


def test_invalid_student_id_rejected(monkeypatch):
    monkeypatch.setattr(mobile_auth, "user_roles", lambda db, uid: {"Guardian"})
    out = compat.list_diaries(SimpleNamespace(), _school(), _user(50), student_id="abc")
    assert out["error"] is True


def test_teacher_school_wide_allowed(monkeypatch):
    _patch_diary_rows(monkeypatch, _standard_diaries())
    monkeypatch.setattr(mobile_auth, "user_roles", lambda db, uid: {"Teacher"})

    out = compat.list_diaries(SimpleNamespace(), _school(), _user(10))
    assert out["error"] is False
    assert len(out["data"]["data"]) == 3


def test_school_admin_school_wide_allowed(monkeypatch):
    _patch_diary_rows(monkeypatch, _standard_diaries())
    monkeypatch.setattr(mobile_auth, "user_roles", lambda db, uid: {"School Admin"})

    out = compat.list_diaries(SimpleNamespace(), _school(), _user(10))
    assert out["error"] is False
    assert len(out["data"]["data"]) == 3


def test_driver_denied_school_wide_diaries(monkeypatch):
    _patch_diary_rows(monkeypatch, _standard_diaries())
    monkeypatch.setattr(mobile_auth, "user_roles", lambda db, uid: {"Driver"})
    monkeypatch.setattr(portal, "student_for_user", lambda *a, **k: None)

    out = compat.list_diaries(SimpleNamespace(), _school(), _user(10))
    assert out["error"] is True


def test_cross_school_user_denied(monkeypatch):
    monkeypatch.setattr(mobile_auth, "user_roles", lambda db, uid: {"Teacher"})
    out = compat.list_diaries(SimpleNamespace(), _school(1), _user(10, school_id=99))
    assert out["error"] is True


def test_teacher_rejects_cross_school_student_filter(monkeypatch):
    monkeypatch.setattr(mobile_auth, "user_roles", lambda db, uid: {"Teacher"})
    monkeypatch.setattr(compat, "_resolve_school_student", lambda *a, **k: None)
    out = compat.list_diaries(SimpleNamespace(), _school(), _user(10), student_id=999)
    assert out["error"] is True


def test_can_create_payroll_helpers():
    assert compat.can_create_payroll_run({"School Admin"}) is True
    assert compat.can_create_payroll_run({"Teacher"}) is False
    assert compat.can_create_payroll_run({"Driver"}) is False
    assert compat.can_create_payroll_run({"Staff"}) is False
    assert compat.can_list_school_diaries({"Teacher"}) is True
    assert compat.can_list_school_diaries({"School Admin"}) is True
    assert compat.can_list_school_diaries({"Driver"}) is False


def test_payroll_create_denies_teacher(monkeypatch):
    monkeypatch.setattr(mobile_auth, "user_roles", lambda db, uid: {"Teacher"})
    called = {"n": 0}

    def _boom(*a, **k):
        called["n"] += 1
        raise AssertionError("create_payroll_run must not be called")

    monkeypatch.setattr(compat.mgmt, "create_payroll_run", _boom)
    out = compat.payroll_create(SimpleNamespace(), _school(), _user(10), {"period_label": "2026-12"})
    assert out["error"] is True
    assert called["n"] == 0


def test_payroll_create_denies_driver(monkeypatch):
    monkeypatch.setattr(mobile_auth, "user_roles", lambda db, uid: {"Driver"})
    monkeypatch.setattr(
        compat.mgmt,
        "create_payroll_run",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("no")),
    )
    out = compat.payroll_create(SimpleNamespace(), _school(), _user(10), {"period_label": "2026-12"})
    assert out["error"] is True


def test_payroll_create_allows_school_admin(monkeypatch):
    monkeypatch.setattr(mobile_auth, "user_roles", lambda db, uid: {"School Admin"})
    monkeypatch.setattr(
        compat.mgmt,
        "create_payroll_run",
        lambda db, school_id, body: {
            "id": 9,
            "period_label": body["period_label"],
            "status": "draft",
        },
    )
    out = compat.payroll_create(
        SimpleNamespace(),
        _school(),
        _user(10),
        {"period_label": "2026-12"},
    )
    assert out["error"] is False
    assert out["data"]["period_label"] == "2026-12"


def test_payroll_create_requires_period(monkeypatch):
    monkeypatch.setattr(mobile_auth, "user_roles", lambda db, uid: {"School Admin"})
    out = compat.payroll_create(SimpleNamespace(), _school(), _user(10), {})
    assert out["error"] is True


def test_payroll_create_cross_school_denied(monkeypatch):
    monkeypatch.setattr(mobile_auth, "user_roles", lambda db, uid: {"School Admin"})
    out = compat.payroll_create(
        SimpleNamespace(),
        _school(1),
        _user(10, school_id=2),
        {"period_label": "2026-12"},
    )
    assert out["error"] is True


def test_payroll_create_route_denies_non_admin(monkeypatch):
    app.dependency_overrides[deps.require_staff_user] = lambda: (
        SimpleNamespace(),
        _user(10),
        _school(),
    )
    monkeypatch.setattr(mobile_auth, "user_roles", lambda db, uid: {"Teacher"})
    monkeypatch.setattr(flutter_api, "compat", compat)
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/staff/payroll-create",
            data={"period_label": "2026-12"},
            headers={"Authorization": "Bearer x", "school-code": "DEMO"},
        )
        assert resp.status_code == 200
        assert resp.json()["error"] is True
    finally:
        app.dependency_overrides.clear()


def test_diaries_route_passes_user_to_compat(monkeypatch):
    captured = {}

    def _list(db, school, user, **kwargs):
        captured["user"] = user
        captured["kwargs"] = kwargs
        return ok("Data Fetched Successfully", {"data": []})

    monkeypatch.setattr(
        "app.services.mobile_teacher_staff_compat.list_diaries",
        _list,
    )
    # Route imports tcompat inside handler — patch module used by mobile_portal
    import app.api.mobile_portal as mp

    monkeypatch.setattr(mp, "require_tenant_user", deps.require_tenant_user)
    app.dependency_overrides[deps.require_tenant_user] = lambda: (
        SimpleNamespace(),
        _user(10),
        _school(),
    )
    try:
        # Patch the import target used inside the handler
        import app.services.mobile_teacher_staff_compat as tcompat_mod

        monkeypatch.setattr(tcompat_mod, "list_diaries", _list)
        client = TestClient(app)
        resp = client.get(
            "/api/diaries",
            params={"student_id": 101},
            headers={"Authorization": "Bearer x", "school-code": "DEMO"},
        )
        assert resp.status_code == 200
        assert captured["user"].id == 10
        assert captured["kwargs"].get("student_id") == 101
    finally:
        app.dependency_overrides.clear()
