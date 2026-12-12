"""Module 3: Teacher & non-teaching Staff CRUD, RBAC, isolation, deactivation."""

from __future__ import annotations

from fastapi.routing import APIRoute
from sqlalchemy import select

from app.core.security import verify_password
from app.main import app
from app.models.tables import (
    USER_MODEL,
    ModelHasRole,
    PersonalAccessToken,
    Role,
    Staff,
    TeacherAssignment,
    User,
)
from app.models.v1.roles import ROLE_SUPER_ADMIN
from app.models.v1.user import User as V1User
from app.services.mobile_auth import issue_token

TEACHERS = "/api/v1/school-admin/teachers"
STAFF = "/api/v1/school-admin/staff"
PEOPLE = "/api/v1/school-admin/people"
ASSIGNMENTS = "/api/v1/school-admin/teacher-assignments"
ACADEMICS = "/api/v1/school-admin/academics"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _super(client, v1_db, email: str) -> dict[str, str]:
    created = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "secret123", "first_name": "A", "last_name": "B"},
    )
    assert created.status_code == 201, created.text
    user = v1_db.scalar(select(V1User).where(V1User.email == email))
    assert user is not None
    user.role = ROLE_SUPER_ADMIN
    v1_db.commit()
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "secret123"})
    assert login.status_code == 200, login.text
    return _auth(login.json()["access_token"])


def _school_admin(client, sa_headers, school_id: int, email: str) -> dict[str, str]:
    created = client.post(
        f"/api/v1/super-admin/schools/{school_id}/admins",
        headers=sa_headers,
        json={
            "email": email,
            "password": "adminpass1",
            "first_name": "School",
            "last_name": "Admin",
        },
    )
    assert created.status_code == 201, created.text
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "adminpass1"})
    assert login.status_code == 200, login.text
    return _auth(login.json()["access_token"])


def _school(client, sa_headers, code: str) -> int:
    school = client.post(
        "/api/v1/super-admin/schools",
        headers=sa_headers,
        json={"name": f"School {code}", "code": code},
    )
    assert school.status_code == 201, school.text
    return school.json()["id"]


def _teacher_payload(email: str, **extra):
    body = {
        "first_name": "Tea",
        "last_name": "Cher",
        "email": email,
        "password": "teacherpass1",
        "qualification": "M.Ed",
        "employee_id": extra.pop("employee_id", "EMP-T1"),
        "joining_date": "2024-06-01",
        "employment_status": "active",
        "department": "Academics",
        "designation": "Senior Teacher",
        "mobile": "9000000001",
    }
    body.update(extra)
    return body


def _staff_payload(email: str, **extra):
    body = {
        "first_name": "Non",
        "last_name": "Teach",
        "email": email,
        "password": "staffpass12",
        "department": "Accounts",
        "designation": "Clerk",
        "employee_id": extra.pop("employee_id", "EMP-S1"),
        "joining_date": "2023-01-15",
        "employment_status": "active",
    }
    body.update(extra)
    return body


def test_openapi_registers_teacher_staff_people_routes():
    paths = app.openapi()["paths"]
    for path in (
        TEACHERS,
        f"{TEACHERS}/{{teacher_id}}",
        f"{TEACHERS}/{{teacher_id}}/status",
        STAFF,
        f"{STAFF}/{{staff_id}}",
        f"{STAFF}/{{staff_id}}/status",
        PEOPLE,
    ):
        assert path in paths, path
    route_paths = {r.path for r in app.routes if isinstance(r, APIRoute)}
    assert "/api/v1/school-admin/teachers" in route_paths
    assert "/api/v1/school-admin/staff" in route_paths


def test_teacher_crud_filters_pagination_and_usable_password(v1_client, v1_db):
    sa = _super(v1_client, v1_db, "m3-t-sa@eschool.com")
    school_id = _school(v1_client, sa, "M3T1")
    admin = _school_admin(v1_client, sa, school_id, "m3-t-admin@eschool.com")

    missing_pw = v1_client.post(
        TEACHERS,
        headers=admin,
        json={"first_name": "A", "last_name": "B", "email": "nopw@eschool.com"},
    )
    assert missing_pw.status_code == 422

    created = v1_client.post(
        TEACHERS,
        headers=admin,
        json=_teacher_payload("m3-teacher@eschool.com"),
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["email"] == "m3-teacher@eschool.com"
    assert body["role"] == "Teacher"
    assert body["qualification"] == "M.Ed"
    assert body["employee_id"] == "EMP-T1"
    assert body["joining_date"] == "2024-06-01"
    assert body["employment_status"] == "active"
    assert body["department"] == "Academics"
    assert body["designation"] == "Senior Teacher"
    assert body["status"] == 1
    assert "password" not in body
    teacher_id = body["id"]

    user = v1_db.get(User, teacher_id)
    assert user is not None
    assert verify_password("teacherpass1", user.password)
    role = v1_db.scalar(
        select(Role).where(
            Role.name == "Teacher", Role.school_id == school_id, Role.guard_name == "web"
        )
    )
    assert role is not None
    assert (
        v1_db.scalar(
            select(ModelHasRole).where(
                ModelHasRole.role_id == role.id,
                ModelHasRole.model_id == teacher_id,
                ModelHasRole.model_type == USER_MODEL,
            )
        )
        is not None
    )
    staff = v1_db.scalar(select(Staff).where(Staff.user_id == teacher_id, Staff.school_id == school_id))
    assert staff is not None

    dup_email = v1_client.post(
        TEACHERS,
        headers=admin,
        json=_teacher_payload("m3-teacher@eschool.com", employee_id="EMP-T2"),
    )
    assert dup_email.status_code == 409

    dup_emp = v1_client.post(
        TEACHERS,
        headers=admin,
        json=_teacher_payload("m3-teacher2@eschool.com", employee_id="EMP-T1"),
    )
    assert dup_emp.status_code == 409

    second = v1_client.post(
        TEACHERS,
        headers=admin,
        json=_teacher_payload(
            "m3-teacher2@eschool.com",
            employee_id="EMP-T2",
            department="Science",
            designation="Lab Teacher",
            employment_status="on_leave",
        ),
    )
    assert second.status_code == 201, second.text

    listed = v1_client.get(TEACHERS, headers=admin)
    assert listed.status_code == 200
    assert set(listed.json().keys()) == {"items", "total", "page", "page_size"}
    assert listed.json()["total"] == 2

    filtered = v1_client.get(
        TEACHERS, headers=admin, params={"department": "Science", "employment_status": "on_leave"}
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["email"] == "m3-teacher2@eschool.com"

    searched = v1_client.get(TEACHERS, headers=admin, params={"q": "EMP-T1"})
    assert searched.status_code == 200
    assert searched.json()["total"] == 1

    paged = v1_client.get(TEACHERS, headers=admin, params={"page": 1, "page_size": 1})
    assert paged.status_code == 200
    assert paged.json()["page_size"] == 1
    assert len(paged.json()["items"]) == 1
    assert paged.json()["total"] == 2

    profile = v1_client.get(f"{TEACHERS}/{teacher_id}", headers=admin)
    assert profile.status_code == 200
    assert "assignments" in profile.json()

    updated = v1_client.patch(
        f"{TEACHERS}/{teacher_id}",
        headers=admin,
        json={"qualification": "PhD", "designation": "HOD", "employment_status": "active"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["qualification"] == "PhD"
    assert updated.json()["designation"] == "HOD"

    bad_status_in_patch = v1_client.patch(
        f"{TEACHERS}/{teacher_id}", headers=admin, json={"status": 0}
    )
    assert bad_status_in_patch.status_code == 422


def test_staff_crud_and_not_listed_as_teacher(v1_client, v1_db):
    sa = _super(v1_client, v1_db, "m3-s-sa@eschool.com")
    school_id = _school(v1_client, sa, "M3S1")
    admin = _school_admin(v1_client, sa, school_id, "m3-s-admin@eschool.com")

    created = v1_client.post(STAFF, headers=admin, json=_staff_payload("m3-staff@eschool.com"))
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["role"] == "Staff"
    assert body["department"] == "Accounts"
    assert body["designation"] == "Clerk"
    assert "password" not in body
    staff_id = body["id"]

    user = v1_db.get(User, staff_id)
    assert verify_password("staffpass12", user.password)
    role = v1_db.scalar(
        select(Role).where(Role.name == "Staff", Role.school_id == school_id, Role.guard_name == "web")
    )
    assert role is not None
    teacher_role = v1_db.scalar(
        select(Role).where(
            Role.name == "Teacher", Role.school_id == school_id, Role.guard_name == "web"
        )
    )
    if teacher_role is not None:
        assert (
            v1_db.scalar(
                select(ModelHasRole).where(
                    ModelHasRole.role_id == teacher_role.id,
                    ModelHasRole.model_id == staff_id,
                    ModelHasRole.model_type == USER_MODEL,
                )
            )
            is None
        )

    teachers = v1_client.get(TEACHERS, headers=admin)
    assert teachers.status_code == 200
    assert teachers.json()["total"] == 0

    profile = v1_client.get(f"{STAFF}/{staff_id}", headers=admin)
    assert profile.status_code == 200
    assert profile.json()["email"] == "m3-staff@eschool.com"

    updated = v1_client.patch(
        f"{STAFF}/{staff_id}",
        headers=admin,
        json={"department": "Admin", "designation": "Office Manager"},
    )
    assert updated.status_code == 200
    assert updated.json()["department"] == "Admin"

    people = v1_client.get(PEOPLE, headers=admin, params={"role": "staff"})
    assert people.status_code == 200
    assert people.json()["total"] == 1


def test_cross_school_isolation_and_deactivation_revokes_tokens(v1_client, v1_db):
    sa = _super(v1_client, v1_db, "m3-x-sa@eschool.com")
    school_a = _school(v1_client, sa, "M3XA")
    school_b = _school(v1_client, sa, "M3XB")
    admin_a = _school_admin(v1_client, sa, school_a, "m3-xa@eschool.com")
    admin_b = _school_admin(v1_client, sa, school_b, "m3-xb@eschool.com")

    teacher = v1_client.post(
        TEACHERS, headers=admin_a, json=_teacher_payload("m3-xa-t@eschool.com", employee_id="XA-T1")
    )
    assert teacher.status_code == 201
    teacher_id = teacher.json()["id"]

    staff = v1_client.post(
        STAFF, headers=admin_a, json=_staff_payload("m3-xa-s@eschool.com", employee_id="XA-S1")
    )
    assert staff.status_code == 201
    staff_id = staff.json()["id"]

    assert v1_client.get(f"{TEACHERS}/{teacher_id}", headers=admin_b).status_code == 404
    assert v1_client.get(f"{STAFF}/{staff_id}", headers=admin_b).status_code == 404
    assert (
        v1_client.patch(
            f"{TEACHERS}/{teacher_id}", headers=admin_b, json={"qualification": "X"}
        ).status_code
        == 404
    )

    token = issue_token(v1_db, v1_db.get(User, teacher_id))
    assert (
        v1_db.query(PersonalAccessToken)
        .filter(
            PersonalAccessToken.tokenable_type == USER_MODEL,
            PersonalAccessToken.tokenable_id == teacher_id,
        )
        .count()
        == 1
    )

    deactivated = v1_client.patch(
        f"{TEACHERS}/{teacher_id}/status", headers=admin_a, json={"status": 0}
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["status"] == 0
    assert v1_db.get(User, teacher_id).status == 0
    assert v1_db.get(Staff, teacher.json()["staff_id"]) is not None or v1_db.scalar(
        select(Staff).where(Staff.user_id == teacher_id)
    )
    assert (
        v1_db.query(PersonalAccessToken)
        .filter(
            PersonalAccessToken.tokenable_type == USER_MODEL,
            PersonalAccessToken.tokenable_id == teacher_id,
        )
        .count()
        == 0
    )
    # token string unused but issued before revoke
    assert "|" in token

    staff_off = v1_client.patch(
        f"{STAFF}/{staff_id}/status", headers=admin_a, json={"status": 0}
    )
    assert staff_off.status_code == 200
    assert staff_off.json()["status"] == 0
    assert v1_db.scalar(select(Staff).where(Staff.user_id == staff_id)) is not None


def test_inactive_teacher_cannot_get_new_assignment_history_preserved(v1_client, v1_db):
    sa = _super(v1_client, v1_db, "m3-asg-sa@eschool.com")
    school_id = _school(v1_client, sa, "M3AS")
    admin = _school_admin(v1_client, sa, school_id, "m3-asg-admin@eschool.com")

    medium = v1_client.post(f"{ACADEMICS}/mediums", headers=admin, json={"name": "English"})
    assert medium.status_code == 201
    klass = v1_client.post(
        "/api/v1/school-admin/classes",
        headers=admin,
        json={"name": "G1", "medium_id": medium.json()["id"]},
    )
    assert klass.status_code == 201
    section = v1_client.post(
        "/api/v1/school-admin/sections",
        headers=admin,
        json={"name": "A", "class_id": klass.json()["id"]},
    )
    assert section.status_code == 201
    subject = v1_client.post(
        "/api/v1/school-admin/subjects",
        headers=admin,
        json={"name": "Math", "code": "M", "medium_id": medium.json()["id"]},
    )
    assert subject.status_code == 201
    assert (
        v1_client.put(
            f"/api/v1/school-admin/subjects/{subject.json()['id']}/classes",
            headers=admin,
            json={"class_ids": [klass.json()["id"]]},
        ).status_code
        == 200
    )
    session = v1_client.post(
        f"{ACADEMICS}/sessions",
        headers=admin,
        json={"name": "Y", "start_date": "2026-04-01", "end_date": "2027-03-31", "default": 1},
    )
    assert session.status_code == 201

    teacher = v1_client.post(
        TEACHERS, headers=admin, json=_teacher_payload("m3-asg-t@eschool.com", employee_id="ASG1")
    )
    assert teacher.status_code == 201
    teacher_id = teacher.json()["id"]

    # Non-teaching staff must not be assignable as teacher.
    staff = v1_client.post(
        STAFF, headers=admin, json=_staff_payload("m3-asg-s@eschool.com", employee_id="ASG-S")
    )
    assert staff.status_code == 201
    bad = v1_client.post(
        ASSIGNMENTS,
        headers=admin,
        json={
            "teacher_id": staff.json()["id"],
            "subject_id": subject.json()["id"],
            "class_id": klass.json()["id"],
            "section_id": section.json()["id"],
            "session_id": session.json()["id"],
        },
    )
    assert bad.status_code == 422

    created = v1_client.post(
        ASSIGNMENTS,
        headers=admin,
        json={
            "teacher_id": teacher_id,
            "subject_id": subject.json()["id"],
            "class_id": klass.json()["id"],
            "section_id": section.json()["id"],
            "session_id": session.json()["id"],
        },
    )
    assert created.status_code == 201, created.text
    assignment_id = created.json()["id"]

    assert (
        v1_client.patch(
            f"{TEACHERS}/{teacher_id}/status", headers=admin, json={"status": 0}
        ).status_code
        == 200
    )
    assert v1_db.get(TeacherAssignment, assignment_id) is not None
    assert v1_db.get(TeacherAssignment, assignment_id).deleted_at is None

    blocked = v1_client.post(
        ASSIGNMENTS,
        headers=admin,
        json={
            "teacher_id": teacher_id,
            "subject_id": subject.json()["id"],
            "class_id": klass.json()["id"],
            "section_id": section.json()["id"],
            "session_id": session.json()["id"],
        },
    )
    assert blocked.status_code == 422


def test_staff_list_includes_dual_role_and_duplicate_employee_id_is_explained(v1_client, v1_db):
    """Regression: a Staff user later given Teacher kept STF0001 but vanished from
    GET /staff, so creating STF0001 returned an unexplained 409."""
    from datetime import datetime

    sa = _super(v1_client, v1_db, "m3-dual-sa@eschool.com")
    school_a = _school(v1_client, sa, "M3DA")
    school_b = _school(v1_client, sa, "M3DB")
    admin_a = _school_admin(v1_client, sa, school_a, "m3-dual-a@eschool.com")
    admin_b = _school_admin(v1_client, sa, school_b, "m3-dual-b@eschool.com")

    first = v1_client.post(
        STAFF,
        headers=admin_a,
        json=_staff_payload("m3-dual-1@eschool.com", employee_id="STF0001", first_name="Dee", last_name="Pak"),
    )
    assert first.status_code == 201, first.text
    dual_id = first.json()["id"]
    assert first.json()["roles"] == ["Staff"]
    assert first.json()["role_label"] == "Staff"

    # Give the same user the Teacher role as well (the production state).
    teacher_role = v1_db.scalar(
        select(Role).where(Role.name == "Teacher", Role.school_id == school_a, Role.guard_name == "web")
    )
    if teacher_role is None:
        teacher_role = Role(name="Teacher", guard_name="web", school_id=school_a,
                            created_at=datetime.utcnow(), updated_at=datetime.utcnow())
        v1_db.add(teacher_role)
        v1_db.flush()
    v1_db.add(ModelHasRole(role_id=teacher_role.id, model_type=USER_MODEL, model_id=dual_id))
    v1_db.commit()

    # Teacher-only user must not appear in /staff.
    t_only = v1_client.post(
        TEACHERS, headers=admin_a, json=_teacher_payload("m3-dual-t@eschool.com", employee_id="TCH0001")
    )
    assert t_only.status_code == 201, t_only.text

    second = v1_client.post(
        STAFF, headers=admin_a, json=_staff_payload("m3-dual-2@eschool.com", employee_id="STF0002")
    )
    assert second.status_code == 201, second.text

    listing = v1_client.get(STAFF, headers=admin_a)
    assert listing.status_code == 200
    items = {row["id"]: row for row in listing.json()["items"]}
    assert listing.json()["total"] == 2
    assert set(items) == {dual_id, second.json()["id"]}
    assert items[dual_id]["employee_id"] == "STF0001"
    assert items[dual_id]["role"] == "Staff"
    assert items[dual_id]["roles"] == ["Staff", "Teacher"]
    assert items[dual_id]["role_label"] == "Staff + Teacher"
    assert items[dual_id]["is_teacher"] is True
    assert items[second.json()["id"]]["role_label"] == "Staff"
    assert t_only.json()["id"] not in items

    profile = v1_client.get(f"{STAFF}/{dual_id}", headers=admin_a)
    assert profile.status_code == 200
    assert profile.json()["role_label"] == "Staff + Teacher"
    # Writes for dual-role users stay on the teacher endpoints.
    assert v1_client.patch(f"{STAFF}/{dual_id}", headers=admin_a, json={"designation": "X"}).status_code == 404

    dup = v1_client.post(
        STAFF, headers=admin_a, json=_staff_payload("m3-dual-3@eschool.com", employee_id="STF0001")
    )
    assert dup.status_code == 409
    detail = dup.json()["detail"]
    assert detail.startswith("employee_id already exists in this school")
    assert "STF0001 is assigned to Dee Pak (Staff + Teacher)" in detail
    assert "m3-dual-1@eschool.com" not in detail

    # Another school uses STF0001 independently.
    other = v1_client.post(
        STAFF, headers=admin_b, json=_staff_payload("m3-dual-b1@eschool.com", employee_id="STF0001")
    )
    assert other.status_code == 201, other.text
    assert v1_client.get(STAFF, headers=admin_b).json()["total"] == 1

    # Soft-deleted holder still blocks reuse (DB unique index), with a clear message.
    v1_db.get(User, second.json()["id"]).deleted_at = datetime.utcnow()
    v1_db.commit()
    reuse = v1_client.post(
        STAFF, headers=admin_a, json=_staff_payload("m3-dual-4@eschool.com", employee_id="STF0002")
    )
    assert reuse.status_code == 409
    assert "STF0002 is assigned to a deleted account" in reuse.json()["detail"]
    assert v1_client.get(STAFF, headers=admin_a).json()["total"] == 1

    # Blank employee_id auto-assigns the next free code.
    auto = v1_client.post(
        STAFF, headers=admin_a, json=_staff_payload("m3-dual-5@eschool.com", employee_id=None)
    )
    assert auto.status_code == 201, auto.text
    assert auto.json()["employee_id"] == "STF0003"


def test_people_all_lists_each_person_once_including_dual_role(v1_client, v1_db):
    """F1 regression: /people?role=all must not list Staff + Teacher users twice."""
    sa = _super(v1_client, v1_db, "m3-pall-sa@eschool.com")
    school_id = _school(v1_client, sa, "M3PA")
    admin = _school_admin(v1_client, sa, school_id, "m3-pall-admin@eschool.com")

    staff_only = v1_client.post(STAFF, headers=admin, json=_staff_payload("m3-pall-s@eschool.com", employee_id="PA-S1"))
    teacher_only = v1_client.post(TEACHERS, headers=admin, json=_teacher_payload("m3-pall-t@eschool.com", employee_id="PA-T1"))
    dual = v1_client.post(STAFF, headers=admin, json=_staff_payload("m3-pall-d@eschool.com", employee_id="PA-D1"))
    for res in (staff_only, teacher_only, dual):
        assert res.status_code == 201, res.text
    dual_id = dual.json()["id"]

    teacher_role = v1_db.scalar(
        select(Role).where(Role.name == "Teacher", Role.school_id == school_id, Role.guard_name == "web")
    )
    assert teacher_role is not None  # created by the teacher above
    v1_db.add(ModelHasRole(role_id=teacher_role.id, model_type=USER_MODEL, model_id=dual_id))
    v1_db.commit()

    everyone = v1_client.get(PEOPLE, headers=admin, params={"role": "all"})
    assert everyone.status_code == 200, everyone.text
    ids = [row["id"] for row in everyone.json()["items"]]
    assert sorted(ids) == sorted([staff_only.json()["id"], teacher_only.json()["id"], dual_id])
    assert len(ids) == len(set(ids)) == 3
    assert everyone.json()["total"] == 3

    # Role filters unchanged: dual-role user is in both role-specific lists.
    assert v1_client.get(PEOPLE, headers=admin, params={"role": "teacher"}).json()["total"] == 2
    assert v1_client.get(PEOPLE, headers=admin, params={"role": "staff"}).json()["total"] == 2

    # Pagination over the de-duplicated list.
    page1 = v1_client.get(PEOPLE, headers=admin, params={"role": "all", "page": 1, "page_size": 2}).json()
    page2 = v1_client.get(PEOPLE, headers=admin, params={"role": "all", "page": 2, "page_size": 2}).json()
    assert page1["total"] == page2["total"] == 3
    paged = [r["id"] for r in page1["items"]] + [r["id"] for r in page2["items"]]
    assert sorted(paged) == sorted(ids)


def _bulk_people(v1_db, school_id: int, role_name: str, count: int, *, prefix: str, department: str) -> list[int]:
    """Insert ``count`` same-school users with a Staff row and one school role."""
    from datetime import datetime

    role = v1_db.scalar(
        select(Role).where(Role.name == role_name, Role.school_id == school_id, Role.guard_name == "web")
    )
    assert role is not None
    now = datetime.utcnow()
    ids = []
    for i in range(count):
        user = User(
            first_name=f"{prefix}{i}", last_name="Bulk", email=f"{prefix.lower()}{i}@bulk.eschool.com",
            password="x", status=1, school_id=school_id, created_at=now, updated_at=now,
        )
        v1_db.add(user)
        v1_db.flush()
        v1_db.add(Staff(user_id=user.id, school_id=school_id, employee_id=f"{prefix}-{i}",
                        employment_status="active", department=department, created_at=now, updated_at=now))
        v1_db.add(ModelHasRole(role_id=role.id, model_type=USER_MODEL, model_id=user.id))
        ids.append(user.id)
    v1_db.commit()
    return ids


def test_people_all_paginates_more_than_twenty_without_gaps_or_duplicates(v1_client, v1_db):
    """F2 regression: role=all used page_size=10_000 which _page() capped to 20."""
    sa = _super(v1_client, v1_db, "m3-pbig-sa@eschool.com")
    school_id = _school(v1_client, sa, "M3PB")
    other_school = _school(v1_client, sa, "M3PO")
    admin = _school_admin(v1_client, sa, school_id, "m3-pbig-admin@eschool.com")
    other_admin = _school_admin(v1_client, sa, other_school, "m3-pbig-oadmin@eschool.com")

    # Seed roles through the API, then bulk-insert 24 teachers + 24 staff.
    seed_t = v1_client.post(TEACHERS, headers=admin, json=_teacher_payload("m3-pbig-t@eschool.com", employee_id="PB-T"))
    seed_s = v1_client.post(STAFF, headers=admin, json=_staff_payload("m3-pbig-s@eschool.com", employee_id="PB-S"))
    assert seed_t.status_code == 201 and seed_s.status_code == 201
    teacher_ids = _bulk_people(v1_db, school_id, "Teacher", 24, prefix="Tch", department="Science")
    staff_ids = _bulk_people(v1_db, school_id, "Staff", 24, prefix="Stf", department="Accounts")
    # One dual-role user among the bulk staff.
    teacher_role = v1_db.scalar(
        select(Role).where(Role.name == "Teacher", Role.school_id == school_id, Role.guard_name == "web")
    )
    v1_db.add(ModelHasRole(role_id=teacher_role.id, model_type=USER_MODEL, model_id=staff_ids[0]))
    v1_db.commit()
    # Other school's people must never appear.
    v1_client.post(STAFF, headers=other_admin, json=_staff_payload("m3-pbig-x@eschool.com", employee_id="PB-X"))

    expected = set(teacher_ids) | set(staff_ids) | {seed_t.json()["id"], seed_s.json()["id"]}
    assert len(expected) == 50

    seen: list[int] = []
    for page in (1, 2, 3):
        body = v1_client.get(PEOPLE, headers=admin, params={"role": "all", "page": page, "page_size": 20}).json()
        assert body["total"] == 50
        seen += [row["id"] for row in body["items"]]
    assert len(seen) == 50 and set(seen) == expected  # no gaps, no duplicates
    assert seen == sorted(seen, reverse=True)  # stable id-desc ordering

    dual_row = next(
        row for page in (1, 2, 3)
        for row in v1_client.get(PEOPLE, headers=admin, params={"role": "all", "page": page, "page_size": 20}).json()["items"]
        if row["id"] == staff_ids[0]
    )
    assert dual_row["role"] == "Teacher"

    # Filters and search still applied in SQL.
    science = v1_client.get(PEOPLE, headers=admin, params={"role": "all", "department": "Science", "page_size": 50}).json()
    assert science["total"] == 24 and {r["id"] for r in science["items"]} == set(teacher_ids)
    search = v1_client.get(PEOPLE, headers=admin, params={"role": "all", "q": "Stf1", "page_size": 50}).json()
    assert {r["id"] for r in search["items"]} == {staff_ids[i] for i in (1, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19)}
    v1_db.get(User, teacher_ids[0]).status = 0
    v1_db.commit()
    inactive = v1_client.get(PEOPLE, headers=admin, params={"role": "all", "status": 0}).json()
    assert [r["id"] for r in inactive["items"]] == [teacher_ids[0]]

    # School isolation.
    other = v1_client.get(PEOPLE, headers=other_admin, params={"role": "all"}).json()
    assert other["total"] == 1 and not ({r["id"] for r in other["items"]} & expected)
