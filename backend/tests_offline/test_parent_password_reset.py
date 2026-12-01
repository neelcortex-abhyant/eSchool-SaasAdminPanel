"""Parent/guardian password reset API — school-admin admin action."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.routing import APIRoute

from app.main import app
from app.services.v1.school_academics import AcademicError
from app.services.v1.school_people import reset_parent_password


def test_openapi_registers_parent_reset_password_route():
    paths = {
        (route.path, tuple(sorted(route.methods or [])))
        for route in app.routes
        if isinstance(route, APIRoute)
    }
    assert ("/api/v1/school-admin/parents/{parent_id}/reset-password", ("POST",)) in paths


def test_parent_reset_password_body_schema_in_openapi():
    schema = app.openapi()
    op = schema["paths"]["/api/v1/school-admin/parents/{parent_id}/reset-password"]["post"]
    content = op["requestBody"]["content"]["application/json"]["schema"]
    ref = content.get("$ref") or ""
    assert ref.endswith("ParentResetPasswordBody")
    model = schema["components"]["schemas"]["ParentResetPasswordBody"]
    assert "password" in (model.get("properties") or {})
    assert "password" in (model.get("required") or [])


def test_reset_parent_password_rejects_short_password():
    db = MagicMock()
    parent = SimpleNamespace(id=42, password="old", updated_at=None)
    with patch("app.services.v1.school_people._owned_parent", return_value=parent):
        with pytest.raises(AcademicError) as exc:
            reset_parent_password(db, school_id=1, parent_id=42, body={"password": "short"})
    assert exc.value.status_code == 422
    assert "at least 8" in exc.value.detail


def test_reset_parent_password_success_hashes_and_revokes_tokens():
    db = MagicMock()
    parent = SimpleNamespace(id=42, password="old-hash", updated_at=None)
    with (
        patch("app.services.v1.school_people._owned_parent", return_value=parent),
        patch("app.services.v1.school_people.hash_password", return_value="new-hash") as hashed,
        patch("app.services.v1.school_people.revoke_legacy_user_tokens") as revoke,
        patch("app.services.v1.school_people._commit") as commit,
        patch("app.services.v1.school_people._now", return_value="now"),
    ):
        out = reset_parent_password(
            db, school_id=9, parent_id=42, body={"password": "ParentPass1"}
        )
    hashed.assert_called_once_with("ParentPass1")
    assert parent.password == "new-hash"
    assert parent.updated_at == "now"
    revoke.assert_called_once_with(db, 42)
    commit.assert_called_once_with(db)
    assert out == {"parent_id": 42, "user_id": 42, "reset": True}


def test_reset_parent_password_missing_parent_propagates_404():
    db = MagicMock()
    with patch(
        "app.services.v1.school_people._owned_parent",
        side_effect=AcademicError(404, "Record not found"),
    ):
        with pytest.raises(AcademicError) as exc:
            reset_parent_password(db, school_id=1, parent_id=99, body={"password": "ParentPass1"})
    assert exc.value.status_code == 404
