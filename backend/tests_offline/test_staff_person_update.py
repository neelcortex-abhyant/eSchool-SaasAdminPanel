"""School-admin edits from the staff app person screens."""

from __future__ import annotations

from datetime import date, datetime

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.main import app
from app.models.tables import (
    USER_MODEL,
    Base,
    ModelHasRole,
    Role,
    School,
    SchoolBranch,
    Staff,
    Student,
    User,
)
from app.services import mobile_staff_gaps as gaps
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


def _school(db, code: str, email: str) -> tuple[School, int]:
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
    return school, branch.id


def _user(db, school: School, email: str, role_name: str, *, branch_id: int | None = None) -> User:
    user = User(
        first_name="Ada",
        last_name="Person",
        email=email,
        password="hashed-secret",
        status=1,
        school_id=school.id,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    role = db.scalar(
        select(Role).where(Role.school_id == school.id, Role.name == role_name, Role.guard_name == "web")
    )
    if role is None:
        role = Role(name=role_name, guard_name="web", school_id=school.id)
        db.add(role)
        db.commit()
        db.refresh(role)
    db.add(ModelHasRole(role_id=role.id, model_type=USER_MODEL, model_id=user.id))
    if role_name in {"Teacher", "Staff", "Driver"}:
        db.add(
            Staff(
                user_id=user.id,
                school_id=school.id,
                branch_id=branch_id,
                salary=0,
                employment_status="active",
                employee_id=f"EMP-{user.id}",
            )
        )
    db.commit()
    return user


def _student(db, school: School, branch_id: int, email: str, admission_no: str, roll: int | None) -> tuple[User, Student]:
    user = _user(db, school, email, "Student")
    row = Student(
        user_id=user.id,
        class_section_id=7,
        admission_no=admission_no,
        roll_number=roll,
        admission_date=date(2026, 4, 1),
        school_id=school.id,
        branch_id=branch_id,
        guardian_id=user.id,
        session_year_id=1,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return user, row


def _form(**overrides) -> dict:
    body = {
        "first_name": "Mina",
        "last_name": "Rao",
        "mobile": "9000000000",
        "email": "mina@example.test",
        "gender": "female",
        "dob": "2012-04-01",
        "current_address": "Lane 1",
        "permanent_address": "-",
    }
    body.update(overrides)
    return body


def test_school_admin_updates_student_from_flutter_form(db):
    school, branch_id = _school(db, "ONE", "one@example.test")
    admin = _user(db, school, "admin@example.test", "School Admin", branch_id=branch_id)
    teacher = _user(db, school, "teacher@example.test", "Teacher", branch_id=branch_id)
    pupil, student = _student(db, school, branch_id, "sam@example.test", "ADM-1", 1)
    result = gaps.update_managed_student(
        db,
        school,
        admin,
        _form(
            user_id=str(pupil.id),
            student_id=str(student.id),
            admission_no="ADM-9",
            roll_number="12",
            email="mina@example.test",
        ),
    )
    assert result["error"] is False
    assert result["message"] == "Updated successfully"
    assert result["data"]["admission_no"] == "ADM-9"
    assert result["data"]["roll_number"] == 12
    assert "password" not in result["data"]
    assert "hashed-secret" not in str(result)
    db.refresh(pupil)
    assert pupil.password == "hashed-secret"
    assert pupil.first_name == "Mina"
    assert pupil.email == "mina@example.test"
    denied = gaps.update_managed_student(
        db,
        school,
        teacher,
        _form(user_id=str(pupil.id), student_id=str(student.id), admission_no="ADM-9"),
    )
    assert denied["code"] == 403
    invalid = gaps.update_managed_student(
        db,
        school,
        admin,
        _form(first_name="  ", user_id=str(pupil.id), student_id=str(student.id), admission_no="ADM-9"),
    )
    assert invalid["code"] == 102


def test_student_update_blocks_other_schools_and_duplicates(db):
    school, branch_id = _school(db, "ONE", "one@example.test")
    other, other_branch = _school(db, "TWO", "two@example.test")
    admin = _user(db, school, "admin@example.test", "School Admin", branch_id=branch_id)
    pupil, student = _student(db, school, branch_id, "sam@example.test", "ADM-1", 1)
    taken_user, taken = _student(db, school, branch_id, "taken@example.test", "ADM-2", 4)
    foreign_user, foreign = _student(db, other, other_branch, "foreign@example.test", "ADM-1", 1)

    cross = gaps.update_managed_student(
        db,
        school,
        admin,
        _form(
            user_id=str(foreign_user.id),
            student_id=str(foreign.id),
            admission_no="ADM-8",
            email="foreign-new@example.test",
        ),
    )
    assert cross["code"] == 404
    db.refresh(foreign_user)
    assert foreign_user.first_name == "Ada"

    duplicate_email = gaps.update_managed_student(
        db,
        school,
        admin,
        _form(
            user_id=str(pupil.id),
            student_id=str(student.id),
            admission_no="ADM-1",
            email="TAKEN@example.test",
        ),
    )
    assert duplicate_email["code"] == 409
    db.refresh(pupil)
    assert pupil.email == "sam@example.test"

    duplicate_admission = gaps.update_managed_student(
        db,
        school,
        admin,
        _form(
            user_id=str(pupil.id),
            student_id=str(student.id),
            admission_no=" adm-2 ",
            email="sam@example.test",
        ),
    )
    assert duplicate_admission["code"] == 409
    db.refresh(student)
    assert student.admission_no == "ADM-1"

    duplicate_roll = gaps.update_managed_student(
        db,
        school,
        admin,
        _form(
            user_id=str(pupil.id),
            student_id=str(student.id),
            admission_no="ADM-1",
            email="sam@example.test",
            roll_number=str(taken.roll_number),
        ),
    )
    assert duplicate_roll["code"] == 409
    assert taken_user.email == "taken@example.test"


def test_teacher_and_staff_updates_stay_in_role_and_school(db):
    school, branch_id = _school(db, "ONE", "one@example.test")
    other, other_branch = _school(db, "TWO", "two@example.test")
    admin = _user(db, school, "admin@example.test", "School Admin", branch_id=branch_id)
    teacher = _user(db, school, "teacher@example.test", "Teacher", branch_id=branch_id)
    clerk = _user(db, school, "clerk@example.test", "Staff", branch_id=branch_id)
    outsider = _user(db, other, "out@example.test", "Teacher", branch_id=other_branch)

    updated = gaps.update_managed_teacher(
        db,
        school,
        admin,
        _form(user_id=str(teacher.id), email="teacher@example.test", mobile="9111111111", dob="1990-01-02"),
    )
    assert updated["error"] is False
    assert updated["data"]["mobile"] == "9111111111"
    assert "password" not in updated["data"]
    wrong_role = gaps.update_managed_teacher(
        db,
        school,
        admin,
        _form(user_id=str(clerk.id), email="clerk@example.test"),
    )
    assert wrong_role["code"] == 404
    cross = gaps.update_managed_teacher(
        db,
        school,
        admin,
        _form(user_id=str(outsider.id), email="out@example.test"),
    )
    assert cross["code"] == 404
    db.refresh(outsider)
    assert outsider.first_name == "Ada"

    staff_update = gaps.update_managed_staff(
        db,
        school,
        admin,
        _form(user_id=str(clerk.id), email="clerk@example.test", gender="male"),
    )
    assert staff_update["error"] is False
    db.refresh(clerk)
    assert clerk.gender == "male"

    other_staff = db.scalar(select(Staff).where(Staff.user_id == outsider.id))
    clash = gaps.update_managed_staff(
        db,
        school,
        admin,
        _form(user_id=str(clerk.id), email="clerk@example.test", employee_id=other_staff.employee_id),
    )
    assert clash["error"] is False
    same_school = db.scalar(select(Staff).where(Staff.user_id == teacher.id))
    duplicate = gaps.update_managed_staff(
        db,
        school,
        admin,
        _form(user_id=str(clerk.id), email="clerk@example.test", employee_id=same_school.employee_id),
    )
    assert duplicate["code"] == 409


def test_person_update_routes_are_registered():
    needed = {
        ("/api/staff/student/update", "POST"),
        ("/api/staff/teacher/update", "POST"),
        ("/api/staff/staff/update", "POST"),
    }
    found = set()
    for path, route in iter_api_routes(app):
        if route.endpoint.__module__.endswith("stubs"):
            continue
        for method in route.methods or []:
            if (path, method) in needed:
                found.add((path, method))
    assert found == needed
