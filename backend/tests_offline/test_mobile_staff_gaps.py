"""Staff-app routes that used to return contract stubs."""

from __future__ import annotations

from datetime import date, datetime

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import deps, teacher_staff_flutter as flutter_api
from app.core.config import get_settings
from app.core.responses import ok
from app.main import app
from app.models.tables import (
    USER_MODEL,
    Base,
    ExpenseCategory,
    Leave,
    ModelHasRole,
    Notification,
    Role,
    School,
    SchoolBranch,
    Staff,
    Student,
    TransportAttendanceEvent,
    TransportExpense,
    TransportTrip,
    TransportVehicle,
    User,
)
from app.services import mobile_staff_gaps as gaps
from app.services.mobile_portal import list_notifications
from fastapi.testclient import TestClient
from tests_offline.route_index import iter_api_routes


@pytest.fixture(autouse=True)
def _reset_settings(monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("APP_DEBUG", "true")
    monkeypatch.setenv("SESSION_SECRET", "test-production-session-secret-32b")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _sqlite_functions(dbapi_conn, _):  # noqa: ANN001
        dbapi_conn.create_function(
            "btrim", 1, lambda value: value.strip() if isinstance(value, str) else value, deterministic=True
        )

    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _school(db, code: str, email: str) -> School:
    school = School(
        name=code,
        address="",
        support_phone="",
        support_email=email,
        tagline="",
        logo="",
        status=1,
        code=code,
        domain=f"{code}.example.test",
        domain_type="default",
        domain_verified=1,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db.add(school)
    db.commit()
    db.refresh(school)
    branch = SchoolBranch(school_id=school.id, name="Main", code="MAIN", status=1, is_default=1)
    db.add(branch)
    db.commit()
    db.refresh(branch)
    school.main_branch_id = branch.id  # type: ignore[attr-defined]
    return school


def _user(db, school: School, email: str, role_name: str) -> User:
    user = User(
        first_name="Ada",
        last_name="Staff",
        email=email,
        password="hashed",
        status=1,
        school_id=school.id,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    role = db.scalar(select(Role).where(Role.school_id == school.id, Role.name == role_name, Role.guard_name == "web"))
    if role is None:
        role = Role(name=role_name, guard_name="web", school_id=school.id)
        db.add(role)
        db.commit()
        db.refresh(role)
    db.add(ModelHasRole(role_id=role.id, model_type=USER_MODEL, model_id=user.id))
    db.commit()
    return user


def _staff(db, school: School, user: User) -> Staff:
    branch_id = db.scalar(select(SchoolBranch.id).where(SchoolBranch.school_id == school.id))
    row = Staff(user_id=user.id, school_id=school.id, branch_id=branch_id, salary=0, employment_status="active")
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def test_school_admin_approves_only_own_school_leave(db):
    school = _school(db, "ONE", "one@example.test")
    other = _school(db, "TWO", "two@example.test")
    admin = _user(db, school, "admin@example.test", "School Admin")
    teacher = _user(db, school, "teacher@example.test", "Teacher")
    outsider = _user(db, other, "out@example.test", "Teacher")
    own_branch = db.scalar(select(SchoolBranch.id).where(SchoolBranch.school_id == school.id))
    other_branch = db.scalar(select(SchoolBranch.id).where(SchoolBranch.school_id == other.id))
    own = Leave(
        user_id=teacher.id,
        reason="Clinic",
        from_date=date(2026, 12, 1),
        to_date=date(2026, 12, 1),
        status=0,
        school_id=school.id,
        branch_id=own_branch,
        session_year_id=1,
    )
    foreign = Leave(
        user_id=outsider.id,
        reason="Other school",
        from_date=date(2026, 12, 2),
        to_date=date(2026, 12, 2),
        status=0,
        school_id=other.id,
        branch_id=other_branch,
        session_year_id=1,
    )
    db.add_all([own, foreign])
    db.commit()

    listed = gaps.list_leave_requests(db, school, admin)
    assert listed["error"] is False
    assert [item["id"] for item in listed["data"]] == [own.id]
    assert gaps.list_leave_requests(db, school, teacher)["data"] == []

    denied = gaps.decide_leave(db, school, teacher, {"leave_id": own.id, "status": 1})
    assert denied["error"] is True
    assert denied["code"] == 403
    approved = gaps.decide_leave(db, school, admin, {"leave_id": own.id, "status": 1})
    assert approved["error"] is False
    assert approved["data"]["status"] == 1
    blocked = gaps.decide_leave(db, school, admin, {"leave_id": foreign.id, "status": 2})
    assert blocked["code"] == 404
    db.refresh(foreign)
    assert foreign.status == 0


def test_leave_details_hide_another_schools_staff(db):
    school = _school(db, "ONE", "one@example.test")
    other = _school(db, "TWO", "two@example.test")
    admin = _user(db, school, "admin@example.test", "School Admin")
    outsider = _user(db, other, "out@example.test", "Teacher")
    result = gaps.user_leave_details(db, school, admin, staff_id=outsider.id, session_year_id=1, month=12)
    assert result["code"] == 404
    own = gaps.user_leave_details(db, school, admin, staff_id=admin.id, session_year_id=1, month=None)
    assert own["error"] is False
    assert own["data"]["taken_leaves"] == 0


def test_targeted_notification_is_hidden_from_other_users(db):
    school = _school(db, "ONE", "one@example.test")
    sender = _user(db, school, "admin@example.test", "School Admin")
    target = _user(db, school, "teacher@example.test", "Teacher")
    other = _user(db, school, "other@example.test", "Teacher")
    sent = gaps.send_staff_notification(
        db,
        school,
        sender,
        {"title": "Duty", "message": "Gate duty", "type": "users", "user_id": [target.id]},
    )
    assert sent["error"] is False
    visible = list_notifications(db, school.id, target.id)
    hidden = list_notifications(db, school.id, other.id)
    assert [item["id"] for item in visible["data"]] == [sent["data"]["id"]]
    assert hidden["data"] == []
    removed = gaps.delete_staff_notification(db, school, other, {"notification_id": sent["data"]["id"]})
    assert removed["code"] == 403
    assert db.get(Notification, sent["data"]["id"]).deleted_at is None


def test_users_by_role_stays_inside_the_school(db):
    school = _school(db, "ONE", "one@example.test")
    other = _school(db, "TWO", "two@example.test")
    _user(db, school, "teacher@example.test", "Teacher")
    _user(db, other, "foreign@example.test", "Teacher")
    result = gaps.users_by_role(db, school, {"roles": ["Teacher"], "page": 1})
    emails = [item["email"] for item in result["data"]["data"]]
    assert emails == ["teacher@example.test"]
    assert "password" not in result["data"]["data"][0]


def test_dio_empty_bracket_form_lists_are_applied(db):
    """Staff Dio uses ListFormat.multiCompatible: user_id[] and records[][user_id]."""
    school = _school(db, "ONE", "one@example.test")
    sender = _user(db, school, "admin@example.test", "School Admin")
    target = _user(db, school, "teacher@example.test", "Teacher")
    other = _user(db, school, "other@example.test", "Teacher")
    sent = gaps.send_staff_notification(
        db,
        school,
        sender,
        {
            "title": "Duty",
            "message": "Gate duty",
            "type": "Specific users",
            "user_id[]": [str(target.id)],
            "roles[]": "Teacher",
        },
    )
    assert sent["error"] is False
    assert [item["id"] for item in list_notifications(db, school.id, target.id)["data"]] == [sent["data"]["id"]]
    assert list_notifications(db, school.id, other.id)["data"] == []
    by_role = gaps.users_by_role(db, school, {"roles[]": ["Teacher"], "page": "1"})
    assert {item["email"] for item in by_role["data"]["data"]} == {"teacher@example.test", "other@example.test"}

    driver_user = _user(db, school, "driver@example.test", "Driver")
    driver = _staff(db, school, driver_user)
    vehicle = TransportVehicle(
        school_id=school.id,
        branch_id=driver.branch_id,
        name="Bus",
        registration_no="KA11",
        driver_staff_id=driver.id,
        status=1,
    )
    pupil = User(
        first_name="Sam",
        last_name="Student",
        email="sam@example.test",
        password="hashed",
        status=1,
        school_id=school.id,
    )
    db.add_all([vehicle, pupil])
    db.commit()
    db.refresh(vehicle)
    db.refresh(pupil)
    trip = TransportTrip(
        school_id=school.id,
        branch_id=driver.branch_id,
        route_id=1,
        vehicle_id=vehicle.id,
        driver_staff_id=driver.id,
        status="in_progress",
    )
    db.add(trip)
    db.add(
        Student(
            user_id=pupil.id,
            class_section_id=1,
            admission_no="A11",
            admission_date=date(2026, 4, 1),
            school_id=school.id,
            branch_id=driver.branch_id,
            guardian_id=driver_user.id,
            session_year_id=1,
        )
    )
    db.commit()
    marked = gaps.create_transport_attendance(
        db,
        school,
        driver_user,
        {
            "trip_id": str(trip.id),
            "pickup_drop": "0",
            "records[][user_id]": [str(pupil.id), str(other.id)],
            "records[][status]": ["present", "absent"],
        },
    )
    assert marked["error"] is False
    assert marked["data"]["saved"] == 1
    single = gaps._record_rows({"records[][user_id]": "4", "records[][status]": "present"})
    assert single == [{"user_id": "4", "status": "present"}]


def test_trip_location_and_attendance_are_school_scoped(db):
    school = _school(db, "ONE", "one@example.test")
    other = _school(db, "TWO", "two@example.test")
    driver_user = _user(db, school, "driver@example.test", "Driver")
    driver = _staff(db, school, driver_user)
    branch_id = driver.branch_id
    other_branch = db.scalar(select(SchoolBranch.id).where(SchoolBranch.school_id == other.id))
    vehicle = TransportVehicle(
        school_id=school.id,
        branch_id=branch_id,
        name="Bus",
        registration_no="KA01",
        driver_staff_id=driver.id,
        status=1,
    )
    db.add(vehicle)
    db.commit()
    db.refresh(vehicle)
    trip = TransportTrip(
        school_id=school.id,
        branch_id=branch_id,
        route_id=1,
        vehicle_id=vehicle.id,
        driver_staff_id=driver.id,
        status="in_progress",
    )
    other_trip = TransportTrip(
        school_id=other.id,
        branch_id=other_branch,
        route_id=1,
        vehicle_id=vehicle.id,
        status="in_progress",
    )
    pupil = User(
        first_name="Sam",
        last_name="Student",
        email="sam@example.test",
        password="hashed",
        status=1,
        school_id=school.id,
    )
    db.add_all([trip, other_trip, pupil])
    db.commit()
    db.refresh(pupil)
    db.add(
        Student(
            user_id=pupil.id,
            class_section_id=1,
            admission_no="A1",
            admission_date=date(2026, 4, 1),
            school_id=school.id,
            branch_id=branch_id,
            guardian_id=driver_user.id,
            session_year_id=1,
        )
    )
    db.commit()

    denied = gaps.record_trip_location(
        db, school, driver_user, {"trip_id": other_trip.id, "latitude": "12.9", "longitude": "77.5"}
    )
    assert denied["code"] == 404
    saved = gaps.record_trip_location(
        db, school, driver_user, {"trip_id": trip.id, "latitude": "12.900000", "longitude": "77.500000"}
    )
    assert saved["error"] is False
    marked = gaps.create_transport_attendance(
        db,
        school,
        driver_user,
        {
            "trip_id": trip.id,
            "pickup_drop": 0,
            "records": [
                {"user_id": pupil.id, "status": "present"},
                {"user_id": pupil.id, "status": "absent"},
            ],
        },
    )
    assert marked["error"] is False
    assert marked["data"]["saved"] == 1
    again = gaps.create_transport_attendance(
        db,
        school,
        driver_user,
        {"trip_id": trip.id, "pickup_drop": 0, "records": [{"user_id": pupil.id, "status": "present"}]},
    )
    assert again["code"] == 409
    events = list(db.scalars(select(TransportAttendanceEvent).where(TransportAttendanceEvent.trip_id == trip.id)))
    assert len(events) == 1
    assert events[0].event_type == "board"


def test_transport_expense_rejects_another_schools_vehicle(db):
    school = _school(db, "ONE", "one@example.test")
    other = _school(db, "TWO", "two@example.test")
    admin = _user(db, school, "admin@example.test", "School Admin")
    branch_id = db.scalar(select(SchoolBranch.id).where(SchoolBranch.school_id == school.id))
    other_branch = db.scalar(select(SchoolBranch.id).where(SchoolBranch.school_id == other.id))
    vehicle = TransportVehicle(
        school_id=other.id,
        branch_id=other_branch,
        name="Other",
        registration_no="KA02",
        status=1,
    )
    category = ExpenseCategory(school_id=school.id, name="Fuel", description="")
    db.add_all([vehicle, category])
    db.commit()
    rejected = gaps.create_transport_expense(
        db,
        school,
        admin,
        {
            "vehicle_id": vehicle.id,
            "category_id": category.id,
            "title": "Diesel",
            "ref_no": "R1",
            "amount": "100",
            "date": "2026-12-17",
            "description": "Fill",
        },
    )
    assert rejected["code"] == 404
    own_vehicle = TransportVehicle(
        school_id=school.id,
        branch_id=branch_id,
        name="Own",
        registration_no="KA03",
        status=1,
    )
    db.add(own_vehicle)
    db.commit()
    created = gaps.create_transport_expense(
        db,
        school,
        admin,
        {
            "vehicle_id": own_vehicle.id,
            "category_id": category.id,
            "title": "Diesel",
            "ref_no": "R1",
            "amount": "100",
            "date": "2026-12-17",
            "description": "Fill",
        },
    )
    assert created["error"] is False
    listed = gaps.list_transport_expenses(db, other)
    assert listed["data"] == []
    assert db.scalar(select(TransportExpense).where(TransportExpense.school_id == school.id)).title == "Diesel"


def test_staff_gap_routes_are_not_stubs(monkeypatch):
    app.dependency_overrides[deps.require_staff_user] = lambda: (None, None, None)
    monkeypatch.setattr(gaps, "list_leave_requests", lambda *args, **kwargs: ok("ok", []))
    try:
        client = TestClient(app)
        response = client.get(
            "/api/staff/leave-request",
            headers={"Authorization": "Bearer x", "school-code": "DEMO"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["error"] is False
        assert body.get("code") != 501
        assert body.get("details") != "contract-stub"
    finally:
        app.dependency_overrides.clear()

    needed = {
        ("/api/staff/leave-request", "GET"),
        ("/api/staff/leave-approve", "POST"),
        ("/api/staff-leaves-details", "GET"),
        ("/api/staff/notification", "POST"),
        ("/api/staff/notification-delete", "POST"),
        ("/api/users-by-role", "POST"),
        ("/api/transport/expense/categories/list", "GET"),
        ("/api/create-transportation-expense", "POST"),
        ("/api/get-transportation-expense", "GET"),
        ("/api/transportation/trip/location", "POST"),
        ("/api/transport/attendance/create", "POST"),
    }
    found = set()
    for path, route in iter_api_routes(app):
        if route.endpoint.__module__.endswith("stubs"):
            continue
        for method in route.methods or []:
            if (path, method) in needed:
                found.add((path, method))
    assert found == needed
    assert flutter_api.staff_leave_requests.__module__.endswith("teacher_staff_flutter")
