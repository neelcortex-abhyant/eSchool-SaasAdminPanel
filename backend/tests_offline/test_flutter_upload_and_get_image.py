"""Flutter staff/teacher: multipart body capture, get-image, staff ID card PDF."""

from __future__ import annotations

import base64
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.api import deps, teacher_staff_flutter as flutter_api
from app.main import app
from app.services import mobile_teacher_staff_compat as compat


@pytest.mark.asyncio
async def test_body_keeps_multipart_uploads():
    upload = SimpleNamespace(
        filename="notes.pdf",
        content_type="application/pdf",
        read=AsyncMock(return_value=b"%PDF-1.4"),
    )
    form = SimpleNamespace(
        keys=lambda: ["name", "file"],
        getlist=lambda key: ["Chapter 1"] if key == "name" else [upload],
    )
    request = SimpleNamespace(
        headers={"content-type": "multipart/form-data"},
        form=AsyncMock(return_value=form),
        json=AsyncMock(side_effect=AssertionError("json not used")),
    )
    body = await flutter_api._body(request)
    assert body["name"] == "Chapter 1"
    assert "_uploads" in body
    assert body["_uploads"]["file"][0]["filename"] == "notes.pdf"
    assert body["_uploads"]["file"][0]["data"].startswith(b"%PDF")


def test_create_lesson_with_file_after_subject_resolve(monkeypatch):
    captured = {}

    monkeypatch.setattr(compat, "_resolve_subject_id", lambda *a, **k: 9)
    monkeypatch.setattr(compat, "_session_id", lambda *a, **k: 1)

    def _create(db, school_id, user, body, *, file_bytes=None, claimed_filename=None):
        captured["body"] = body
        captured["file_bytes"] = file_bytes
        captured["filename"] = claimed_filename
        return {"id": 7, "title": body["title"]}

    monkeypatch.setattr(compat.teacher_svc, "create_material", _create)
    monkeypatch.setattr(
        "app.services.v1.document_storage.storage_configured", lambda: True
    )
    out = compat.create_lesson(
        SimpleNamespace(),
        SimpleNamespace(id=1, domain="demo.example.com"),
        SimpleNamespace(id=10),
        {
            "name": "Ch1",
            "class_section_id": "3",
            "class_subject_id": "9",
            "_uploads": {
                "file": [{"filename": "a.pdf", "content_type": "application/pdf", "data": b"%PDF"}]
            },
        },
    )
    assert out["error"] is False
    assert captured["body"]["resource_type"] == "file"
    assert captured["file_bytes"] == b"%PDF"
    assert captured["filename"] == "a.pdf"


def test_staff_id_card_returns_base64_pdf():
    user = SimpleNamespace(id=5, first_name="Ada", last_name="Lovelace", email="a@b.c", image="")
    staff = SimpleNamespace(id=2, employee_id="E-1", designation="Teacher")
    school = SimpleNamespace(id=1, name="Demo School")
    db = SimpleNamespace()

    monkey_staff = lambda *a, **k: staff
    import app.services.mobile_teacher_staff_compat as mod

    orig = mod._staff_for_user
    mod._staff_for_user = monkey_staff
    try:
        out = mod.staff_id_card(db, school, user)
    finally:
        mod._staff_for_user = orig
    assert out["error"] is False
    pdf_b64 = out["data"]["pdf"]
    raw = base64.b64decode(pdf_b64)
    assert raw[:4] == b"%PDF"
    assert out["data"]["pdf_available"] is True


def test_get_image_route_not_stub(monkeypatch):
    db = SimpleNamespace()
    actor = SimpleNamespace(id=1, school_id=1)
    school = SimpleNamespace(id=1)
    target = SimpleNamespace(id=9, school_id=1, deleted_at=None, image="https://cdn.example/a.png")

    def _tenant():
        return db, actor, school

    def _get(model, pk):
        assert model is not None
        return target if int(pk) == 9 else None

    db.get = _get
    app.dependency_overrides[deps.require_tenant_user] = _tenant
    try:
        client = TestClient(app, follow_redirects=False)
        resp = client.get(
            "/api/get-image",
            params={"user_id": 9, "type": "profile"},
            headers={"Authorization": "Bearer x", "school-code": "DEMO"},
        )
        # External https profile URL → redirect (do not follow in this test).
        assert resp.status_code == 302
        assert resp.headers.get("location", "").startswith("https://")
        assert resp.headers.get("location") != "contract-stub"
    finally:
        app.dependency_overrides.clear()
