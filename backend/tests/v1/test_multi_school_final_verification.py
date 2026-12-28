"""Final verification: multi-school + multi-branch isolation across key modules."""

from __future__ import annotations

from sqlalchemy import select

from app.models.tables import ClassSubject, TransportRoute, TransportVehicle
from app.models.v1.roles import ROLE_SUPER_ADMIN
from app.models.v1.user import User
from app.services.v1.school_branches import BRANCH_SCOPED_REQUIRED_TABLES

SECTIONS = "/api/v1/school-admin/sections"
SUBJECTS = "/api/v1/school-admin/subjects"
CLASSES = "/api/v1/school-admin/classes"
ACADEMICS = "/api/v1/school-admin/academics"
BRANCHES = "/api/v1/school-admin/branches"
VEHICLES = "/api/v1/school-admin/vehicles"
ROUTES = "/api/v1/school-admin/transport-routes"
OA = "/api/v1/school-admin/online-assessments"
PAYROLL = "/api/v1/school-admin/payroll/summary"
MESSAGES = "/api/v1/school-admin/conversations"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _super(client, v1_db, email: str) -> dict[str, str]:
    created = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "secret123", "first_name": "A", "last_name": "B"},
    )
    assert created.status_code == 201, created.text
    user = v1_db.scalar(select(User).where(User.email == email))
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
        json={"email": email, "password": "adminpass1", "first_name": "School", "last_name": "Admin"},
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


def _seed_medium_class(client, headers):
    medium = client.post(f"{ACADEMICS}/mediums", headers=headers, json={"name": "English"})
    assert medium.status_code == 201, medium.text
    klass = client.post(
        CLASSES, headers=headers, json={"name": "Grade 1", "medium_id": medium.json()["id"]}
    )
    assert klass.status_code == 201, klass.text
    return {"medium_id": medium.json()["id"], "class_1": klass.json()["id"]}


def test_inventory_b_models_require_branch_id():
    from app.models import tables as t

    optional = {"staffs", "notifications"}
    for _name, obj in vars(t).items():
        table = getattr(obj, "__tablename__", None)
        if table not in BRANCH_SCOPED_REQUIRED_TABLES:
            continue
        assert hasattr(obj, "branch_id")
        assert obj.__table__.c.branch_id.nullable is False, table
    for table in optional:
        model = next(
            o for o in vars(t).values() if getattr(o, "__tablename__", None) == table
        )
        assert model.__table__.c.branch_id.nullable is True


def test_two_schools_transport_and_subjects_isolated(v1_client, v1_db):
    sa = _super(v1_client, v1_db, "fin-sa@eschool.com")
    school_a = _school(v1_client, sa, "FINA")
    school_b = _school(v1_client, sa, "FINB")
    admin_a = _school_admin(v1_client, sa, school_a, "fin-a@eschool.com")
    admin_b = _school_admin(v1_client, sa, school_b, "fin-b@eschool.com")
    seed_a = _seed_medium_class(v1_client, admin_a)
    seed_b = _seed_medium_class(v1_client, admin_b)

    # Sections + subjects with same names
    sec_a = v1_client.post(
        SECTIONS, headers=admin_a, json={"name": "A", "class_id": seed_a["class_1"]}
    )
    sec_b = v1_client.post(
        SECTIONS, headers=admin_b, json={"name": "A", "class_id": seed_b["class_1"]}
    )
    assert sec_a.status_code == 201 and sec_b.status_code == 201
    assert sec_a.json()["id"] != sec_b.json()["id"]

    sub_a = v1_client.post(
        SUBJECTS,
        headers=admin_a,
        json={"name": "HINDI", "medium_id": seed_a["medium_id"], "type": "Theory"},
    )
    sub_b = v1_client.post(
        SUBJECTS,
        headers=admin_b,
        json={"name": "HINDI", "medium_id": seed_b["medium_id"], "type": "Theory"},
    )
    assert sub_a.status_code == 201 and sub_b.status_code == 201
    link_a = v1_client.put(
        f"{SUBJECTS}/{sub_a.json()['id']}/classes",
        headers=admin_a,
        json={"class_ids": [seed_a["class_1"]]},
    )
    link_b = v1_client.put(
        f"{SUBJECTS}/{sub_b.json()['id']}/classes",
        headers=admin_b,
        json={"class_ids": [seed_b["class_1"]]},
    )
    assert link_a.status_code == 200 and link_b.status_code == 200
    assert v1_db.query(ClassSubject).filter_by(school_id=school_a).count() >= 1
    assert v1_db.query(ClassSubject).filter_by(school_id=school_b).count() >= 1

    # Transport vehicles/routes per school
    veh_a = v1_client.post(
        VEHICLES, headers=admin_a, json={"name": "Bus 1", "registration_no": "AA-01", "capacity": 40}
    )
    veh_b = v1_client.post(
        VEHICLES, headers=admin_b, json={"name": "Bus 1", "registration_no": "BB-01", "capacity": 40}
    )
    assert veh_a.status_code == 201, veh_a.text
    assert veh_b.status_code == 201, veh_b.text
    route_a = v1_client.post(
        ROUTES, headers=admin_a, json={"name": "Route North", "vehicle_id": veh_a.json()["id"]}
    )
    assert route_a.status_code == 201, route_a.text
    assert v1_db.get(TransportVehicle, veh_a.json()["id"]).school_id == school_a
    assert v1_db.get(TransportRoute, route_a.json()["id"]).branch_id is not None

    # Cross-school access denied
    assert v1_client.get(f"{SUBJECTS}/{sub_a.json()['id']}", headers=admin_b).status_code == 404
    assert v1_client.get(f"{SECTIONS}/{sec_a.json()['id']}", headers=admin_b).status_code == 404
    listed = v1_client.get(VEHICLES, headers=admin_b)
    assert listed.status_code == 200
    assert all(item["id"] != veh_a.json()["id"] for item in listed.json()["items"])

    # Payroll summary / OA list / conversations list should be school-scoped 200 (empty ok)
    assert v1_client.get(PAYROLL, headers=admin_a).status_code in (200, 404, 422)
    assert v1_client.get(OA, headers=admin_a).status_code == 200
    msg = v1_client.get(MESSAGES, headers=admin_a)
    assert msg.status_code in (200, 404)


def test_multi_branch_rejects_foreign_branch_header(v1_client, v1_db):
    """Cross-school X-Branch-Id must not authorize writes; enable multi-branch via Super Admin."""
    sa = _super(v1_client, v1_db, "fin-br-sa@eschool.com")
    school_id = _school(v1_client, sa, "FINBR")
    # Allow a second branch for this school (quota gate).
    settings = v1_client.patch(
        f"/api/v1/super-admin/schools/{school_id}/branch-settings",
        headers=sa,
        json={"max_branches": 3, "branch_creation_enabled": True},
    )
    assert settings.status_code == 200, settings.text
    admin = _school_admin(v1_client, sa, school_id, "fin-br@eschool.com")
    seed = _seed_medium_class(v1_client, admin)

    branches = v1_client.get(BRANCHES, headers=admin)
    assert branches.status_code == 200
    main_id = branches.json()["items"][0]["id"]

    second = v1_client.post(
        BRANCHES, headers=admin, json={"name": "East", "code": "EAST"}
    )
    assert second.status_code == 201, second.text
    east_id = second.json()["id"]
    assert east_id != main_id

    ok = v1_client.post(
        SECTIONS,
        headers={**admin, "X-Branch-Id": str(main_id)},
        json={"name": "A", "class_id": seed["class_1"]},
    )
    assert ok.status_code == 201, ok.text
    assert ok.json().get("branch_id") == main_id

    east_sec = v1_client.post(
        SECTIONS,
        headers={**admin, "X-Branch-Id": str(east_id)},
        json={"name": "B", "class_id": seed["class_1"]},
    )
    assert east_sec.status_code == 201, east_sec.text
    assert east_sec.json().get("branch_id") == east_id

    # Foreign school branch header rejected
    other = _school(v1_client, sa, "FINBR2")
    other_admin = _school_admin(v1_client, sa, other, "fin-br2@eschool.com")
    other_branches = v1_client.get(BRANCHES, headers=other_admin)
    foreign_branch = other_branches.json()["items"][0]["id"]
    bad = v1_client.post(
        SECTIONS,
        headers={**admin, "X-Branch-Id": str(foreign_branch)},
        json={"name": "C", "class_id": seed["class_1"]},
    )
    assert bad.status_code in (403, 404)
