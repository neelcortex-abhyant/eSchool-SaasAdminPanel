from datetime import date
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from app.api.deps import central_db
from app.core.security import hash_password
from app.main import app
from app.models.tables import Leave, LeaveAttachment, SessionYear, Student
from app.services import mobile_flutter_compat as flutter
from app.services.v1 import leave_attachments as attachments
from app.services.v1 import school_academics as academics
from tests_offline import test_mobile_staff_gaps as fx

PDF = b"%PDF-1.4\nmedical note\n%%EOF"


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    yield from fx._reset_settings.__wrapped__(monkeypatch)


@pytest.fixture()
def db():
    yield from fx.db.__wrapped__()


@pytest.fixture()
def setup(db):
    school = fx._school(db, "LEAVE", "leave@example.test")
    school.installed = 1
    db.add(SessionYear(name="2027", default=1, start_date=date(2027, 1, 1),
                       end_date=date(2027, 12, 31), school_id=school.id))
    db.commit()
    user = fx._user(db, school, "teacher-leave@example.test", "Teacher")
    user.password = hash_password("Probe-Pass-1")
    db.commit()
    app.dependency_overrides[central_db] = lambda: db
    client = TestClient(app)
    login = client.post("/api/teacher/login", data={
        "school_code": "LEAVE", "email": user.email, "password": "Probe-Pass-1"
    }).json()
    headers = {"Authorization": f"Bearer {login['token']}", "school-code": "LEAVE"}
    try:
        yield client, headers, school, user
    finally:
        app.dependency_overrides.pop(central_db, None)


def test_staff_mobile_leave_saves_and_links_attachments(db, setup):
    client, headers, school, user = setup
    response = client.post(
        "/api/leaves",
        headers=headers,
        data={
            "reason": "Fever",
            "leave_details[0][date]": "2027-01-04",
            "leave_details[0][type]": "Full",
            "leave_details[1][date]": "2027-01-05",
            "leave_details[1][type]": "Full",
            "leave_details[2][date]": "2027-01-08",
            "leave_details[2][type]": "First Half",
        },
        files=[("files[]", ("medical.pdf", PDF, "application/pdf"))],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["error"] is False, body

    rows = db.query(Leave).order_by(Leave.id).all()
    assert [(r.from_date, r.to_date) for r in rows] == [
        (date(2027, 1, 4), date(2027, 1, 5)),
        (date(2027, 1, 8), date(2027, 1, 8)),
    ]
    assert rows[1].reason == "Fever (First Half)"
    admin = academics._leave_dict(db, school.id, rows[0])
    assert admin["document_title"] == "medical.pdf"
    assert len(admin["documents"]) == 1

    url = urlsplit(body["data"]["file"][0]["file_url"])
    downloaded = client.get(f"{url.path}?{url.query}")
    assert downloaded.status_code == 200
    assert downloaded.content == PDF
    assert client.get("/api/leave-attachment?token=invalid").json()["error"] is True

    attachment_id = admin["documents"][0]["id"]
    with pytest.raises(academics.AcademicError):
        attachments.get_attachment(db, school.id + 100, rows[0].id, attachment_id)
    unauthenticated = client.get(admin["document_url"])
    assert unauthenticated.status_code in (401, 403)

    academics.update_leave(db, school.id, rows[0].id, {}, attachments=[])
    assert academics._leave_dict(db, school.id, rows[0])["documents"] == []

    second_id = rows[1].id
    academics.soft_delete(db, Leave, school.id, second_id)
    assert db.query(LeaveAttachment).filter(LeaveAttachment.leave_id == second_id).count() == 0


def test_invalid_staff_attachment_does_not_create_leave(db, setup):
    client, headers, school, user = setup
    response = client.post(
        "/api/leaves",
        headers=headers,
        data={"reason": "Fever", "from_date": "2027-01-04", "to_date": "2027-01-04"},
        files=[("files[]", ("bad.pdf", b"<html>bad</html>", "application/pdf"))],
    )
    assert response.json()["error"] is True
    assert db.query(Leave).count() == 0
    assert db.query(LeaveAttachment).count() == 0

    with pytest.raises(academics.AcademicError):
        attachments.validate_files([("large.pdf", b"%PDF" + b"x" * attachments.MAX_FILE_BYTES)])


def test_student_leave_attachment_is_returned_to_mobile(db, setup):
    client, headers, school, user = setup
    student_user = fx._user(db, school, "student-leave@example.test", "Student")
    session = db.query(SessionYear).filter(SessionYear.school_id == school.id).first()
    student = Student(
        user_id=student_user.id,
        class_section_id=1,
        admission_no="A1",
        admission_date=date(2027, 1, 1),
        school_id=school.id,
        session_year_id=session.id,
        guardian_id=user.id,
    )
    db.add(student)
    db.commit()
    files = attachments.validate_files([("note.pdf", PDF)])
    result = flutter.apply_student_leave(
        db, school, student_user, student,
        {"from_date": "2027-01-10", "to_date": "2027-01-10", "reason": "Appointment"},
        attachments=files,
    )
    assert result["data"]["file"][0]["file_name"] == "note.pdf"
    listed = flutter.list_student_leaves(db, school, student)
    assert listed["data"][0]["file"][0]["file_name"] == "note.pdf"


def test_all_staff_email_recipients(db, setup):
    from app.services.v1.school_settings_cms import resolve_email_recipients

    _, _, school, user = setup
    fx._staff(db, school, user)
    db.commit()
    recipients = resolve_email_recipients(db, school.id, {"audience": "all_staff"})
    assert [r["email"] for r in recipients] == [user.email]
