"""Homework file downloads, and the staff app's payslip and fee receipt PDFs."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.models.tables import PayrollItem, PayrollRun, SchoolBranch, Staff, User
from app.services.mobile_auth import issue_token
from tests.v1.test_school_admin_homework import (
    HW,
    PDF,
    STUDENT_HW,
    SUBS,
    _hw_body,
    _make_student,
    _school,
    _school_admin,
    _seed,
    _student_headers,
    _super,
)


@pytest.fixture()
def school(v1_client, v1_db, monkeypatch, tmp_path):
    monkeypatch.setenv("DOCUMENT_STORAGE_BACKEND", "local")
    monkeypatch.setenv("DOCUMENT_STORAGE_PATH", str(tmp_path / "docs"))
    get_settings.cache_clear()
    sa = _super(v1_client, v1_db, "hf-sa@eschool.com")
    school_id = _school(v1_client, sa, "HWF")
    admin = _school_admin(v1_client, sa, school_id, "hf-admin@eschool.com")
    ids = _seed(v1_client, admin, email_prefix="hf")
    yield {"sa": sa, "id": school_id, "admin": admin, "ids": ids}
    get_settings.cache_clear()


def _app(v1_db, user_id):
    return _student_headers("HWF", issue_token(v1_db, v1_db.get(User, user_id)))


def test_homework_and_submission_files_download(v1_client, v1_db, school):
    s = school
    student, token = _make_student(v1_db, s["id"], s["ids"], email="h1@eschool.com", admission_no="H1")
    other, other_token = _make_student(
        v1_db, s["id"], s["ids"], email="h2@eschool.com", admission_no="H2", roll_number=2
    )
    body = _hw_body(s["ids"], attachments=[], deadline_at="2099-01-01T00:00:00")
    homework_id = v1_client.post(HW, headers=s["admin"], json=body).json()["id"]
    sent = v1_client.post(
        f"{HW}/{homework_id}/attachments", headers=s["admin"],
        files={"file": ("पाठ.pdf", PDF, "application/pdf")},
    )
    assert sent.status_code == 201, sent.text
    student_headers = _student_headers("HWF", token)
    url = f"{HW}/{homework_id}/attachments/0"
    for where, headers in (
        (url, s["admin"]),
        (f"{STUDENT_HW}/{homework_id}/attachments/0", student_headers),
        (f"/api/teacher/homework/{homework_id}/attachments/0", _app(v1_db, s["ids"]["teacher_user_id"])),
    ):
        got = v1_client.get(where, headers=headers)
        assert got.status_code == 200, (where, got.text)
        assert got.content == PDF
        assert got.headers["cache-control"] == "private, no-store"
    assert v1_client.get(f"{HW}/{homework_id}/attachments/1", headers=s["admin"]).status_code == 404
    not_owner = v1_client.get(
        f"/api/teacher/homework/{homework_id}/attachments/0",
        headers=_app(v1_db, s["ids"]["teacher_user_id_2"]),
    )
    assert not_owner.status_code == 404
    foreign_id = _school(v1_client, s["sa"], "HWX")
    foreign = _school_admin(v1_client, s["sa"], foreign_id, "hx-admin@eschool.com")
    assert v1_client.get(url, headers=foreign).status_code in (403, 404)

    # Editing the homework and sending the same list back keeps the uploaded file.
    listed = [
        {k: a[k] for k in ("original_filename", "content_type", "size_bytes")}
        for a in sent.json()["attachments"]
    ]
    saved = v1_client.patch(f"{HW}/{homework_id}", headers=s["admin"], json={"title": "New", "attachments": listed})
    assert saved.status_code == 200, saved.text
    assert saved.json()["attachments"][0]["stored"] is True
    assert v1_client.get(url, headers=s["admin"]).content == PDF
    # Metadata that matches nothing never points at a stored file.
    fake = [{**listed[0], "size_bytes": 1}]
    v1_client.patch(f"{HW}/{homework_id}", headers=s["admin"], json={"attachments": fake})
    assert v1_client.get(url, headers=s["admin"]).status_code == 404

    up = v1_client.post(
        f"{STUDENT_HW}/{homework_id}/my-submission/attachments", headers=student_headers,
        files={"file": ("answer.pdf", PDF, "application/pdf")},
    )
    assert up.status_code == 201, up.text
    submission_id = up.json()["id"]
    mine = f"{STUDENT_HW}/{homework_id}/my-submission/attachments/0"
    assert v1_client.get(mine, headers=student_headers).content == PDF
    assert v1_client.get(mine, headers=_student_headers("HWF", other_token)).status_code == 404
    assert v1_client.get(f"{SUBS}/{submission_id}/attachments/0", headers=s["admin"]).content == PDF
    teacher_url = f"/api/teacher/homework-submissions/{submission_id}/attachments/0"
    assert v1_client.get(teacher_url, headers=_app(v1_db, s["ids"]["teacher_user_id"])).content == PDF


def test_staff_see_only_their_own_payslip(v1_client, v1_db, school):
    s = school
    branch = v1_db.scalar(select(SchoolBranch.id).where(SchoolBranch.school_id == s["id"]))
    staff = v1_db.scalar(select(Staff).where(Staff.user_id == s["ids"]["teacher_user_id"]))
    run = PayrollRun(school_id=s["id"], branch_id=branch, period_label="2026-06", run_date=date(2026, 6, 30), status="processed")
    v1_db.add(run)
    v1_db.flush()
    item = PayrollItem(school_id=s["id"], branch_id=branch, run_id=run.id, staff_id=staff.id, gross=100, net=90, deductions=10)
    v1_db.add(item)
    v1_db.commit()
    mine = v1_client.get("/api/staff/payroll-slip", params={"slip_id": item.id}, headers=_app(v1_db, s["ids"]["teacher_user_id"]))
    assert mine.status_code == 200 and mine.content.startswith(b"%PDF"), mine.text[:200]
    other = v1_client.get("/api/staff/payroll-slip", params={"slip_id": item.id}, headers=_app(v1_db, s["ids"]["teacher_user_id_2"]))
    assert other.json()["error"] is True and other.json()["code"] == 404


def test_fee_records_in_the_staff_app_need_the_school_admin_role(v1_client, v1_db, school):
    teacher = _app(v1_db, school["ids"]["teacher_user_id"])
    for path in ("/api/staff/student-fees-receipt?payment_id=1",):
        body = v1_client.get(path, headers=teacher).json()
        assert body["error"] is True and "Unauthorized" in body["message"]
