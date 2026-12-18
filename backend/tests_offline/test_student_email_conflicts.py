"""Duplicate email on student/parent create returns 409, never a raw 500.

``uq_users_school_email`` is UNIQUE(school_id, email) over every users row,
soft-deleted ones included. These tests use a throwaway SQLite database that
carries the same constraint; class-section, admission-number and profile
helpers are stubbed so only the user writes are exercised.
"""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.models.tables import Base, School, SchoolBranch, Student, StudentGuardian, User
from app.services.v1 import school_academics as academics
from app.services.v1 import school_people as people
from app.services.v1.school_academics import ARCHIVED_EMAIL_DETAIL, AcademicError


@pytest.fixture(autouse=True)
def _settings(monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("SESSION_SECRET", "test-production-session-secret-32b")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def engine():
    eng = create_engine(
        "sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(eng, "connect")
    def _fns(dbapi_conn, _):  # noqa: ANN001
        dbapi_conn.create_function(
            "btrim", 1, lambda v: v.strip() if isinstance(v, str) else v, deterministic=True
        )

    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def db(engine):
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


@pytest.fixture(autouse=True)
def _stub_academic_helpers(monkeypatch):
    """Keep the real user/role/student writes; stub unrelated lookups."""
    monkeypatch.setattr(
        people,
        "_assert_active_class_section",
        lambda db, school_id, cs_id, sy_id, branch_id=None: SimpleNamespace(branch_id=branch_id),
    )
    monkeypatch.setattr(people, "_assert_roll_unique", lambda *a, **k: None)
    monkeypatch.setattr(people, "_assert_admission_no_unique", lambda *a, **k: None)
    monkeypatch.setattr(people, "_link_guardian_row", lambda *a, **k: None)
    monkeypatch.setattr(
        people,
        "_student_profile",
        lambda db, school_id, student, user: {"student_id": student.id, "user_id": user.id},
    )
    monkeypatch.setattr(people, "hash_password", lambda raw: "hashed")


def _school(db, code: str) -> tuple[int, int]:
    school = School(
        name=code, address="", support_phone="", support_email=f"{code}@example.test",
        tagline="", logo="", status=1, code=code, domain=f"{code}.example.test",
        domain_type="default", domain_verified=1,
        created_at=datetime.utcnow(), updated_at=datetime.utcnow(),
    )
    db.add(school)
    db.commit()
    branch = SchoolBranch(school_id=school.id, name="Main", code="MAIN", status=1, is_default=1)
    db.add(branch)
    db.commit()
    return school.id, branch.id


def _existing_user(db, school_id: int, email: str, *, deleted: bool = False) -> int:
    user = User(
        first_name="Existing", last_name="Person", email=email, password="x", status=1,
        school_id=school_id, created_at=datetime.utcnow(), updated_at=datetime.utcnow(),
        deleted_at=datetime.utcnow() if deleted else None,
    )
    db.add(user)
    db.commit()
    return user.id


def _body(email: str | None = "kid@example.test", guardian_email: str = "parent@example.test",
          guardian_mobile: str = "9000000001") -> dict:
    return {
        "first_name": "Kid", "last_name": "Test", "dob": "2014-05-01", "gender": "female",
        "admission_date": "2026-04-01", "session_year_id": 1, "class_section_id": 1,
        "admission_no": "ADM-1", "current_address": "Lane 1", "email": email,
        "guardian": {
            "first_name": "Pat", "last_name": "Test", "relationship": "Mother",
            "email": guardian_email, "mobile": guardian_mobile,
        },
    }


def _counts(db) -> tuple[int, int, int]:
    return (
        db.scalar(select(func.count()).select_from(User)),
        db.scalar(select(func.count()).select_from(Student)),
        db.scalar(select(func.count()).select_from(StudentGuardian)),
    )


def _create(db, school_id: int, branch_id: int, body: dict) -> dict:
    return people.create_student(db, school_id, body, branch_id=branch_id)


# --- happy path ----------------------------------------------------------------


def test_valid_student_create_still_works(db):
    sid, bid = _school(db, "alpha")
    out = _create(db, sid, bid, _body())
    assert out["student_id"] and out["user_id"]
    assert _counts(db)[:2] == (2, 1)  # guardian + student user; one student


def test_same_email_in_another_school_is_allowed(db):
    a, _ = _school(db, "alpha")
    b, bid = _school(db, "beta")
    _existing_user(db, a, "kid@example.test")
    _existing_user(db, a, "parent@example.test", deleted=True)
    out = _create(db, b, bid, _body())
    assert out["student_id"]


# --- pre-check conflicts ----------------------------------------------------------


def test_duplicate_active_student_email_is_409_and_writes_nothing(db):
    sid, bid = _school(db, "alpha")
    _existing_user(db, sid, "kid@example.test")
    before = _counts(db)
    with pytest.raises(AcademicError) as exc:
        _create(db, sid, bid, _body(email="KID@example.test"))
    assert exc.value.status_code == 409
    assert _counts(db) == before


def test_student_email_held_by_soft_deleted_user_is_409_not_500(db):
    sid, bid = _school(db, "alpha")
    archived_id = _existing_user(db, sid, "kid@example.test", deleted=True)
    before = _counts(db)
    with pytest.raises(AcademicError) as exc:
        _create(db, sid, bid, _body())
    assert exc.value.status_code == 409
    assert exc.value.detail == ARCHIVED_EMAIL_DETAIL
    assert _counts(db) == before
    archived = db.get(User, archived_id)
    assert archived.deleted_at is not None  # never restored


def test_guardian_email_held_by_soft_deleted_user_is_409(db):
    sid, bid = _school(db, "alpha")
    _existing_user(db, sid, "parent@example.test", deleted=True)
    before = _counts(db)
    with pytest.raises(AcademicError) as exc:
        _create(db, sid, bid, _body())
    assert exc.value.status_code == 409
    assert exc.value.detail == ARCHIVED_EMAIL_DETAIL
    assert _counts(db) == before


def test_duplicate_active_parent_contact_email_is_409(db):
    sid, bid = _school(db, "alpha")
    _existing_user(db, sid, "parent@example.test")
    with pytest.raises(AcademicError) as exc:
        _create(db, sid, bid, _body())
    assert exc.value.status_code == 409


def test_student_and_new_guardian_same_email_is_409_and_writes_nothing(db):
    sid, bid = _school(db, "alpha")
    before = _counts(db)
    with pytest.raises(AcademicError) as exc:
        _create(db, sid, bid, _body(email="same@example.test", guardian_email="Same@example.test"))
    assert exc.value.status_code == 409
    assert _counts(db) == before


def test_archived_check_matches_constraint_exactly(db):
    # The constraint compares stored values exactly; a differently-cased
    # archived email never blocked an insert, so it must not start to now.
    sid, bid = _school(db, "alpha")
    _existing_user(db, sid, "Kid@Example.test", deleted=True)
    out = _create(db, sid, bid, _body(email="kid@example.test"))
    assert out["student_id"]


def test_create_parent_with_archived_email_is_409(db):
    sid, _ = _school(db, "alpha")
    _existing_user(db, sid, "parent@example.test", deleted=True)
    with pytest.raises(AcademicError) as exc:
        people.create_parent(
            db, sid,
            {"first_name": "Pat", "last_name": "Test", "email": "parent@example.test",
             "mobile": "9000000001"},
        )
    assert exc.value.status_code == 409


def test_shared_helper_used_by_staff_and_teacher_flows(db):
    sid, _ = _school(db, "alpha")
    _existing_user(db, sid, "staff@example.test", deleted=True)
    with pytest.raises(AcademicError) as exc:
        academics._assert_unique_school_email(db, sid, "staff@example.test")
    assert exc.value.status_code == 409
    academics._assert_unique_school_email(db, sid, "fresh@example.test")


# --- race: another request inserts the same email after the pre-checks ---------


def test_concurrent_duplicate_maps_to_409_and_rolls_back(db, engine, monkeypatch):
    sid, bid = _school(db, "alpha")
    real = people.email_held_by_archived_user
    other = sessionmaker(bind=engine)()

    def _racing_check(session, school_id, email):
        result = real(session, school_id, email)
        if email == "kid@example.test":
            # A parallel request commits the same email between check and insert.
            _existing_user(other, school_id, "kid@example.test")
        return result

    monkeypatch.setattr(people, "email_held_by_archived_user", _racing_check)
    with pytest.raises(AcademicError) as exc:
        _create(db, sid, bid, _body())
    other.close()
    assert exc.value.status_code == 409
    assert exc.value.detail == "Email is already used in this school"
    # Only the racing row exists: the guardian flushed earlier was rolled back.
    emails = sorted(db.scalars(select(User.email)).all())
    assert emails == ["kid@example.test"]
    assert db.scalar(select(func.count()).select_from(Student)) == 0


# --- other database errors stay server errors -----------------------------------


def test_non_email_unique_violation_keeps_generic_409(db):
    orig = type("UniqueViolation", (Exception,), {
        "sqlstate": "23505", "diag": SimpleNamespace(constraint_name="uq_students_admission_no")
    })("duplicate key value violates unique constraint")
    with pytest.raises(AcademicError) as exc:
        people._raise_user_write_conflict(db, IntegrityError("INSERT ...", {}, orig))
    assert exc.value.status_code == 409
    assert exc.value.detail == "A record with these details already exists"


def test_not_null_violation_is_500_with_safe_message(db):
    orig = type("NotNullViolation", (Exception,), {"sqlstate": "23502"})("null value in column")
    with pytest.raises(AcademicError) as exc:
        people._raise_user_write_conflict(db, IntegrityError("INSERT ...", {}, orig))
    assert exc.value.status_code == 500
    assert exc.value.detail == "Unable to save this record"


def test_postgres_email_constraint_name_is_detected():
    diag = SimpleNamespace(constraint_name="uq_users_school_email")
    orig = type("UniqueViolation", (Exception,), {"sqlstate": "23505", "diag": diag})("dup")
    assert academics.is_user_email_unique_violation(IntegrityError("x", {}, orig))
    other = type("UniqueViolation", (Exception,), {
        "sqlstate": "23505", "diag": SimpleNamespace(constraint_name="uq_students_admission")
    })("dup")
    assert not academics.is_user_email_unique_violation(IntegrityError("x", {}, other))


# --- HTTP layer: status + response format ----------------------------------------


def test_route_returns_409_http_error_without_internals(db):
    from app.api.v1 import school_admin

    sid, bid = _school(db, "alpha")
    _existing_user(db, sid, "kid@example.test", deleted=True)

    def _action():
        return people.create_student(db, sid, _body(), branch_id=bid)

    with pytest.raises(HTTPException) as exc:
        school_admin._run(_action)
    assert exc.value.status_code == 409
    detail = str(exc.value.detail)
    assert detail == ARCHIVED_EMAIL_DETAIL
    for leak in ("uq_users", "INSERT", "users.", "kid@example.test", "Existing"):
        assert leak not in detail
