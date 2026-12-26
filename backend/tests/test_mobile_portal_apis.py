"""Integration: student/parent portal APIs + login (admission/email)."""

from __future__ import annotations

from datetime import date, time

from sqlalchemy import select

from app.core.database import session_factory
from app.core.security import hash_password, utcnow
from app.models.tables import (
    ClassSection,
    ClassSubject,
    ClassTimetableEntry,
    Holiday,
    Homework,
    School,
    SchoolGalleryItem,
    SchoolSlider,
    Staff,
    Student,
    Subject,
    User,
)


def _login_student(client, **form):
    data = {"school_code": "DEMO", "gr_number": "GR001", "password": "secret", **form}
    return client.post("/api/student/login", data=data)


def _login_parent(client, **form):
    data = {
        "school_code": "DEMO",
        "email": "guardian@school.test",
        "password": "secret",
        **form,
    }
    return client.post("/api/parent/login", data=data)


def _auth(token: str, code: str = "DEMO") -> dict:
    return {"Authorization": f"Bearer {token}", "school-code": code}


def _school(db, code="DEMO"):
    return db.scalar(select(School).where(School.code == code))


def _seed_portal_rows():
    db = session_factory()()
    try:
        school = _school(db)
        student = db.scalar(select(Student).where(Student.school_id == school.id))
        teacher = db.scalar(select(User).where(User.email == "teacher@school.test"))
        subject = db.scalar(select(Subject).where(Subject.school_id == school.id))
        if subject is None:
            subject = Subject(
                name="Math",
                code="M1",
                medium_id=1,
                school_id=school.id,
                created_at=utcnow(),
            )
            db.add(subject)
            db.flush()
        link = db.get(ClassSection, student.class_section_id)
        existing_cs = db.scalar(
            select(ClassSubject).where(
                ClassSubject.school_id == school.id,
                ClassSubject.class_id == link.class_id,
                ClassSubject.subject_id == subject.id,
                ClassSubject.deleted_at.is_(None),
            )
        )
        if existing_cs is None:
            db.add(
                ClassSubject(
                    school_id=school.id,
                    class_id=link.class_id,
                    subject_id=subject.id,
                    created_at=utcnow(),
                    updated_at=utcnow(),
                )
            )
        music = Subject(
            name="Music", code="MU1", type="Elective", medium_id=1, school_id=school.id, created_at=utcnow()
        )
        db.add(music)
        db.flush()
        db.add(
            ClassSubject(
                school_id=school.id,
                class_id=link.class_id,
                subject_id=music.id,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        staff = None
        if teacher is not None:
            staff = db.scalar(
                select(Staff).where(Staff.user_id == teacher.id, Staff.school_id == school.id)
            )
            if staff is None:
                staff = Staff(
                    user_id=teacher.id,
                    school_id=school.id,
                    salary=0,
                    employment_status="active",
                    created_at=utcnow(),
                    updated_at=utcnow(),
                )
                db.add(staff)
                db.flush()
        entry = db.scalar(
            select(ClassTimetableEntry).where(
                ClassTimetableEntry.school_id == school.id,
                ClassTimetableEntry.class_section_id == student.class_section_id,
            )
        )
        if entry is None and teacher is not None and staff is not None:
            db.add(
                ClassTimetableEntry(
                    school_id=school.id,
                    session_year_id=student.session_year_id,
                    class_section_id=student.class_section_id,
                    subject_id=subject.id,
                    teacher_user_id=teacher.id,
                    staff_id=staff.id,
                    day="monday",
                    start_time=time(9, 0),
                    end_time=time(10, 0),
                    created_at=utcnow(),
                    updated_at=utcnow(),
                )
            )
        if db.scalar(select(Holiday).where(Holiday.school_id == school.id)) is None:
            db.add(
                Holiday(
                    school_id=school.id,
                    title="Republic Day",
                    holiday_date=date(2026, 1, 26),
                    created_at=utcnow(),
                    updated_at=utcnow(),
                )
            )
        if db.scalar(select(SchoolGalleryItem).where(SchoolGalleryItem.school_id == school.id)) is None:
            db.add(
                SchoolGalleryItem(
                    school_id=school.id,
                    title="Campus",
                    image_url="https://example.com/campus.jpg",
                    sort_order=1,
                    created_at=utcnow(),
                    updated_at=utcnow(),
                )
            )
        if db.scalar(select(SchoolSlider).where(SchoolSlider.school_id == school.id)) is None:
            db.add(
                SchoolSlider(
                    school_id=school.id,
                    title="Welcome",
                    image_url="https://example.com/slide.jpg",
                    sort_order=1,
                    status=1,
                    created_at=utcnow(),
                    updated_at=utcnow(),
                )
            )
        if (
            db.scalar(
                select(Homework).where(
                    Homework.school_id == school.id,
                    Homework.class_section_id == student.class_section_id,
                )
            )
            is None
            and teacher is not None
            and staff is not None
        ):
            db.add(
                Homework(
                    school_id=school.id,
                    session_year_id=student.session_year_id,
                    class_section_id=student.class_section_id,
                    subject_id=subject.id,
                    teacher_user_id=teacher.id,
                    staff_id=staff.id,
                    title="Worksheet 1",
                    instructions="Complete all questions",
                    assigned_date=date(2026, 4, 1),
                    deadline_at=utcnow(),
                    max_marks=10,
                    allow_late=0,
                    created_at=utcnow(),
                    updated_at=utcnow(),
                )
            )
        db.commit()
        return student.id, student.user_id
    finally:
        db.close()


def test_student_login_admission_and_parent_email(client):
    student = _login_student(client).json()
    assert student["error"] is False
    assert student["data"]["admission_no"] == "GR001"
    parent = _login_parent(client).json()
    assert parent["error"] is False
    assert parent["data"]["children"]


def test_parent_login_rejects_wrong_password_and_school(client):
    bad = _login_parent(client, password="nope").json()
    assert bad["error"] is True
    bad_school = _login_parent(client, school_code="NOPE").json()
    assert bad_school["error"] is True


def test_parent_login_normalizes_school_code_case(client):
    body = _login_parent(client, school_code="  demo  ").json()
    assert body["error"] is False


def test_student_forgot_password_not_stub(client):
    # Wrong GR → invalid user details, not 501 stub.
    body = client.post(
        "/api/student/forgot-password",
        data={"school_code": "DEMO", "gr_no": "MISSING", "dob": "2000-01-01"},
    ).json()
    assert body["error"] is True
    assert body.get("details") != "contract-stub"
    assert body["code"] != 501


def test_portal_reads_return_real_or_empty_lists(client):
    _seed_portal_rows()
    token = _login_student(client).json()["token"]
    headers = _auth(token)

    holidays = client.get("/api/holidays", headers=headers).json()
    assert holidays["error"] is False
    assert isinstance(holidays["data"], list)
    assert any(h.get("title") == "Republic Day" for h in holidays["data"])

    gallery = client.get("/api/gallery", headers=headers).json()
    assert gallery["error"] is False
    assert any(g.get("title") == "Campus" for g in gallery["data"])

    timetable = client.get("/api/student/timetable", headers=headers).json()
    assert timetable["error"] is False
    assert isinstance(timetable["data"], list)
    assert any(slot.get("day") == "Monday" for slot in timetable["data"])

    assignments = client.get("/api/student/assignments", headers=headers).json()
    assert assignments["error"] is False
    assert "data" in assignments["data"]
    assert any(a.get("name") == "Worksheet 1" for a in assignments["data"]["data"])

    lessons = client.get("/api/student/lessons", headers=headers).json()
    assert lessons["error"] is False
    assert isinstance(lessons["data"], list)

    class_subjects = client.get("/api/student/class-subjects", headers=headers).json()
    assert class_subjects["error"] is False
    # Student app contract: electives only, grouped. Core subjects come from /student/subjects.
    [group] = class_subjects["data"]["elective_subject_group"]
    assert [s["name"] for s in group["subjects"]] == ["Music"]
    assert group["total_selectable_subjects"] == 1

    sliders = client.get("/api/student/sliders", headers=headers).json()
    assert sliders["error"] is False
    assert any(s.get("title") == "Welcome" for s in sliders["data"])

    marks = client.get("/api/student/exam-marks", headers=headers).json()
    assert marks["error"] is False
    assert "data" in marks["data"]


def test_parent_child_scoped_apis_and_isolation(client):
    _seed_portal_rows()
    parent = _login_parent(client).json()
    token = parent["token"]
    child_id = parent["data"]["children"][0]["id"]
    headers = _auth(token)

    ok_tt = client.get(
        f"/api/parent/timetable?child_id={child_id}", headers=headers
    ).json()
    assert ok_tt["error"] is False

    denied = client.get("/api/parent/timetable?child_id=999999", headers=headers).json()
    assert denied["error"] is True

    profile = client.get(
        f"/api/parent/get-child-profile-data?child_id={child_id}", headers=headers
    ).json()
    assert profile["error"] is False
    assert profile["data"]["admission_no"] == "GR001"

    teachers = client.get(f"/api/teachers?child_id={child_id}", headers=headers).json()
    assert teachers["error"] is False
    assert isinstance(teachers["data"], list)

    # Student token cannot call parent-only route successfully as guardian.
    student_token = _login_student(client).json()["token"]
    student_headers = _auth(student_token)
    unauth = client.get(
        f"/api/parent/assignments?child_id={child_id}", headers=student_headers
    ).json()
    assert unauth["error"] is True


def test_leave_settings_authenticated(client):
    _seed_portal_rows()
    token = _login_student(client).json()["token"]
    body = client.get("/api/leave-settings", headers=_auth(token)).json()
    assert body["error"] is False
    # Shape read by both apps: a one-item list plus the holiday calendar.
    db = session_factory()()
    try:
        school_id = _school(db).id
    finally:
        db.close()
    [settings] = body["data"]["leave_settings"]
    assert settings["school_id"] == school_id
    assert [h["title"] for h in body["data"]["public_holidays"]] == ["Republic Day"]
