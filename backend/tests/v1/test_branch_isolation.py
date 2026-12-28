"""A branch-limited admin works only inside the assigned branch of a multi-branch school."""

from __future__ import annotations

import uuid
from datetime import date, datetime

import pytest
from sqlalchemy import select

from app.models.tables import (
    AttendanceEvent,
    SalaryAssignment,
    School,
    SchoolBranch,
    Staff,
    Student,
    TransportVehicle,
)
from app.models.v1.branch_access import UserBranchAccess
from app.models.v1.user import User as V1User
from tests.v1.test_school_admin_homework import (
    ACADEMICS,
    _auth,
    _make_student,
    _school,
    _school_admin,
    _seed,
    _super,
)
from tests.v1.test_school_admin_teachers_staff import STAFF, _staff_payload

BASE = "/api/v1/school-admin"


@pytest.fixture()
def two_branches(v1_client, v1_db):
    sa = _super(v1_client, v1_db, "br-sa@eschool.com")
    school_id = _school(v1_client, sa, "BRN")
    owner = _school_admin(v1_client, sa, school_id, "br-owner@eschool.com")
    ids = _seed(v1_client, owner, email_prefix="br")
    student, _ = _make_student(v1_db, school_id, ids, email="b1@eschool.com", admission_no="B1")
    main = v1_db.scalar(select(SchoolBranch).where(SchoolBranch.school_id == school_id))
    school = v1_db.get(School, school_id)
    school.branch_creation_enabled = True
    school.max_branches = 3
    v1_db.commit()
    created = v1_client.post(f"{BASE}/branches", headers=owner, json={"name": "North", "code": "NORTH"})
    assert created.status_code == 201, created.text
    north = created.json()["id"]

    def limited(role: str, email: str, branch_id: int):
        res = v1_client.post(
            f"/api/v1/super-admin/schools/{school_id}/admins",
            headers=sa,
            json={"email": email, "password": "adminpass1", "first_name": "L", "last_name": "A", "roles": [role]},
        )
        assert res.status_code == 201, res.text
        user = v1_db.scalar(select(V1User).where(V1User.email == email))
        v1_db.add(UserBranchAccess(user_id=uuid.UUID(str(user.id)), branch_id=branch_id))
        v1_db.commit()
        login = v1_client.post("/api/v1/auth/login", json={"email": email, "password": "adminpass1"})
        return _auth(login.json()["access_token"])

    return {
        "school_id": school_id, "owner": owner, "ids": ids, "student": student,
        "main": main.id, "north": north, "limited": limited,
    }


def test_limited_admin_cannot_see_or_change_another_branch(v1_client, v1_db, two_branches):
    b = two_branches
    north = b["limited"]("academic_admin", "north@eschool.com", b["north"])
    main = b["limited"]("academic_admin", "main@eschool.com", b["main"])
    student_id = b["student"].id
    attendance = {
        "student_id": student_id,
        "class_section_id": b["ids"]["class_section_id"],
        "session_year_id": b["ids"]["session_year_id"],
        "date": "2026-06-10",
        "type": 1,
    }
    made = v1_client.post(f"{ACADEMICS}/attendances", headers=main, json=attendance)
    assert made.status_code == 201, made.text
    url = f"{ACADEMICS}/attendances"
    assert v1_client.get(url, headers=main).json()["total"] == 1
    assert v1_client.get(url, headers=north).json()["total"] == 0
    assert v1_client.get(url, headers=b["owner"]).json()["total"] == 1
    assert v1_client.patch(f"{url}/{made.json()['id']}", headers=north, json={"type": 0}).status_code in (403, 404)

    assert v1_client.get(f"{ACADEMICS}/students", headers=north).json()["total"] == 0
    assert v1_client.get(f"{ACADEMICS}/students", headers=main).json()["total"] == 1
    changed = v1_client.patch(f"{ACADEMICS}/students/{student_id}", headers=north, json={"roll_number": 9})
    assert changed.status_code in (403, 404)
    assert v1_client.get(f"{BASE}/students/{student_id}/id-card", headers=north).status_code in (403, 404)
    v1_db.expire_all()
    assert v1_db.get(Student, student_id).roll_number == 1


def test_header_cannot_widen_access(v1_client, two_branches):
    b = two_branches
    north = {**b["limited"]("academic_admin", "n2@eschool.com", b["north"]), "X-Branch-Id": str(b["main"])}
    res = v1_client.get(f"{ACADEMICS}/students", headers=north)
    assert res.status_code == 403 or res.json()["total"] == 0


def test_new_records_take_their_parents_branch(v1_db, two_branches):
    """With two branches, a student's record without a branch used to be refused as ambiguous."""
    b = two_branches
    event = AttendanceEvent(
        school_id=b["school_id"], attendance_id=1, student_id=b["student"].id,
        session_year_id=b["ids"]["session_year_id"], attendance_date=date(2026, 6, 10),
        event_type="absence", status_type=0, created_at=datetime(2026, 6, 10),
    )
    v1_db.add(event)
    v1_db.commit()
    assert event.branch_id == b["main"]


def test_owner_creates_vehicle_in_the_chosen_branch(v1_client, v1_db, two_branches):
    b = two_branches
    body = {"name": "Bus", "registration_no": "KA01"}
    made = v1_client.post(f"{BASE}/vehicles", headers={**b["owner"], "X-Branch-Id": str(b["north"])}, json=body)
    assert made.status_code == 201, made.text
    assert v1_db.get(TransportVehicle, made.json()["id"]).branch_id == b["north"]


def test_staff_added_by_limited_admin_belongs_to_their_branch(v1_client, v1_db, two_branches):
    b = two_branches
    north = b["limited"]("branch_admin", "n3@eschool.com", b["north"])
    made = v1_client.post(
        f"{BASE}/teachers",
        headers=north,
        json={"first_name": "N", "last_name": "T", "email": "nt@eschool.com", "password": "teacherpass1"},
    )
    assert made.status_code == 201, made.text
    staff = v1_db.scalar(select(Staff).where(Staff.user_id == made.json()["id"]))
    assert staff.branch_id == b["north"]


def test_first_salary_assignment_of_a_new_school_creates_its_main_branch(v1_client, v1_db):
    """The branch was created inside a running flush, which answered 500."""
    sa = _super(v1_client, v1_db, "new-sa@eschool.com")
    school_id = _school(v1_client, sa, "NEWS")
    owner = _school_admin(v1_client, sa, school_id, "new-owner@eschool.com")
    clerk = v1_client.post(STAFF, headers=owner, json=_staff_payload("new-s@eschool.com", employee_id="NEW-S1"))
    assert clerk.status_code == 201, clerk.text
    staff_id = v1_db.scalar(select(Staff.id).where(Staff.user_id == clerk.json()["id"]))
    structure = v1_client.post(f"{BASE}/salary-structures", headers=owner, json={"name": "Std", "basic": 1000})
    assert structure.status_code == 201, structure.text
    branches = select(SchoolBranch).where(SchoolBranch.school_id == school_id)
    assert v1_db.scalars(branches).all() == []

    made = v1_client.post(
        f"{BASE}/salary-assignments",
        headers=owner,
        json={"structure_id": structure.json()["id"], "staff_ids": [staff_id], "effective_from": "2026-01-01"},
    )
    assert made.status_code == 201, made.text
    v1_db.rollback()
    main = v1_db.scalars(branches).one()
    assert main.is_default == 1
    assert v1_db.scalar(select(SalaryAssignment.branch_id).where(SalaryAssignment.staff_id == staff_id)) == main.id
