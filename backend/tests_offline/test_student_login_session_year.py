"""Student app login (POST /api/student/login) and the school's session year.

Regression: a school with no default session year rejected every student with
"Invalid Login Credentials", even with the right school code, admission number
and password. The request mirrors the Flutter app (form fields school_code,
gr_number, password, fcm_id). Throwaway SQLite database only.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import central_db
from app.core.config import get_settings
from app.core.security import hash_password
from app.main import app
from app.models.tables import Base, School, SchoolBranch, SessionYear, Student, User
from app.services import mobile_auth

PASSWORD = "Correct-Pass-1"
CODE = "LOGINTEST1"
ADM = "ADM20260001"


@pytest.fixture(autouse=True)
def _settings(monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("SESSION_SECRET", "test-production-session-secret-32b")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def db():
    eng = create_engine(
        "sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(eng, "connect")
    def _fns(dbapi_conn, _):  # noqa: ANN001
        dbapi_conn.create_function(
            "btrim", 1, lambda v: v.strip() if isinstance(v, str) else v, deterministic=True
        )

    Base.metadata.create_all(eng)
    # Postgres keeps this index partial (only the default year); SQLite drops
    # the WHERE and would allow just one session year per school.
    with eng.begin() as conn:
        conn.exec_driver_sql("DROP INDEX uq_session_years_school_default_active")
    session = sessionmaker(bind=eng)()
    yield session
    session.close()
    eng.dispose()


@pytest.fixture()
def client(db, monkeypatch):
    # Profile payload needs class/section joins unrelated to this rule.
    monkeypatch.setattr(
        mobile_auth,
        "student_user_resource",
        lambda school_db, user, student, school, extra_data=None: {"id": user.id},
    )
    app.dependency_overrides[central_db] = lambda: db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(central_db, None)


def _seed(db, *, default_year: bool, student_in_year: str = "current",
          user_status: int = 1, deleted: bool = False) -> None:
    now = datetime.utcnow()
    school = School(
        name="Login Test", address="", support_phone="", support_email="s@example.test",
        tagline="", logo="", status=1, installed=1, code=CODE,
        domain="login.example.test", domain_type="default", domain_verified=1,
        created_at=now, updated_at=now,
    )
    db.add(school)
    db.commit()
    db.add(SchoolBranch(school_id=school.id, name="Main", code="MAIN", status=1, is_default=1))
    current = SessionYear(name="2026", default=1 if default_year else 0,
                          start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
                          school_id=school.id)
    older = SessionYear(name="2025", default=0, start_date=date(2025, 1, 1),
                        end_date=date(2025, 12, 31), school_id=school.id)
    db.add_all([current, older])
    db.commit()
    user = User(first_name="Stu", last_name="Dent", email="student.x@1.eschool.internal",
                password=hash_password(PASSWORD), status=user_status, school_id=school.id,
                created_at=now, updated_at=now, deleted_at=now if deleted else None)
    db.add(user)
    db.commit()
    db.add(Student(user_id=user.id, class_section_id=1, admission_no=ADM, roll_number=1,
                   admission_date=date(2026, 4, 1), school_id=school.id, branch_id=1,
                   guardian_id=user.id,
                   session_year_id=current.id if student_in_year == "current" else older.id,
                   enrollment_status="active"))
    db.commit()


def _login(client, *, gr=ADM, password=PASSWORD, code=CODE) -> dict:
    res = client.post(
        "/api/student/login",
        data={"school_code": code, "gr_number": gr, "password": password, "fcm_id": ""},
    )
    assert res.status_code == 200
    return res.json()


def test_login_succeeds_when_school_has_no_default_session_year(db, client):
    _seed(db, default_year=False)
    body = _login(client)
    assert body["error"] is False, body.get("message")
    assert body.get("token")


def test_login_succeeds_in_default_session_year(db, client):
    _seed(db, default_year=True)
    body = _login(client)
    assert body["error"] is False
    assert body.get("token")


def test_login_input_is_normalized_like_the_app_sends_it(db, client):
    _seed(db, default_year=False)
    body = _login(client, gr=f"  {ADM.lower()} ", code=f" {CODE.lower()} ")
    assert body["error"] is False


def test_student_outside_default_session_year_is_still_rejected(db, client):
    _seed(db, default_year=True, student_in_year="older")
    body = _login(client)
    assert body["error"] is True
    assert body["message"] == "Invalid Login Credentials"
    assert "token" not in body or not body["token"]


@pytest.mark.parametrize("default_year", [True, False])
def test_wrong_password_is_rejected(db, client, default_year):
    _seed(db, default_year=default_year)
    body = _login(client, password="wrong-password")
    assert body["error"] is True
    assert body["message"] == "Invalid Login Credentials"


@pytest.mark.parametrize("default_year", [True, False])
def test_inactive_student_is_rejected(db, client, default_year):
    _seed(db, default_year=default_year, user_status=0)
    body = _login(client)
    assert body["error"] is True
    assert body["message"] == "Invalid Login Credentials"


def test_deleted_student_is_rejected(db, client):
    _seed(db, default_year=False, deleted=True)
    body = _login(client)
    assert body["error"] is True


def test_unknown_admission_number_and_school_code_are_rejected(db, client):
    _seed(db, default_year=False)
    assert _login(client, gr="ADM29990001")["error"] is True
    assert _login(client, code="NOSUCHSCHOOL")["error"] is True
