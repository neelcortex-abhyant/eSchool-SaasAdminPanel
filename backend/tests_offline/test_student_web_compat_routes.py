"""Student-web routes that used to return contract stubs."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.api import deps
from app.core.responses import ok
from app.main import app
from app.services import mobile_live_tracking as tracking


def _tenant():
    db = SimpleNamespace()
    user = SimpleNamespace(id=10, school_id=1, first_name="A", last_name="Student", email="s@s.test")
    school = SimpleNamespace(id=1, code="DEMO", name="Demo School", tagline="", logo="", deleted_at=None)
    return db, user, school


def test_system_settings_is_not_a_stub(monkeypatch):
    monkeypatch.setattr("app.api.student_reads._system_settings_map", lambda _db: {"system_name": "InstituteEra", "logo": ""})
    app.dependency_overrides[deps.central_db] = lambda: SimpleNamespace()
    try:
        client = TestClient(app)
        resp = client.get("/api/system-settings")
        assert resp.status_code == 200
        body = resp.json()
        assert body.get("code") != 501
        assert body.get("details") != "contract-stub"
        assert body["data"]["system_name"] == "InstituteEra"
    finally:
        app.dependency_overrides.clear()


def test_student_web_sliders_is_not_a_stub(monkeypatch):
    app.dependency_overrides[deps.require_student_user] = _tenant
    monkeypatch.setattr("app.api.student_web_compat.portal.list_sliders", lambda db, school_id: ok("Data Fetched Successfully", []))
    try:
        client = TestClient(app)
        resp = client.get("/api/student/web-sliders", headers={"Authorization": "Bearer x", "school-code": "DEMO"})
        assert resp.status_code == 200
        body = resp.json()
        assert body.get("code") != 501
        assert body.get("data") == []
    finally:
        app.dependency_overrides.clear()


def test_tracking_session_rejects_missing_token():
    app.dependency_overrides[deps.central_db] = lambda: SimpleNamespace()
    try:
        client = TestClient(app)
        resp = client.get("/api/transportation/live-tracking/session")
        assert resp.status_code == 401
        assert resp.json().get("code") != 501
    finally:
        app.dependency_overrides.clear()


def test_tracking_link_mints_a_token(monkeypatch):
    app.dependency_overrides[deps.require_tenant_user] = _tenant
    monkeypatch.setattr(
        "app.services.mobile_live_tracking.mint_tracking_link",
        lambda db, school, user, requested: ok("Tracking link created", {"token": "abc", "url": "https://example.test/live-tracking#tk=abc", "trip_id": 0, "poll_interval_sec": 8, "expires_at": "soon"}),
    )
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/transportation/live-tracking/link",
            json={"user_id": 10},
            headers={"Authorization": "Bearer x", "school-code": "DEMO"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body.get("error") is False
        assert body["data"]["token"] == "abc"
    finally:
        app.dependency_overrides.clear()


def test_tracking_token_round_trip():
    token = tracking.tracking_serializer().dumps({"school_id": 1, "student_id": 2, "user_id": 3})
    payload = tracking.tracking_serializer().loads(token, max_age=tracking.TRACKING_MAX_AGE_SECONDS)
    assert payload["student_id"] == 2


def test_subscription_stripe_webhook_is_not_a_stub():
    client = TestClient(app)
    resp = client.post("/api/subscription/webhook/stripe", json={"type": "ping"})
    assert resp.status_code == 200
    body = resp.json()
    assert body.get("code") != 501
    assert body.get("details") != "contract-stub"
