"""Integration: teacher/staff Flutter adapters against seeded DEMO school."""

from __future__ import annotations

from sqlalchemy import select

from app.core.database import session_factory
from app.core.security import utcnow
from app.models.tables import Staff, User


def _login_teacher(client):
    return client.post(
        "/api/teacher/login",
        data={"school_code": "DEMO", "email": "teacher@school.test", "password": "secret"},
    )


def _auth(token: str, code: str = "DEMO") -> dict:
    return {"Authorization": f"Bearer {token}", "school-code": code}


def _ensure_staff_row():
    db = session_factory()()
    try:
        teacher = db.scalar(select(User).where(User.email == "teacher@school.test"))
        assert teacher is not None
        staff = db.scalar(
            select(Staff).where(Staff.user_id == teacher.id, Staff.school_id == teacher.school_id)
        )
        if staff is None:
            db.add(
                Staff(
                    user_id=teacher.id,
                    school_id=teacher.school_id,
                    employment_status="active",
                    salary=0,
                    created_at=utcnow(),
                    updated_at=utcnow(),
                )
            )
            db.commit()
    finally:
        db.close()


def test_teacher_subjects_and_timetable_auth(client):
    _ensure_staff_row()
    login = _login_teacher(client)
    assert login.status_code == 200, login.text
    body = login.json()
    assert body.get("error") is False, body
    token = body.get("token")
    assert token, body
    h = _auth(token)

    subjects = client.get("/api/teacher/subjects", headers=h)
    assert subjects.status_code == 200
    assert subjects.json().get("details") != "contract-stub"
    assert subjects.json().get("error") is False

    timetable = client.get("/api/teacher/teacher_timetable", headers=h)
    assert timetable.status_code == 200
    assert timetable.json().get("details") != "contract-stub"

    lessons = client.get(
        "/api/teacher/get-lesson",
        params={"class_section_id": 1, "class_subject_id": 1},
        headers=h,
    )
    assert lessons.status_code == 200
    assert lessons.json().get("details") != "contract-stub"

    payroll = client.get("/api/staff/my-payroll", headers=h)
    assert payroll.status_code == 200
    assert payroll.json().get("details") != "contract-stub"

    profile = client.post("/api/update-profile", data={"first_name": "Tara"}, headers=h)
    assert profile.status_code == 200
    assert profile.json().get("details") != "contract-stub"
    assert profile.json().get("error") is False


def test_teacher_endpoint_rejects_missing_auth(client):
    resp = client.get("/api/teacher/subjects", headers={"school-code": "DEMO"})
    assert resp.status_code == 200
    assert resp.json().get("error") is True


def test_teacher_endpoint_rejects_invalid_school(client):
    _ensure_staff_row()
    login = _login_teacher(client)
    body = login.json()
    token = body.get("token")
    assert token
    resp = client.get(
        "/api/teacher/subjects",
        headers={"Authorization": f"Bearer {token}", "school-code": "NOSUCH"},
    )
    assert resp.status_code == 200
    assert resp.json().get("error") is True


def test_student_cannot_call_teacher_subjects(client):
    login = client.post(
        "/api/student/login",
        data={"school_code": "DEMO", "gr_number": "GR001", "password": "secret"},
    )
    assert login.status_code == 200
    token = login.json().get("token")
    assert token
    resp = client.get(
        "/api/teacher/subjects",
        headers=_auth(token),
    )
    assert resp.status_code == 200
    assert resp.json().get("error") is True
