"""Certificate PDF: renders without a database and fills every documented placeholder.

Regression for "Couldn't download, try again" on Issue certificates: fpdf2's multi_cell left
the cursor at the right margin, so the second full-width line raised
"Not enough horizontal space to render a single character" and the endpoint returned 500.
"""

from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace

import pytest

pytest.importorskip("fpdf")

from app.models.tables import (  # noqa: E402
    CertificateIssue,
    CertificateTemplate,
    ClassSection,
    School,
    SchoolClass,
    Section,
    SessionYear,
    Staff,
    Student,
    User,
)
from app.services.v1 import school_academic_mgmt as mgmt  # noqa: E402

SCHOOL = 7


def _row(**kw):
    return SimpleNamespace(school_id=SCHOOL, deleted_at=None, **kw)


class FakeDb:
    def __init__(self, rows):
        self.rows = rows

    def get(self, model, key):
        return self.rows.get((model, key))


def _db(cert, template):
    return FakeDb(
        {
            (CertificateIssue, cert.id): cert,
            (CertificateTemplate, template.id): template,
            (School, SCHOOL): SimpleNamespace(id=SCHOOL, name="Green Valley School", address="12 Park Road"),
            (Student, 3): _row(id=3, user_id=30, admission_no="ADM-9", roll_number=4, class_section_id=5, session_year_id=6, guardian_id=31),
            (User, 30): SimpleNamespace(first_name="Diya", last_name="Patel"),
            (User, 31): SimpleNamespace(first_name="Ravi", last_name="Patel"),
            (ClassSection, 5): _row(id=5, class_id=8, section_id=9),
            (SchoolClass, 8): SimpleNamespace(name="Class 5"),
            (Section, 9): SimpleNamespace(name="A"),
            (SessionYear, 6): SimpleNamespace(name="2026-27"),
            (Staff, 11): _row(id=11, user_id=40, employee_id="EMP-1", department="Science", designation="Teacher"),
            (User, 40): SimpleNamespace(first_name="Asha", last_name="Rao"),
        }
    )


BODY = "This is to certify that {name} ({admission_no}) of {class} {section}, roll {roll_number}, ward of {guardian}, studied in {session}. No. {certificate_no} on {date}."


def _cert(**kw):
    base = dict(id=1, template_id=2, student_id=3, staff_id=None, certificate_no="CERT-7-3-1", issued_at=datetime(2026, 12, 20), verification_token="tok", status="issued", data_json=None)
    base.update(kw)
    return _row(**base)


def test_student_placeholders_all_resolve_from_database():
    cert = _cert()
    db = _db(cert, _row(id=2, name="Bonafide", body_text=BODY))
    values = mgmt._certificate_placeholder_map(db, SCHOOL, cert)
    text = mgmt._fill_certificate_body(BODY, values)
    assert "{" not in text
    assert "Diya Patel (ADM-9) of Class 5 A, roll 4, ward of Ravi Patel, studied in 2026-27" in text
    assert "No. CERT-7-3-1 on 2026-12-20" in text


def test_snapshot_values_win_but_not_the_number():
    cert = _cert(data_json=json.dumps({"name": "Diya P.", "certificate_no": "(given when issued)", "class": ""}))
    values = mgmt._certificate_placeholder_map(_db(cert, _row(id=2, name="x", body_text="")), SCHOOL, cert)
    assert values["name"] == "Diya P."
    assert values["class"] == "Class 5"  # blank snapshot values don't wipe database ones
    assert values["certificate_no"] == "CERT-7-3-1"


@pytest.mark.parametrize("subject", ["student", "staff"])
def test_pdf_renders(subject):
    cert = _cert() if subject == "student" else _cert(student_id=None, staff_id=11)
    long_text = (BODY + " ") * 30 + " Unicode: \u2019quoted\u2019 \u2014 \u0926\u093f\u092f\u093e"
    db = _db(cert, _row(id=2, name="Bonafide Certificate", body_text=long_text))
    pdf = mgmt.render_certificate_pdf(db, SCHOOL, 1)
    assert pdf.startswith(b"%PDF")


def test_revoked_and_empty_template_render():
    cert = _cert(status="revoked")
    pdf = mgmt.render_certificate_pdf(_db(cert, _row(id=2, name="Transfer", body_text=None)), SCHOOL, 1)
    assert pdf.startswith(b"%PDF")
