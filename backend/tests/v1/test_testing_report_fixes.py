"""Fixes from the consolidated QA report (transport stops, certificates, leave, extra fields)."""

from __future__ import annotations

from tests.v1.test_school_admin_people import (
    STUDENTS,
    _school,
    _school_admin,
    _session_and_section,
    _student_body,
    _super,
)

API = "/api/v1/school-admin"


def _setup(client, db, code="QARP"):
    sa = _super(client, db, f"{code.lower()}-sa@eschool.com")
    school_id = _school(client, sa, code)
    admin = _school_admin(client, sa, school_id, f"{code.lower()}-admin@eschool.com")
    session_id, cs_id = _session_and_section(client, admin, db)
    students = []
    for i, name in enumerate(["Diya", "Aarav"]):
        made = client.post(
            STUDENTS,
            headers=admin,
            json=_student_body(session_id, cs_id, first_name=name, guardian_email=f"{code.lower()}-g{i}@example.com", guardian_mobile=f"98301111{i:02d}"),
        )
        assert made.status_code == 201, made.text
        students.append(made.json())
    return admin, students


def test_transport_stops_and_assignments(v1_client, v1_db):
    admin, students = _setup(v1_client, v1_db)
    vehicle = v1_client.post(f"{API}/vehicles", headers=admin, json={"registration_no": "KA 01", "capacity": 1})
    assert vehicle.status_code == 201, vehicle.text
    assert vehicle.json()["name"] == "KA 01"  # name defaults to the registration
    assert v1_client.post(f"{API}/vehicles", headers=admin, json={"registration_no": "ka-01", "capacity": 4}).status_code == 409
    assert v1_client.post(f"{API}/vehicles", headers=admin, json={"registration_no": "KA02", "capacity": 0}).status_code == 422
    route = v1_client.post(f"{API}/transport-routes", headers=admin, json={"name": "R1", "vehicle_id": vehicle.json()["id"]})
    other = v1_client.post(f"{API}/transport-routes", headers=admin, json={"name": "R2"})
    assert route.status_code == 201 and other.status_code == 201
    rid, oid = route.json()["id"], other.json()["id"]
    stop = v1_client.post(f"{API}/transport-stops", headers=admin, json={"route_id": rid, "name": "Gate", "stop_order": 1})
    other_stop = v1_client.post(f"{API}/transport-stops", headers=admin, json={"route_id": oid, "name": "Park", "stop_order": 1})
    assert stop.status_code == 201 and other_stop.status_code == 201
    sid = stop.json()["id"]

    edited = v1_client.patch(f"{API}/transport-stops/{sid}", headers=admin, json={"name": "Main gate", "pickup_time": "07:15"})
    assert edited.status_code == 200, edited.text
    assert edited.json()["name"] == "Main gate"

    wrong = v1_client.post(f"{API}/student-transport-assignments", headers=admin, json={"student_id": students[0]["id"], "route_id": rid, "stop_id": other_stop.json()["id"]})
    assert wrong.status_code == 422, wrong.text

    ok = v1_client.post(f"{API}/student-transport-assignments", headers=admin, json={"student_id": students[0]["id"], "route_id": rid, "stop_id": sid})
    assert ok.status_code == 201, ok.text
    dup = v1_client.post(f"{API}/student-transport-assignments", headers=admin, json={"student_id": students[0]["id"], "route_id": oid, "stop_id": other_stop.json()["id"]})
    assert dup.status_code == 409 and "already has transport" in dup.text
    full = v1_client.post(f"{API}/student-transport-assignments", headers=admin, json={"student_id": students[1]["id"], "route_id": rid, "stop_id": sid})
    assert full.status_code == 409 and "capacity" in full.text.lower()

    in_use = v1_client.delete(f"{API}/transport-stops/{sid}", headers=admin)
    assert in_use.status_code == 409, in_use.text

    moved = v1_client.patch(f"{API}/student-transport-assignments/{ok.json()['id']}", headers=admin, json={"route_id": oid, "stop_id": other_stop.json()["id"]})
    assert moved.status_code == 200, moved.text
    assert v1_client.delete(f"{API}/transport-stops/{sid}", headers=admin).status_code == 200


def test_certificate_pdf_downloads_with_placeholders(v1_client, v1_db):
    admin, students = _setup(v1_client, v1_db, "QARC")
    template = v1_client.post(
        f"{API}/certificate-templates",
        headers=admin,
        json={"name": "Bonafide", "template_type": "bonafide", "body_text": "{name} of {class} {section}, {session}. No {certificate_no} on {date}."},
    )
    assert template.status_code == 201, template.text
    issued = v1_client.post(f"{API}/certificates/issue", headers=admin, json={"template_id": template.json()["id"], "student_id": students[0]["id"]})
    assert issued.status_code == 201, issued.text
    pdf = v1_client.get(f"{API}/certificates/{issued.json()['id']}/pdf", headers=admin)
    assert pdf.status_code == 200, pdf.text
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")

    from app.models.tables import CertificateIssue
    from app.services.v1 import school_academic_mgmt as mgmt

    row = v1_db.get(CertificateIssue, issued.json()["id"])
    values = mgmt._certificate_placeholder_map(v1_db, row.school_id, row)
    text = mgmt._fill_certificate_body("{name} of {class} {section}, {session}", values)
    assert text == "Diya Sharma of Class 5 A, 2026-27"


def test_leave_rows_carry_applicant_details(v1_client, v1_db):
    admin, students = _setup(v1_client, v1_db, "QARL")
    student = v1_client.get(f"{STUDENTS}/{students[0]['id']}", headers=admin).json()
    session = v1_client.get(f"{API}/academics/sessions", headers=admin).json()["items"][0]["id"]
    made = v1_client.post(
        f"{API}/academics/leaves",
        headers=admin,
        json={"student_id": students[0]["id"], "reason": "Fever", "from_date": "2026-12-21", "to_date": "2026-12-23", "session_year_id": session},
    )
    assert made.status_code == 201, made.text
    body = made.json()
    assert body["applicant_type"] == "student"
    assert body["applicant_name"] == "Diya Sharma"
    assert body["admission_no"] == student["admission_no"]
    assert body["class_name"] == "Class 5" and body["section_name"] == "A"
    assert body["days"] == 3
    decided = v1_client.post(f"{API}/academics/leaves/{body['id']}/approve", headers=admin)
    assert decided.status_code == 200, decided.text
    assert decided.json()["decided_at"]


def test_extra_field_values_are_saved(v1_client, v1_db):
    admin, students = _setup(v1_client, v1_db, "QARF")
    bad_key = v1_client.post(f"{API}/user-form-fields", headers=admin, json={"entity_type": "student", "label": "Blood group", "field_key": "blood group", "field_type": "text"})
    assert bad_key.status_code == 422, bad_key.text
    no_choices = v1_client.post(f"{API}/user-form-fields", headers=admin, json={"entity_type": "student", "label": "Blood group", "field_key": "blood_group", "field_type": "select", "options": [" "]})
    assert no_choices.status_code == 422, no_choices.text
    field = v1_client.post(f"{API}/user-form-fields", headers=admin, json={"entity_type": "student", "label": "Blood group", "field_key": "blood_group", "field_type": "select", "options": ["A+", " O+ "], "required": 1})
    assert field.status_code == 201, field.text
    assert field.json()["options"] == ["A+", "O+"]
    dup = v1_client.post(f"{API}/user-form-fields", headers=admin, json={"entity_type": "user", "label": "Blood", "field_key": "blood_group", "field_type": "text"})
    assert dup.status_code == 409, dup.text
    everyone = v1_client.post(f"{API}/user-form-fields", headers=admin, json={"entity_type": "user", "label": "Bus pass", "field_key": "bus_pass", "field_type": "number", "sort_order": 5})
    assert everyone.status_code == 201, everyone.text
    staff_only = v1_client.post(f"{API}/user-form-fields", headers=admin, json={"entity_type": "staff", "label": "Locker", "field_key": "locker", "field_type": "text"})
    assert staff_only.status_code == 201

    url = f"{API}/user-form-field-values/student/{students[0]['id']}"
    empty = v1_client.get(url, headers=admin)
    assert empty.status_code == 200, empty.text
    assert [item["field_key"] for item in empty.json()["items"]] == ["blood_group", "bus_pass"]
    assert v1_client.put(url, headers=admin, json={"values": {"bus_pass": "12"}}).status_code == 422  # required blood_group missing
    assert v1_client.put(url, headers=admin, json={"values": {"blood_group": "B+"}}).status_code == 422
    assert v1_client.put(url, headers=admin, json={"values": {"locker": "x"}}).status_code == 422
    saved = v1_client.put(url, headers=admin, json={"values": {"blood_group": "o+", "bus_pass": "12"}})
    assert saved.status_code == 200, saved.text
    again = {item["field_key"]: item["value"] for item in v1_client.get(url, headers=admin).json()["items"]}
    assert again == {"blood_group": "O+", "bus_pass": "12"}
    listed = v1_client.get(f"{API}/user-form-fields", headers=admin).json()["items"]
    assert next(item for item in listed if item["field_key"] == "blood_group")["values_count"] == 1
    assert v1_client.get(f"{API}/user-form-field-values/student/999999", headers=admin).status_code == 404


def test_extra_field_values_for_staff_and_parents(v1_client, v1_db):
    admin, students = _setup(v1_client, v1_db, "QARS")
    for et in ("staff", "parent"):
        made = v1_client.post(f"{API}/user-form-fields", headers=admin, json={"entity_type": et, "label": "Note", "field_key": f"{et}_note", "field_type": "text"})
        assert made.status_code == 201, made.text
    from app.models.tables import Student

    guardian_id = v1_db.get(Student, students[0]["id"]).guardian_id
    assert guardian_id
    parent = v1_client.put(f"{API}/user-form-field-values/parent/{guardian_id}", headers=admin, json={"values": {"parent_note": "hi"}})
    assert parent.status_code == 200, parent.text
    # A parent's user id is not a staff member.
    assert v1_client.get(f"{API}/user-form-field-values/staff/{guardian_id}", headers=admin).status_code == 404
