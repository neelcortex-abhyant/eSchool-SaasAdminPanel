"""Student login: admission_no primary, email fallback, school_code rules, security gates."""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import select

from app.core.database import session_factory
from app.core.security import hash_password, utcnow
from app.models.tables import (
    USER_MODEL,
    ModelHasRole,
    Role,
    School,
    SessionYear,
    Student,
    User,
)


def _now():
    return utcnow()


def _school(db, code: str) -> School:
    return db.scalar(select(School).where(School.code == code))


def _assign_student_role(db, user_id: int, school_id: int) -> None:
    role = db.scalar(
        select(Role).where(Role.name == "Student", Role.guard_name == "web", Role.school_id == school_id)
    )
    if role is None:
        role = Role(name="Student", guard_name="web", school_id=school_id, created_at=_now())
        db.add(role)
        db.flush()
    db.add(ModelHasRole(role_id=role.id, model_type=USER_MODEL, model_id=user_id))


def _template_student(db, school_id: int) -> Student:
    return db.scalar(select(Student).where(Student.school_id == school_id))


def _add_student(
    *,
    email: str,
    admission_no: str,
    password: str = "secret",
    school_code: str = "DEMO",
    status: int = 1,
    deleted: bool = False,
    session_year_id: int | None = None,
    use_default_year: bool = True,
    roll_number: int | None = None,
) -> int:
    db = session_factory()()
    try:
        school = _school(db, school_code)
        template = _template_student(db, school.id)
        year_id = session_year_id
        if year_id is None and use_default_year:
            year_id = template.session_year_id
        user = User(
            first_name="Test",
            last_name=admission_no,
            email=email,
            password=hash_password(password),
            status=status,
            school_id=school.id,
            created_at=_now(),
            updated_at=_now(),
        )
        db.add(user)
        db.flush()
        _assign_student_role(db, user.id, school.id)
        # Unique (school, session, class_section, roll) — derive from user id when unset.
        resolved_roll = roll_number if roll_number is not None else (10_000 + int(user.id))
        student = Student(
            user_id=user.id,
            class_section_id=template.class_section_id,
            admission_no=admission_no,
            roll_number=resolved_roll,
            admission_date=date(2026, 4, 1),
            school_id=school.id,
            guardian_id=template.guardian_id,
            session_year_id=year_id,
            created_at=_now(),
            updated_at=_now(),
            deleted_at=datetime.now(timezone.utc).replace(tzinfo=None) if deleted else None,
        )
        db.add(student)
        db.commit()
        return student.id
    finally:
        db.close()


def _add_non_default_session_year(school_code: str = "DEMO") -> int:
    db = session_factory()()
    try:
        school = _school(db, school_code)
        year = SessionYear(
            name="Old-Year",
            default=0,
            start_date=date(2025, 1, 1),
            end_date=date(2025, 12, 31),
            school_id=school.id,
            created_at=_now(),
        )
        db.add(year)
        db.commit()
        return year.id
    finally:
        db.close()


def _set_school_code(old: str, new: str) -> None:
    db = session_factory()()
    try:
        school = _school(db, old)
        school.code = new
        db.commit()
    finally:
        db.close()


def _login(client, **form):
    data = {"school_code": "DEMO", "password": "secret", **form}
    return client.post("/api/student/login", data=data)


def test_admission_number_login_when_email_differs(client):
    _add_student(email="adm-real@school.test", admission_no="ADM-9001")
    body = _login(client, gr_number="ADM-9001").json()
    assert body["error"] is False
    assert body["token"]
    assert body["data"]["admission_no"] == "ADM-9001"


def test_admission_number_login_case_insensitive(client):
    _add_student(email="adm-case@school.test", admission_no="AdmCase01")
    body = _login(client, gr_number="admcase01").json()
    assert body["error"] is False
    assert body["data"]["admission_no"] == "AdmCase01"


def test_legacy_email_login_still_works(client):
    _add_student(email="legacy.student@school.test", admission_no="LEG-EMAIL-1")
    body = _login(client, gr_number="legacy.student@school.test").json()
    assert body["error"] is False
    assert body["data"]["admission_no"] == "LEG-EMAIL-1"


def test_student_without_real_email_logs_in_via_admission(client):
    placeholder = "student.abcdef12@1.eschool.internal"
    _add_student(email=placeholder, admission_no="NOEMAIL-01")
    via_email = _login(client, gr_number=placeholder).json()
    # Placeholder email still works as legacy fallback, but product path is admission.
    assert via_email["error"] is False
    via_adm = _login(client, gr_number="NOEMAIL-01").json()
    assert via_adm["error"] is False
    assert via_adm["data"]["admission_no"] == "NOEMAIL-01"


def test_fixture_gr001_still_logs_in(client):
    body = _login(client, gr_number="GR001").json()
    assert body["error"] is False
    assert body["data"]["admission_no"] == "GR001"


def test_wrong_school_code(client):
    body = _login(client, gr_number="GR001", school_code="NOPE").json()
    assert body["error"] is True
    assert body["code"] == 101


def test_wrong_password(client):
    body = _login(client, gr_number="GR001", password="nope").json()
    assert body["error"] is True
    assert body["code"] == 101


def test_inactive_student_rejected(client):
    _add_student(email="inactive@school.test", admission_no="INACT-01", status=0)
    body = _login(client, gr_number="INACT-01").json()
    assert body["error"] is True
    assert body["code"] == 101


def test_deleted_student_rejected(client):
    _add_student(email="deleted@school.test", admission_no="DEL-01", deleted=True)
    body = _login(client, gr_number="DEL-01").json()
    assert body["error"] is True
    assert body["code"] == 101


def test_session_year_mismatch_rejected(client):
    old_year = _add_non_default_session_year()
    _add_student(
        email="oldyear@school.test",
        admission_no="OLDYR-01",
        session_year_id=old_year,
        use_default_year=False,
    )
    body = _login(client, gr_number="OLDYR-01").json()
    assert body["error"] is True
    assert body["code"] == 101


def test_school_code_normalized_case_and_whitespace(client):
    body = _login(client, gr_number="GR001", school_code="  demo  ").json()
    assert body["error"] is False


def test_hyphen_underscore_school_codes(client):
    _set_school_code("DEMO", "DEMO-A_1")
    try:
        ok = _login(client, gr_number="GR001", school_code="demo-a_1").json()
        assert ok["error"] is False
        parent = client.post(
            "/api/parent/login",
            data={
                "email": "guardian@school.test",
                "password": "secret",
                "school_code": "DEMO-A_1",
            },
        ).json()
        # Parent path unchanged: exact code match; uppercase stored code works if client sends exact.
        assert parent["error"] is False
    finally:
        _set_school_code("DEMO-A_1", "DEMO")


def test_web_fcm_alias_accepted(client):
    body = client.post(
        "/api/student/login",
        data={
            "gr_number": "GR001",
            "password": "secret",
            "school_code": "DEMO",
            "web_fcm": "web-token-xyz",
        },
    ).json()
    assert body["error"] is False
    assert body["data"]["fcm_id"] == "web-token-xyz"


def test_parent_teacher_login_regression(client):
    parent = client.post(
        "/api/parent/login",
        data={"email": "guardian@school.test", "password": "secret", "school_code": "DEMO"},
    ).json()
    assert parent["error"] is False
    teacher = client.post(
        "/api/teacher/login",
        data={"email": "teacher@school.test", "password": "secret", "school_code": "DEMO"},
    ).json()
    assert teacher["error"] is False
    # Parent/teacher still reject invalid school without student-only hyphen validation change breaking them.
    bad = client.post(
        "/api/parent/login",
        data={"email": "guardian@school.test", "password": "secret", "school_code": "NOPE"},
    ).json()
    assert bad["error"] is True


def test_invalid_school_code_charset_validation(client):
    body = _login(client, gr_number="GR001", school_code="DEMO!").json()
    assert body["error"] is True
    assert body["code"] == 102
