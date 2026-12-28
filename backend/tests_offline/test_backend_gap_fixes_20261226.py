"""Regression tests for the December 2026 gap audit that need no PostgreSQL."""

from __future__ import annotations

import json
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.core import rate_limit
from app.core.config import get_settings
from app.main import app, unhandled_exception_handler
from app.models.tables import (
    AuditLog,
    FeeAssignment,
    Leave,
    Medium,
    Notification,
    OfflineExamResult,
    SchoolClass,
    Student,
    StudentGuardian,
)
from app.services.mobile_portal import list_notifications
from app.services.v1 import audit_service, notification_delivery as notif
from app.services.v1 import school_academic_mgmt as mgmt
from app.services.v1 import school_academics as academics
from app.services.v1 import school_offline_exams as exams
from tests_offline.test_mobile_staff_gaps import _school, _staff, _user, db  # noqa: F401

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


def _student(db, school, email, guardian, section=1):  # noqa: F811
    user = _user(db, school, email, "Student")
    row = Student(
        user_id=user.id, class_section_id=section, admission_no=email, roll_number=1,
        admission_date=date(2026, 4, 1), school_id=school.id, branch_id=school.main_branch_id,
        guardian_id=guardian.id, session_year_id=1, enrollment_status="active",
    )
    db.add(row)
    db.commit()
    return row


def _seen(db, school, user_id):  # noqa: F811
    return [n["title"] for n in list_notifications(db, school.id, user_id)["data"]]


def test_group_notifications_reach_only_that_group(db):  # noqa: F811
    school = _school(db, "ONE", "one@example.test")
    admin = _user(db, school, "admin@example.test", "School Admin")
    teacher = _user(db, school, "t@example.test", "Teacher")
    driver = _user(db, school, "d@example.test", "Driver")
    _staff(db, school, driver)
    parent = _user(db, school, "p@example.test", "Guardian")
    student = _student(db, school, "s@example.test", parent)
    for title, audience in (("All", ["all"]), ("Par", ["parents"]), ("Stu", ["students"]), ("Tea", ["teachers"]), ("Sta", ["staff"])):
        mgmt.create_notification(db, school.id, {"title": title, "audience": audience}, created_by=str(admin.id))
    assert _seen(db, school, parent.id) == ["Par", "All"]
    assert _seen(db, school, student.user_id) == ["Stu", "All"]
    assert _seen(db, school, teacher.id) == ["Sta", "Tea", "All"]
    assert _seen(db, school, driver.id) == ["Sta", "All"]


def test_private_notices_reach_only_the_people_concerned(db):  # noqa: F811
    school = _school(db, "ONE", "one@example.test")
    parent = _user(db, school, "p@example.test", "Guardian")
    linked = _user(db, school, "p2@example.test", "Guardian")
    stranger = _user(db, school, "p3@example.test", "Guardian")
    teacher = _user(db, school, "t@example.test", "Teacher")
    student = _student(db, school, "s@example.test", parent)
    other = _student(db, school, "o@example.test", stranger, section=2)
    db.add(StudentGuardian(
        school_id=school.id, branch_id=school.main_branch_id, student_id=student.id,
        guardian_user_id=linked.id, relationship_type="Father", is_primary=False,
    ) if hasattr(StudentGuardian, "branch_id") else StudentGuardian(
        school_id=school.id, student_id=student.id, guardian_user_id=linked.id,
        relationship_type="Father", is_primary=False,
    ))
    db.commit()
    notif.enqueue_fee_reminder(db, school.id, assignment_id=5, student_id=student.id, amount=1200)
    notif.enqueue_student_absence(db, school.id, attendance_id=7, student_id=student.id, attendance_date=date(2026, 6, 1))
    assert len(_seen(db, school, parent.id)) == 2
    assert len(_seen(db, school, linked.id)) == 2
    assert len(_seen(db, school, student.user_id)) == 1  # the fee, not the absence notice
    for user_id in (stranger.id, other.user_id, teacher.id):
        assert _seen(db, school, user_id) == []

    leave = Leave(
        user_id=teacher.id, school_id=school.id, branch_id=school.main_branch_id, reason="Medical",
        from_date=date(2026, 6, 1), to_date=date(2026, 6, 1), status=1, session_year_id=1,
    )
    db.add(leave)
    db.commit()
    notif.enqueue_leave_decision(db, school.id, leave, decision="approved")
    colleague = _user(db, school, "t2@example.test", "Teacher")
    assert len(_seen(db, school, teacher.id)) == 1
    assert _seen(db, school, colleague.id) == []


def test_old_role_wide_private_rows_stay_hidden(db):  # noqa: F811
    school = _school(db, "ONE", "one@example.test")
    parent = _user(db, school, "p@example.test", "Guardian")
    _student(db, school, "s@example.test", parent)
    db.add(Notification(
        title="Fee reminder", body="Outstanding 500", status=1, school_id=school.id,
        audience_json='["parents", "students"]', created_by="event:fee_reminder", created_at=datetime(2026, 1, 1),
    ))
    db.commit()
    assert _seen(db, school, parent.id) == []


def test_targeting_nobody_reaches_nobody():
    audience = notif.targeted_audience([])
    assert not notif._audience_includes(json.loads(json.dumps(audience)), 1, {"students", "staff"})


def test_admin_can_address_users_and_classes(db):  # noqa: F811
    school = _school(db, "ONE", "one@example.test")
    foreign = _user(db, _school(db, "TWO", "two@example.test"), "x@example.test", "Teacher")
    teacher = _user(db, school, "t@example.test", "Teacher")
    parent = _user(db, school, "p@example.test", "Guardian")
    _student(db, school, "s@example.test", parent)
    sent = mgmt.create_notification(db, school.id, {"title": "Duty", "user_ids": [teacher.id]})
    assert sent["audience"] == ["users"]
    assert _seen(db, school, teacher.id) == ["Duty"] and _seen(db, school, parent.id) == []
    with pytest.raises(academics.AcademicError):
        mgmt.create_notification(db, school.id, {"title": "No", "user_ids": [foreign.id]})
    with pytest.raises(academics.AcademicError):
        mgmt.create_notification(db, school.id, {"title": "No", "class_section_ids": [999]})


def test_fee_reminders_go_past_the_first_page(db, monkeypatch):  # noqa: F811
    rows = [{"assignment_id": n, "student_id": n, "balance": 10} for n in range(1, 121)]
    monkeypatch.setattr(mgmt, "_outstanding_assignments", lambda *_a: (rows, {}))
    done: set[int] = set()

    def enqueue(_db, _school_id, *, assignment_id, **_kw):
        replay = assignment_id in done
        done.add(assignment_id)
        return {"idempotent_replay": replay}

    monkeypatch.setattr(notif, "enqueue_fee_reminder", enqueue)
    assert mgmt.send_fee_reminders(db, 1, limit=100)["queued"] == 100
    assert mgmt.send_fee_reminders(db, 1, limit=100) == {"queued": 20, "skipped_duplicate": 100, "considered": 120}
    assert FeeAssignment is not None


def test_medium_in_use_cannot_be_deleted(db):  # noqa: F811
    school = _school(db, "ONE", "one@example.test")
    medium = Medium(name="English", school_id=school.id)
    db.add(medium)
    db.commit()
    academics.assert_academic_delete_allowed(db, school.id, "mediums", medium.id)
    db.add(SchoolClass(name="1", medium_id=medium.id, school_id=school.id))
    db.commit()
    with pytest.raises(academics.AcademicError) as exc:
        academics.assert_academic_delete_allowed(db, school.id, "mediums", medium.id)
    assert exc.value.status_code == 409


@pytest.mark.parametrize(
    ("statuses", "passed", "expected"),
    [
        (["present", "present"], 1, "pass"),
        (["present", "absent"], 0, "fail"),
        (["absent", "absent"], 0, "absent"),
        (["withheld", "withheld"], 0, "withheld"),
        (["present", "withheld"], 1, "pass"),
    ],
)
def test_result_status(statuses, passed, expected):
    row = OfflineExamResult(passed=passed, subjects_json=json.dumps([{"status": s} for s in statuses]))
    assert exams._result_status(row) == expected


def test_teachers_report_counts_teachers(db):  # noqa: F811
    school = _school(db, "ONE", "one@example.test")
    _staff(db, school, _user(db, school, "t@example.test", "Teacher"))
    _staff(db, school, _user(db, school, "d@example.test", "Driver"))
    report = mgmt.report_teachers(db, school.id)
    assert (report["total_staff"], report["total_teachers"]) == (2, 1)


def test_audit_row_can_join_the_callers_transaction(db):  # noqa: F811
    audit_service.record_audit(db, actor=None, action="x", entity_type="y", commit=False)
    db.rollback()
    assert db.query(AuditLog).count() == 0
    audit_service.record_audit(db, actor=None, action="x", entity_type="y")
    db.rollback()
    assert db.query(AuditLog).count() == 1


@pytest.mark.anyio
async def test_database_errors_do_not_leak_values():
    from starlette.requests import Request

    request = Request({"type": "http", "method": "GET", "path": "/x", "headers": [], "query_string": b""})
    secret = SQLAlchemyError("INSERT INTO users ... {'password': '$2b$hash'}")
    body = json.loads((await unhandled_exception_handler(request, secret)).body)
    assert "$2b$hash" not in json.dumps(body) and body["type"] == "SQLAlchemyError"


@pytest.fixture()
def anyio_backend():
    return "asyncio"


@pytest.fixture()
def logo_client(monkeypatch, tmp_path):
    rate_limit.reset_limits()
    monkeypatch.setenv("DOCUMENT_STORAGE_BACKEND", "local")
    monkeypatch.setenv("DOCUMENT_STORAGE_PATH", str(tmp_path / "docs"))
    get_settings.cache_clear()
    yield TestClient(app)
    rate_limit.reset_limits()
    get_settings.cache_clear()


def test_logo_upload_and_serve(logo_client):
    sent = logo_client.post("/api/school-logos", files={"file": ("logo.svg", PNG, "image/svg+xml")})
    assert sent.status_code == 201, sent.text
    path = sent.json()["logo"]
    assert path.startswith("/api/school-logos/") and path.endswith(".png")
    got = logo_client.get(path)
    assert got.content == PNG and got.headers["content-type"] == "image/png"
    assert got.headers["x-content-type-options"] == "nosniff"
    svg = {"file": ("logo.png", b"<svg onload='x'/>", "image/png")}
    assert logo_client.post("/api/school-logos", files=svg).status_code == 422
    big = {"file": ("logo.png", PNG + b"0" * (2 * 1024 * 1024), "image/png")}
    assert logo_client.post("/api/school-logos", files=big).status_code == 422
    for name in ("nope.png", "..%2F1%2F2%2Fa.pdf", "0" * 36 + ".png"):
        assert logo_client.get(f"/api/school-logos/{name}").status_code == 404


def test_logo_upload_is_rate_limited_and_needs_storage(logo_client, monkeypatch):
    monkeypatch.setenv("DOCUMENT_STORAGE_BACKEND", "none")
    get_settings.cache_clear()
    codes = [
        logo_client.post("/api/school-logos", files={"file": ("l.png", PNG, "image/png")}).status_code
        for _ in range(21)
    ]
    assert codes[0] == 503 and codes[-1] == 429


def test_staff_app_admin_actions_need_the_school_admin_role(db):  # noqa: F811
    from app.services import mobile_teacher_staff_compat as compat

    school = _school(db, "ONE", "one@example.test")
    admin = _user(db, school, "a@example.test", "School Admin")
    driver = _user(db, school, "d@example.test", "Driver")
    teacher = _user(db, school, "t@example.test", "Teacher")
    for user in (admin, driver, teacher):
        _staff(db, school, user)

    def denied(result):
        return result["error"] is True

    for user, expected in ((driver, True), (teacher, True), (admin, False)):
        assert denied(compat.payroll_staff_list(db, school, user, month=6, year=2026)) is expected
        assert denied(compat.staff_fees_paid_list(db, school, user)) is expected
        assert denied(compat.staff_attendance_list(db, school, user, date_str="2026-06-01")) is expected
        body = {"date": "2026-06-01", "attendance_data": []}
        assert denied(compat.staff_attendance_store(db, school, user, body)) is expected
    assert denied(compat.staff_student_leaves(db, school, driver))
    assert denied(compat.staff_update_student_leave_status(db, school, driver, {"leave_id": 1, "status": 1}))
    assert not denied(compat.staff_student_leaves(db, school, teacher))


def test_staff_tasks_stay_with_their_assignee(db):  # noqa: F811
    from app.services import mobile_teacher_staff_compat as compat

    school = _school(db, "ONE", "one@example.test")
    admin = _user(db, school, "a@example.test", "School Admin")
    driver = _user(db, school, "d@example.test", "Driver")
    teacher = _user(db, school, "t@example.test", "Teacher")
    for user in (admin, driver, teacher):
        _staff(db, school, user)
    made = compat.create_task(db, school, admin, {"title": "Fuel", "user_id": driver.id})
    task_id = made["data"]["id"]
    assert compat.create_task(db, school, driver, {"title": "X", "user_id": teacher.id})["error"] is True

    def titles(user):
        return [task["title"] for task in compat.list_tasks(db, school, user)["data"]["data"]]

    assert titles(admin) == titles(driver) == ["Fuel"] and titles(teacher) == []
    assert compat.update_task(db, school, teacher, {"task_id": task_id, "status": "done"})["error"] is True
    assert compat.update_task(db, school, driver, {"task_id": task_id, "title": "Hack"})["error"] is True
    done = compat.task_status(db, school, driver, {"task_id": task_id, "status": "done"})
    assert done["error"] is False and done["data"]["status"] == "done"
    assert compat.delete_task(db, school, driver, {"task_id": task_id})["error"] is True
    assert compat.delete_task(db, school, admin, {"task_id": task_id})["error"] is False


def test_staff_attendance_history_is_personal(db):  # noqa: F811
    from app.models.tables import StaffAttendanceRecord
    from app.services import mobile_teacher_staff_compat as compat

    school = _school(db, "ONE", "one@example.test")
    first = _user(db, school, "a@example.test", "Driver")
    rows = [_staff(db, school, user) for user in (first, _user(db, school, "b@example.test", "Driver"))]
    for staff in rows:
        for day in (date(2026, 5, 4), date(2026, 6, 4)):
            db.add(StaffAttendanceRecord(
                school_id=school.id, branch_id=school.main_branch_id, staff_id=staff.id,
                attendance_date=day, status="present",
            ))
    db.commit()
    assert compat.my_staff_attendance(db, school, first)["total"] == 2
    june = compat.my_staff_attendance(db, school, first, month="6", year="2026")
    assert [row["staff_id"] for row in june["rows"]] == [rows[0].id]


def _class_section(db, school):  # noqa: F811
    from app.models.tables import ClassSection, Section, SessionYear

    klass = SchoolClass(name="1", medium_id=1, school_id=school.id)
    section = Section(name="A", school_id=school.id)
    session = SessionYear(
        name="2026-27", default=1, start_date=date(2026, 4, 1), end_date=date(2027, 3, 31), school_id=school.id,
    )
    db.add_all([klass, section, session])
    db.commit()
    link = ClassSection(
        class_id=klass.id, section_id=section.id, medium_id=1, school_id=school.id, branch_id=school.main_branch_id,
    )
    db.add(link)
    db.commit()
    return link, session


def test_imported_sibling_is_visible_to_a_parent_with_a_linked_child(db):  # noqa: F811
    from app.services.mobile_portal import guardian_children

    school = _school(db, "ONE", "one@example.test")
    link, session = _class_section(db, school)
    parent = _user(db, school, "p@example.test", "Teacher")
    row = {
        "last_name": "Rao", "class_section_id": link.id, "session_year_id": session.id,
        "guardian_id": parent.id, "admission_date": "2026-04-01",
    }
    for number in (1, 2):
        mgmt.bulk_import_students(
            db, school.id,
            [{**row, "first_name": f"C{number}", "email": f"c{number}@example.test", "admission_no": f"A{number}"}],
            branch_id=school.main_branch_id,
        )
    assert db.query(StudentGuardian).filter_by(guardian_user_id=parent.id).count() == 2
    assert len(guardian_children(db, parent, school.id)) == 2


def test_subject_and_session_in_use_cannot_be_deleted(db):  # noqa: F811
    from app.models.tables import Exam, Subject, TeacherAssignment

    school = _school(db, "ONE", "one@example.test")
    link, session = _class_section(db, school)
    teacher = _user(db, school, "t@example.test", "Teacher")
    staff = _staff(db, school, teacher)
    subject = Subject(name="Math", type="Theory", medium_id=1, school_id=school.id)
    db.add(subject)
    db.commit()
    for resource, row_id in (("subjects", subject.id), ("sessions", session.id)):
        academics.assert_academic_delete_allowed(db, school.id, resource, row_id)
    db.add(TeacherAssignment(
        school_id=school.id, branch_id=school.main_branch_id, staff_id=staff.id, teacher_user_id=teacher.id,
        subject_id=subject.id, class_section_id=link.id, session_year_id=None,
    ))
    db.add(Exam(
        name="Term 1", class_id=link.class_id, session_year_id=session.id, publish=0,
        school_id=school.id, branch_id=school.main_branch_id,
    ))
    db.commit()
    for resource, row_id in (("subjects", subject.id), ("sessions", session.id)):
        with pytest.raises(academics.AcademicError) as exc:
            academics.assert_academic_delete_allowed(db, school.id, resource, row_id)
        assert exc.value.status_code == 409


def test_student_website_sliders_and_class_teachers(db):  # noqa: F811
    from app.api import deps
    from app.models.tables import SchoolSlider, Subject, TeacherAssignment

    school = _school(db, "ONE", "one@example.test")
    link, session = _class_section(db, school)
    parent = _user(db, school, "p@example.test", "Guardian")
    student = _student(db, school, "s@example.test", parent, section=link.id)
    student.session_year_id = session.id
    teacher = _user(db, school, "t@example.test", "Teacher")
    staff = _staff(db, school, teacher)
    for name in ("Math", "Art"):
        subject = Subject(name=name, type="Theory", medium_id=1, school_id=school.id)
        db.add(subject)
        db.commit()
        db.add(TeacherAssignment(
            school_id=school.id, branch_id=school.main_branch_id, staff_id=staff.id, teacher_user_id=teacher.id,
            subject_id=subject.id, class_section_id=link.id,
        ))
    db.add(SchoolSlider(school_id=school.id, title="Welcome", image_url="https://x.test/a.png", status=1, sort_order=0))
    db.commit()
    from app.models.tables import User

    app.dependency_overrides[deps.require_student_user] = lambda: (db, db.get(User, student.user_id), school)
    try:
        client = TestClient(app)
        sliders = client.get("/api/student/web-sliders").json()
        teachers = client.post("/api/class-section/teachers", data={"class_section_id": "999"}).json()
    finally:
        app.dependency_overrides.pop(deps.require_student_user, None)
    assert [row["image"] for row in sliders["data"]] == ["https://x.test/a.png"]
    # Always the student's own class, whatever id is sent.
    assert [row["id"] for row in teachers["data"]] == [teacher.id]
    assert len(teachers["data"][0]["subject_teachers"]) == 2
