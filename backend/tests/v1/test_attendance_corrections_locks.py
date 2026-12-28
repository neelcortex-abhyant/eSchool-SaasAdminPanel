"""Attendance filters, corrections, locks and who may mark; plus private absence notices."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.models.tables import Attendance, AuditLog, Notification, User
from app.services.mobile_auth import issue_token
from app.services.mobile_portal import list_notifications
from tests.v1.test_school_admin_homework import (
    ACADEMICS,
    _make_student,
    _school,
    _school_admin,
    _seed,
    _super,
)

URL = f"{ACADEMICS}/attendances"
LOCKS = "/api/v1/school-admin/attendance-locks"
DAY = "2026-06-10"


@pytest.fixture()
def school(v1_client, v1_db):
    sa = _super(v1_client, v1_db, "att-sa@eschool.com")
    school_id = _school(v1_client, sa, "ATT")
    admin = _school_admin(v1_client, sa, school_id, "att-admin@eschool.com")
    ids = _seed(v1_client, admin, email_prefix="att")
    first, first_token = _make_student(v1_db, school_id, ids, email="a1@eschool.com", admission_no="A1")
    second, _ = _make_student(
        v1_db, school_id, ids, email="a2@eschool.com", admission_no="A2", roll_number=2
    )
    return {
        "sa": sa, "id": school_id, "admin": admin, "ids": ids,
        "first": first, "second": second, "student_token": first_token,
    }


def _mark(client, s, student, kind, day=DAY):
    return client.post(
        URL,
        headers=s["admin"],
        json={
            "student_id": student.id,
            "class_section_id": s["ids"]["class_section_id"],
            "session_year_id": s["ids"]["session_year_id"],
            "date": day,
            "type": kind,
        },
    )


def _submit(client, s, teacher_user_id, v1_db, records, day=DAY):
    token = issue_token(v1_db, v1_db.get(User, teacher_user_id))
    return client.post(
        "/api/teacher/submit-attendance",
        headers={"Authorization": f"Bearer {token}", "school-code": "ATT"},
        json={"class_section_id": s["ids"]["class_section_id"], "date": day, "attendance": records},
    ).json()


def test_list_filters_and_fields(v1_client, school):
    s = school
    assert _mark(v1_client, s, s["first"], 1).status_code == 201
    assert _mark(v1_client, s, s["second"], 2).status_code == 201
    assert _mark(v1_client, s, s["first"], 0, "2026-06-11").status_code == 201

    def total(**params):
        res = v1_client.get(URL, headers=s["admin"], params=params)
        assert res.status_code == 200, res.text
        return res.json()["total"]

    assert total() == 3
    assert total(student_id=s["first"].id) == 2
    assert total(from_date="2026-06-11", to_date="2026-06-11") == 1
    assert total(class_section_id=s["ids"]["class_section_id"]) == 3
    assert total(class_section_id=999999) == 0
    assert total(class_id=s["ids"]["class_id"]) == 3
    assert total(session_year_id=999999) == 0
    row = v1_client.get(URL, headers=s["admin"], params={"student_id": s["second"].id}).json()["items"][0]
    assert (row["admission_no"], row["status"], row["type"]) == ("A2", "late", 2)
    assert row["class_section_id"] == s["ids"]["class_section_id"]
    bad = v1_client.get(URL, headers=s["admin"], params={"from_date": "2026-06-12", "to_date": "2026-06-01"})
    assert bad.status_code == 422


def test_correction_changes_status_only_and_is_audited(v1_client, v1_db, school):
    s = school
    row_id = _mark(v1_client, s, s["first"], 1).json()["id"]
    fixed = v1_client.patch(f"{URL}/{row_id}", headers=s["admin"], json={"type": 0, "remark": "Sick"})
    assert fixed.status_code == 200, fixed.text
    assert (fixed.json()["type"], fixed.json()["remark"]) == (0, "Sick")
    assert v1_db.scalar(select(Attendance.type).where(Attendance.id == row_id)) == 0
    audit = v1_db.scalar(select(AuditLog).where(AuditLog.action == "attendance.correct"))
    assert json.loads(audit.metadata_json)["before"]["type"] == 1

    for body in ({}, {"type": 7}, {"type": None}, {"student_id": s["second"].id}, {"date": "2026-06-20"}):
        res = v1_client.patch(f"{URL}/{row_id}", headers=s["admin"], json=body)
        assert res.status_code == 422, (body, res.text)

    other_id = _school(v1_client, s["sa"], "OTH")
    other = _school_admin(v1_client, s["sa"], other_id, "oth-admin@eschool.com")
    foreign = v1_client.patch(f"{URL}/{row_id}", headers=other, json={"type": 1})
    assert foreign.status_code in (403, 404)
    assert v1_client.get(URL, headers=other).json()["total"] == 0


def test_lock_blocks_every_way_of_marking_until_unlocked(v1_client, v1_db, school):
    s = school
    row_id = _mark(v1_client, s, s["first"], 1).json()["id"]
    body = {"class_section_id": s["ids"]["class_section_id"], "date": DAY, "reason": "Month closed"}
    locked = v1_client.post(LOCKS, headers=s["admin"], json=body)
    assert locked.status_code == 201, locked.text
    lock = locked.json()
    assert lock["locked"] is True and lock["session_year_id"] == s["ids"]["session_year_id"]
    # Locking twice returns the same lock.
    assert v1_client.post(LOCKS, headers=s["admin"], json=body).json()["id"] == lock["id"]
    listed = v1_client.get(LOCKS, headers=s["admin"], params={"class_section_id": body["class_section_id"]})
    assert [item["id"] for item in listed.json()["items"]] == [lock["id"]]

    assert _mark(v1_client, s, s["second"], 1).status_code == 409
    assert v1_client.patch(f"{URL}/{row_id}", headers=s["admin"], json={"type": 0}).status_code == 409
    teacher = s["ids"]["teacher_user_id"]
    denied = _submit(v1_client, s, teacher, v1_db, [{"student_id": s["second"].id, "type": 1}])
    assert denied["error"] is True and "locked" in denied["message"]
    # Another day stays open.
    assert _mark(v1_client, s, s["second"], 1, "2026-06-11").status_code == 201

    other_id = _school(v1_client, s["sa"], "OTL")
    other = _school_admin(v1_client, s["sa"], other_id, "otl-admin@eschool.com")
    assert v1_client.delete(f"{LOCKS}/{lock['id']}", headers=other).status_code in (403, 404)
    assert v1_client.post(LOCKS, headers=other, json=body).status_code in (404, 422)

    opened = v1_client.delete(f"{LOCKS}/{lock['id']}", headers=s["admin"])
    assert opened.status_code == 200 and opened.json()["locked"] is False
    assert _mark(v1_client, s, s["second"], 1).status_code == 201
    # A new lock can follow an old, opened one.
    assert v1_client.post(LOCKS, headers=s["admin"], json=body).json()["id"] != lock["id"]


def test_only_assigned_teachers_can_submit(v1_client, v1_db, school):
    s = school
    records = [{"student_id": s["first"].id, "type": 0}]
    stranger = _submit(v1_client, s, s["ids"]["teacher_user_id_2"], v1_db, records)
    assert stranger["error"] is True
    assert v1_db.query(Attendance).count() == 0
    assigned = _submit(v1_client, s, s["ids"]["teacher_user_id"], v1_db, records)
    assert assigned["error"] is False, assigned
    v1_db.expire_all()
    assert v1_db.scalar(select(Attendance.type)) == 0


def test_absence_notice_reaches_only_that_childs_guardian(v1_client, v1_db, school):
    s = school
    assert _mark(v1_client, s, s["first"], 0).status_code == 201
    notice = v1_db.scalar(select(Notification))
    assert notice is not None and "Stu A1" in notice.body

    def seen_by(user_id):
        return [n["id"] for n in list_notifications(v1_db, s["id"], user_id)["data"]]

    assert seen_by(s["first"].guardian_id) == [notice.id]
    for user_id in (s["second"].guardian_id, s["second"].user_id, s["ids"]["teacher_user_id"]):
        assert seen_by(user_id) == []


def test_late_counts_as_present_on_the_dashboard(v1_db, school, v1_client):
    from datetime import date

    s = school
    today = date.today().isoformat()
    assert _mark(v1_client, s, s["first"], 2, today).status_code == 201
    assert _mark(v1_client, s, s["second"], 0, today).status_code == 201
    from app.services.v1.school_academics import summary

    assert summary(v1_db, s["id"])["attendance_today"] == {"present": 1, "absent": 1, "late": 1}
