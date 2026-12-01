"""Root discovery endpoint + HTTP Basic protection for OpenAPI docs."""

from __future__ import annotations

import base64

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app


@pytest.fixture(autouse=True)
def _reset_settings():
    get_settings.cache_clear()
    # Ensure openapi cache rebuilds after settings-driven route behavior.
    app.openapi_schema = None
    yield
    get_settings.cache_clear()
    app.openapi_schema = None


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


def _basic(user: str, password: str) -> dict[str, str]:
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


def _production_env(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_DEBUG", "false")
    monkeypatch.setenv("SESSION_SECRET", "test-production-session-secret-32b")


def test_root_returns_instituteera_discovery(client: TestClient, monkeypatch):
    _production_env(monkeypatch)
    get_settings.cache_clear()
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body == {
        "app": "InstituteEra API",
        "status": "running",
        "environment": "production",
        "message": "InstituteEra backend is operational",
        "health": "/health",
        "readiness": "/health/ready",
        "documentation": "/docs",
    }


def test_health_endpoints_still_public(client: TestClient):
    assert client.get("/health").status_code == 200
    # /health/ready may 503 without Neon; /ready is config-only.
    assert client.get("/ready").status_code in (200, 503)


def test_docs_require_basic_when_configured(client: TestClient, monkeypatch):
    _production_env(monkeypatch)
    monkeypatch.setenv("DOCS_BASIC_AUTH_USERNAME", "docs-user")
    monkeypatch.setenv("DOCS_BASIC_AUTH_PASSWORD", "docs-secret")
    get_settings.cache_clear()

    assert client.get("/docs").status_code == 401
    assert client.get("/redoc").status_code == 401
    assert client.get("/openapi.json").status_code == 401

    headers = _basic("docs-user", "docs-secret")
    docs = client.get("/docs", headers=headers)
    assert docs.status_code == 200
    assert "swagger" in docs.text.lower() or "openapi" in docs.text.lower()

    redoc = client.get("/redoc", headers=headers)
    assert redoc.status_code == 200

    openapi = client.get("/openapi.json", headers=headers)
    assert openapi.status_code == 200
    schema = openapi.json()
    assert schema["info"]["title"] == "InstituteEra API"
    assert "paths" in schema
    assert len(schema["paths"]) > 100
    schemes = schema.get("components", {}).get("securitySchemes", {})
    assert "HTTPBearer" in schemes
    assert schemes["HTTPBearer"]["scheme"] == "bearer"


def test_docs_wrong_password_rejected(client: TestClient, monkeypatch):
    _production_env(monkeypatch)
    monkeypatch.setenv("DOCS_BASIC_AUTH_USERNAME", "docs-user")
    monkeypatch.setenv("DOCS_BASIC_AUTH_PASSWORD", "docs-secret")
    get_settings.cache_clear()
    assert client.get("/docs", headers=_basic("docs-user", "wrong")).status_code == 401


def test_production_without_docs_credentials_returns_503(client: TestClient, monkeypatch):
    _production_env(monkeypatch)
    monkeypatch.setenv("DOCS_BASIC_AUTH_USERNAME", "")
    monkeypatch.setenv("DOCS_BASIC_AUTH_PASSWORD", "")
    get_settings.cache_clear()
    assert client.get("/docs").status_code == 503
    assert client.get("/openapi.json").status_code == 503


def test_local_without_docs_credentials_allows_docs(client: TestClient, monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DOCS_BASIC_AUTH_USERNAME", "")
    monkeypatch.setenv("DOCS_BASIC_AUTH_PASSWORD", "")
    get_settings.cache_clear()
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_openapi_still_includes_registered_v1_and_legacy_prefixes(client: TestClient, monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    get_settings.cache_clear()
    app.openapi_schema = None
    paths = set(client.get("/openapi.json").json()["paths"])
    assert "/api/v1/auth/login" in paths
    assert any(p.startswith("/api/v1/school-admin") for p in paths)
    assert any(p.startswith("/api/v1/super-admin") for p in paths)
    # Legacy stacks remain registered.
    assert any(p.startswith("/api/") for p in paths)


def test_unhandled_exception_returns_json_500_with_message():
    """Catch-all handler must surface the real error for the admin panel."""

    @app.get("/__test_unhandled_boom__")
    def _boom():
        raise RuntimeError("admission boom detail")

    try:
        with TestClient(app, raise_server_exceptions=False) as tc:
            response = tc.get("/__test_unhandled_boom__", headers={"X-Request-ID": "test-req-1"})
        assert response.status_code == 500
        body = response.json()
        assert body["error"] is True
        assert body["code"] == 500
        assert body["type"] == "RuntimeError"
        assert "admission boom detail" in body["message"]
        assert body["path"] == "/__test_unhandled_boom__"
        assert response.headers.get("X-Request-ID") == "test-req-1"
    finally:
        app.router.routes = [
            r for r in app.router.routes if getattr(r, "path", None) != "/__test_unhandled_boom__"
        ]
