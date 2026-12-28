"""Staff/Teacher app session: no false "401 Unauthenticated" for a valid token.

Regression: right after login the Staff app home screen (staff and teacher
academics containers) POSTs /api/get-vehicle-assignment-status. The backend
sent every non-student caller to the student/parent transport handler, which
answered ``{"error": true, "code": 401, "message": "Unauthenticated."}``. The
app treats any code-401 reply as an expired session, signs the user out and
returns to the login screen: a login loop for every teacher and staff user.

Throwaway SQLite database only.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import central_db
from app.core.security import hash_password
from app.main import app
from app.models.tables import (
    PersonalAccessToken,
    SchoolBranch,
    SessionYear,
    Staff,
    TransportVehicle,
)
from tests_offline import test_mobile_staff_gaps as fx

PASSWORD = "Probe-Pass-1"
CODE = "SESSIONT"
STAFF_ROLES = ["Teacher", "Staff", "Driver", "School Admin"]
STUDENT_PARENT_ONLY = [
    "/api/transport/dashboard",
    "/api/transport/plans/current",
    "/api/transportation/live-route",
]


@pytest.fixture(autouse=True)
def _settings(monkeypatch):
    yield from fx._reset_settings.__wrapped__(monkeypatch)


@pytest.fixture()
def db():
    yield from fx.db.__wrapped__()


@pytest.fixture(autouse=True)
def _clear_overrides():
    yield
    app.dependency_overrides.pop(central_db, None)


def _setup(db, role: str, email: str = "member@example.test"):
    school = fx._school(db, CODE, "sessiont@example.test")
    school.installed = 1
    db.add(SessionYear(name="2026", default=1, start_date=date(2026, 1, 1),
                       end_date=date(2026, 12, 31), school_id=school.id))
    db.commit()
    user = fx._user(db, school, email, role)
    fx._staff(db, school, user)  # every staff-app account has a staffs row
    user.password = hash_password(PASSWORD)
    db.commit()
    app.dependency_overrides[central_db] = lambda: db
    return TestClient(app), school, user


def _login(client, email="member@example.test", password=PASSWORD) -> dict:
    return client.post(
        "/api/teacher/login", data={"email": email, "password": password, "school_code": CODE}
    ).json()


def _h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "school-code": CODE}


def _vehicle_status(client, token: str, user_id: int) -> dict:
    # Same request as the app: Api.post with form field user_id.
    res = client.post("/api/get-vehicle-assignment-status", headers=_h(token),
                      data={"user_id": str(user_id)})
    assert res.status_code == 200
    return res.json()


# --- the login loop -------------------------------------------------------------


@pytest.mark.parametrize("role", STAFF_ROLES)
def test_home_screen_vehicle_status_never_answers_401(db, role):
    client, _school, user = _setup(db, role)
    token = _login(client)["token"]
    body = _vehicle_status(client, token, user.id)
    assert str(body.get("code")) != "401"
    assert body["error"] is False
    assert body["data"] == "false"  # VehicleAssignmentStatus.isNotAssigned


@pytest.mark.parametrize("field", ["driver_staff_id", "helper_staff_id"])
def test_driver_or_helper_of_active_vehicle_is_assigned(db, field):
    client, school, user = _setup(db, "Driver")
    staff_id = db.scalar(select(Staff.id).where(Staff.user_id == user.id))
    branch = db.scalar(select(SchoolBranch.id).where(SchoolBranch.school_id == school.id))
    db.add(TransportVehicle(school_id=school.id, branch_id=branch, name="Bus 1",
                            registration_no="KA01", status=1, **{field: staff_id}))
    db.commit()
    token = _login(client)["token"]
    assert _vehicle_status(client, token, user.id)["data"] == "assigned"


@pytest.mark.parametrize("change", ["inactive", "deleted", "other_school"])
def test_inactive_deleted_or_foreign_vehicle_is_not_assigned(db, change):
    client, school, user = _setup(db, "Driver")
    staff_id = db.scalar(select(Staff.id).where(Staff.user_id == user.id))
    vehicle_school = school.id
    if change == "other_school":
        other = fx._school(db, "OTHERSCH", "other@example.test")
        vehicle_school = other.id
    branch = db.scalar(select(SchoolBranch.id).where(SchoolBranch.school_id == vehicle_school))
    db.add(TransportVehicle(
        school_id=vehicle_school, branch_id=branch, name="Bus 1", registration_no="KA01",
        driver_staff_id=staff_id, status=0 if change == "inactive" else 1,
        deleted_at=datetime.utcnow() if change == "deleted" else None,
    ))
    db.commit()
    token = _login(client)["token"]
    assert _vehicle_status(client, token, user.id)["data"] == "false"


@pytest.mark.parametrize("role", STAFF_ROLES)
@pytest.mark.parametrize("path", STUDENT_PARENT_ONLY)
def test_student_parent_routes_refuse_staff_without_ending_session(db, role, path):
    client, _school, _user = _setup(db, role)
    token = _login(client)["token"]
    body = client.get(path, headers=_h(token)).json()
    assert body["error"] is True
    assert body["code"] == 403  # authenticated, wrong app: not a logout signal
    # Session still valid afterwards.
    assert client.get("/api/profile", headers=_h(token)).json()["error"] is False


@pytest.mark.parametrize("role", STAFF_ROLES)
@pytest.mark.parametrize("path", ["/api/users", "/api/users/chat/history"])
def test_staff_chat_routes_never_answer_401(db, role, path):
    client, _school, _user = _setup(db, role)
    token = _login(client)["token"]
    body = client.get(path, headers=_h(token)).json()
    assert str(body.get("code")) != "401"
    assert body["error"] is False
    assert client.get("/api/profile", headers=_h(token)).json()["error"] is False


def test_parent_path_of_vehicle_status_is_unchanged(db):
    client, school, _user = _setup(db, "Teacher")
    parent = fx._user(db, school, "parent@example.test", "Guardian")
    parent.password = hash_password(PASSWORD)
    db.commit()
    from app.services.mobile_auth import issue_token

    token = issue_token(db, parent)
    body = client.post("/api/get-vehicle-assignment-status", headers=_h(token), data={}).json()
    # Parent branch still runs (needs child_id), not the staff branch.
    assert body["error"] is True
    assert "child id" in body["message"].lower()


# --- full flow, both roles -------------------------------------------------------


@pytest.mark.parametrize("role", ["Staff", "Teacher"])
def test_login_home_logout_login_again(db, role):
    client, _school, user = _setup(db, role)
    first = _login(client)
    assert first["error"] is False and first["token"]
    token = first["token"]
    assert first["data"]["id"] == user.id

    for path in ("/api/profile", "/api/staff/features-permission", "/api/staff/counter",
                 "/api/holidays", "/api/leaves?type=0", "/api/school-settings"):
        body = client.get(path, headers=_h(token)).json()
        assert str(body.get("code")) != "401", path
        assert body["error"] is False, (path, body.get("message"))
    assert _vehicle_status(client, token, user.id)["error"] is False

    out = client.post("/api/logout", headers=_h(token)).json()
    assert out["error"] is False
    gone = client.get("/api/profile", headers=_h(token)).json()
    assert gone["error"] is True and gone["code"] == 401  # real logout still 401

    again = _login(client)
    assert again["error"] is False and again["token"] != token
    assert client.get("/api/profile", headers=_h(again["token"])).json()["error"] is False


# --- genuine 401s are preserved ---------------------------------------------------


@pytest.mark.parametrize("role", ["Staff", "Teacher"])
def test_invalid_credentials_and_bad_or_expired_token(db, role):
    client, _school, _user = _setup(db, role)
    bad = _login(client, password="wrong-password")
    assert bad["error"] is True and not bad.get("token")

    assert client.get("/api/profile", headers=_h("1|not-a-real-token")).json()["code"] == 401

    token = _login(client)["token"]
    row = db.get(PersonalAccessToken, int(token.split("|", 1)[0]))
    row.expires_at = datetime.utcnow() - timedelta(minutes=1)
    db.commit()
    expired = client.get("/api/profile", headers=_h(token)).json()
    assert expired["error"] is True and expired["code"] == 401
    expired_vs = _vehicle_status(client, token, 1)
    assert expired_vs["code"] == 401  # no staff shortcut before authentication
