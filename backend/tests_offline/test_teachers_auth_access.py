"""Student tokens must be able to call GET /api/teachers (Flutter student menu)."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.api import deps, mobile_portal as portal_api
from app.core.responses import ok
from app.main import app


def test_student_can_call_teachers_with_student_id_query(monkeypatch):
    student = SimpleNamespace(id=12, user_id=54, class_section_id=2, session_year_id=2)
    school = SimpleNamespace(id=1, code="123")
    user = SimpleNamespace(id=54, school_id=1)

    def _tenant():
        return (SimpleNamespace(), user, school)

    monkeypatch.setattr(portal_api, "user_roles", lambda _db, _uid: {"Student"})
    monkeypatch.setattr(portal_api, "tenant_student", lambda _db, _user, _school: student)
    monkeypatch.setattr(
        portal_api.portal,
        "list_teachers_for_child",
        lambda *_a, **_k: ok("Data Fetched Successfully", []),
    )

    app.dependency_overrides[deps.require_tenant_user] = _tenant
    try:
        client = TestClient(app)
        resp = client.get(
            "/api/teachers",
            params={"student_id": 54},
            headers={"school-code": "123"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["error"] is False
        assert body["data"] == []
    finally:
        app.dependency_overrides.clear()


def test_student_cannot_request_another_students_teachers(monkeypatch):
    student = SimpleNamespace(id=12, user_id=54, class_section_id=2, session_year_id=2)
    school = SimpleNamespace(id=1, code="123")
    user = SimpleNamespace(id=54, school_id=1)

    def _tenant():
        return (SimpleNamespace(), user, school)

    monkeypatch.setattr(portal_api, "user_roles", lambda _db, _uid: {"Student"})
    monkeypatch.setattr(portal_api, "tenant_student", lambda _db, _user, _school: student)

    app.dependency_overrides[deps.require_tenant_user] = _tenant
    try:
        client = TestClient(app)
        resp = client.get(
            "/api/teachers",
            params={"student_id": 999},
            headers={"school-code": "123"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["error"] is True
        assert "Unauthorized" in str(body.get("message"))
    finally:
        app.dependency_overrides.clear()
