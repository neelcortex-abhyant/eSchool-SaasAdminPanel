"""Offline regression: Flutter teacher/staff/driver paths are not 501 stubs."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.api import deps, teacher_staff_flutter as flutter_api
from app.core.responses import ok
from app.main import app


def _tenant():
    db = SimpleNamespace()
    user = SimpleNamespace(id=10, school_id=1, first_name="T", last_name="Eacher", email="t@s.test")
    school = SimpleNamespace(id=1, code="DEMO")
    return db, user, school


def _patch_compat(monkeypatch, **fns):
    for name, fn in fns.items():
        monkeypatch.setattr(flutter_api.compat, name, fn)


def test_teacher_get_lesson_not_stub(monkeypatch):
    app.dependency_overrides[deps.require_teacher_user] = _tenant
    _patch_compat(
        monkeypatch,
        get_lessons=lambda *a, **k: ok("Data Fetched Successfully", []),
    )
    try:
        client = TestClient(app)
        resp = client.get(
            "/api/teacher/get-lesson",
            params={"class_section_id": 1, "class_subject_id": 2},
            headers={"Authorization": "Bearer x", "school-code": "DEMO"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body.get("error") is False
        assert body.get("code") != 501
        assert body.get("details") != "contract-stub"
        assert body.get("data") == []
    finally:
        app.dependency_overrides.clear()


def test_teacher_create_lesson_posts_body(monkeypatch):
    captured = {}

    def _create(db, school, user, body):
        captured["body"] = body
        return ok("Data Stored Successfully", {"id": 1})

    app.dependency_overrides[deps.require_teacher_user] = _tenant
    _patch_compat(monkeypatch, create_lesson=_create)
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/teacher/create-lesson",
            data={
                "name": "Chapter 1",
                "class_section_id": "3",
                "class_subject_id": "9",
                "description": "Intro",
            },
            headers={"Authorization": "Bearer x", "school-code": "DEMO"},
        )
        assert resp.status_code == 200
        assert captured["body"]["name"] == "Chapter 1"
        assert resp.json()["error"] is False
    finally:
        app.dependency_overrides.clear()


def test_teacher_subjects_requires_teacher_role(monkeypatch):
    """Wrong role: require_teacher_user not overridden → dependency runs; use override that raises."""
    from app.api.deps import ApiError
    from app.core.responses import fail

    def _deny():
        raise ApiError(fail("Unauthorized Access"))

    app.dependency_overrides[deps.require_teacher_user] = _deny
    try:
        client = TestClient(app)
        resp = client.get(
            "/api/teacher/subjects",
            headers={"Authorization": "Bearer x", "school-code": "DEMO"},
        )
        assert resp.status_code == 200
        assert resp.json()["error"] is True
    finally:
        app.dependency_overrides.clear()


def test_staff_my_payroll_not_stub(monkeypatch):
    app.dependency_overrides[deps.require_staff_user] = _tenant
    _patch_compat(
        monkeypatch,
        my_payroll=lambda *a, **k: ok("Data Fetched Successfully", []),
    )
    try:
        client = TestClient(app)
        resp = client.get(
            "/api/staff/my-payroll",
            headers={"Authorization": "Bearer x", "school-code": "DEMO"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body.get("details") != "contract-stub"
        assert body.get("error") is False
    finally:
        app.dependency_overrides.clear()


def test_qr_punch_route(monkeypatch):
    app.dependency_overrides[deps.require_staff_user] = _tenant
    _patch_compat(
        monkeypatch,
        qr_punch=lambda *a, **k: ok("Punched Successfully", {"status": "in"}),
    )
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/staff/qr-attendance/punch",
            data={"token": "abc", "lat": "12.9", "lng": "77.5"},
            headers={"Authorization": "Bearer x", "school-code": "DEMO"},
        )
        assert resp.status_code == 200
        assert resp.json()["error"] is False
    finally:
        app.dependency_overrides.clear()


def test_tasks_crud_routes(monkeypatch):
    app.dependency_overrides[deps.require_staff_user] = _tenant
    _patch_compat(
        monkeypatch,
        list_tasks=lambda *a, **k: ok("Data Fetched Successfully", {"data": []}),
        create_task=lambda *a, **k: ok("Data Stored Successfully", {"id": 1}),
        update_task=lambda *a, **k: ok("Data Updated Successfully"),
        delete_task=lambda *a, **k: ok("Data Deleted Successfully"),
        task_status=lambda *a, **k: ok("Data Updated Successfully"),
    )
    try:
        client = TestClient(app)
        h = {"Authorization": "Bearer x", "school-code": "DEMO"}
        assert client.get("/api/staff/tasks", headers=h).json()["error"] is False
        assert client.post("/api/staff/tasks", data={"title": "T"}, headers=h).json()["error"] is False
        assert client.post("/api/staff/tasks/update", data={"id": "1"}, headers=h).json()["error"] is False
        assert client.post("/api/staff/tasks/delete", data={"id": "1"}, headers=h).json()["error"] is False
        assert client.post("/api/staff/tasks/status", data={"id": "1", "status": "done"}, headers=h).json()[
            "error"
        ] is False
    finally:
        app.dependency_overrides.clear()


def test_driver_routes_not_stub(monkeypatch):
    app.dependency_overrides[deps.require_staff_user] = _tenant
    _patch_compat(
        monkeypatch,
        driver_dashboard=lambda *a, **k: ok("Data Fetched Successfully", {"trips_today": 0}),
        driver_get_trips=lambda *a, **k: ok("Data Fetched Successfully", []),
        driver_vehicle_details=lambda *a, **k: ok("Data Fetched Successfully", []),
        driver_start_end_trip=lambda *a, **k: ok("Trip started successfully", {"id": 1}),
    )
    try:
        client = TestClient(app)
        h = {"Authorization": "Bearer x", "school-code": "DEMO"}
        assert client.get("/api/driver-helpr/dashboard", headers=h).json().get("details") != "contract-stub"
        assert client.get("/api/driver-helpr/get-trips", headers=h).json()["error"] is False
        assert client.get("/api/driver-helpr/get-vehicle-details", headers=h).json()["error"] is False
        assert (
            client.post(
                "/api/driver-helpr/trip/start-end",
                data={"trip_id": "1", "action": "start"},
                headers=h,
            ).json()["error"]
            is False
        )
    finally:
        app.dependency_overrides.clear()


def test_online_classes_and_profile(monkeypatch):
    app.dependency_overrides[deps.require_teacher_user] = _tenant
    app.dependency_overrides[deps.require_tenant_user] = _tenant
    _patch_compat(
        monkeypatch,
        online_class_subjects=lambda *a, **k: ok("Data Fetched Successfully", []),
        online_class_periods=lambda *a, **k: ok("Data Fetched Successfully", []),
        create_online_class=lambda *a, **k: ok("Data Stored Successfully", {"id": 9}),
        update_online_class=lambda *a, **k: ok("Data Updated Successfully"),
        delete_online_class=lambda *a, **k: ok("Data Deleted Successfully"),
        update_profile=lambda *a, **k: ok("Data Updated Successfully", {"id": 10}),
        teacher_timetable=lambda *a, **k: ok("Data Fetched Successfully", []),
    )
    try:
        client = TestClient(app)
        h = {"Authorization": "Bearer x", "school-code": "DEMO"}
        assert client.get("/api/teacher/online-classes/subject-classes", headers=h).json()["error"] is False
        assert (
            client.get(
                "/api/teacher/online-classes/periods",
                params={"subject_teacher_id": 1},
                headers=h,
            ).json()["error"]
            is False
        )
        assert (
            client.post(
                "/api/teacher/online-classes",
                data={"meeting_link": "https://meet.example/x", "subject_teacher_id": "1"},
                headers=h,
            ).json()["error"]
            is False
        )
        assert client.post("/api/update-profile", data={"first_name": "New"}, headers=h).json()["error"] is False
        assert (
            client.get("/api/teacher/teacher_timetable", params={"type": "online_class"}, headers=h).json()[
                "error"
            ]
            is False
        )
    finally:
        app.dependency_overrides.clear()


def test_exam_and_attendance_routes(monkeypatch):
    app.dependency_overrides[deps.require_teacher_user] = _tenant
    _patch_compat(
        monkeypatch,
        get_exam_list=lambda *a, **k: ok("Data Fetched Successfully", []),
        submit_exam_marks=lambda *a, **k: ok("Data Stored Successfully", {"updated": 0}),
        get_attendance=lambda *a, **k: ok("Data Fetched Successfully", []),
        submit_attendance=lambda *a, **k: ok("Data Stored Successfully"),
        get_assignments=lambda *a, **k: ok("Data Fetched Successfully", []),
        get_topics=lambda *a, **k: ok("Data Fetched Successfully", []),
    )
    try:
        client = TestClient(app)
        h = {"Authorization": "Bearer x", "school-code": "DEMO"}
        assert client.get("/api/teacher/get-exam-list", headers=h).json().get("details") != "contract-stub"
        assert (
            client.post(
                "/api/teacher/submit-exam-marks/subject",
                data={"exam_id": "1", "class_subject_id": "2"},
                headers=h,
            ).json()["error"]
            is False
        )
        assert (
            client.get(
                "/api/teacher/get-attendance",
                params={"class_section_id": 1, "date": "2026-04-02"},
                headers=h,
            ).json()["error"]
            is False
        )
        assert client.get("/api/teacher/get-assignment", headers=h).json()["error"] is False
        assert client.get("/api/teacher/get-topic", params={"lesson_id": 1}, headers=h).json()["error"] is False
    finally:
        app.dependency_overrides.clear()


def test_router_registers_teacher_flutter_paths():
    from tests_offline.route_index import api_route_paths

    registered = api_route_paths(app)
    for path in (
        "/api/teacher/get-lesson",
        "/api/teacher/create-lesson",
        "/api/staff/my-payroll",
        "/api/staff/qr-attendance/punch",
        "/api/staff/tasks",
        "/api/driver-helpr/dashboard",
        "/api/update-profile",
        "/api/teacher/online-classes",
    ):
        assert path in registered, f"missing route {path}"
