"""CORS policy (run with --noconftest; no database, no app.main import)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app.core.cors import cors_middleware_kwargs, safe_origin_regex

TRUSTED = "https://instituteera.com"
PATH = "/api/v1/school-admin/payroll/process"


def _client(origins: str, regex: str = "") -> TestClient:
    settings = SimpleNamespace(
        cors_origins=[o.strip() for o in origins.split(",") if o.strip()], cors_origin_regex=regex
    )
    app = FastAPI()
    app.add_middleware(CORSMiddleware, **cors_middleware_kwargs(settings))

    @app.post(PATH)
    def process():
        return {"ok": True}

    return TestClient(app)


def _preflight(client: TestClient, origin: str, headers: str = "authorization,content-type,idempotency-key"):
    return client.options(PATH, headers={
        "Origin": origin,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": headers,
    })


def test_trusted_origin_preflight_allows_required_headers_with_credentials():
    r = _preflight(_client(TRUSTED), TRUSTED)
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == TRUSTED
    assert r.headers["access-control-allow-credentials"] == "true"
    allowed = r.headers["access-control-allow-headers"].lower()
    for h in ("authorization", "content-type", "idempotency-key"):
        assert h in allowed


def test_authorization_and_content_type_preflight():
    r = _preflight(_client(TRUSTED), TRUSTED, headers="authorization,content-type")
    assert r.status_code == 200


def test_untrusted_netlify_origin_rejected():
    client = _client(TRUSTED)
    r = _preflight(client, "https://attacker-site.netlify.app")
    assert r.status_code == 400
    assert "access-control-allow-origin" not in r.headers
    simple = client.post(PATH, headers={"Origin": "https://attacker-site.netlify.app"})
    # Starlette always adds Allow-Credentials to simple responses; browsers only
    # expose a cross-origin response when Allow-Origin matches, and it is absent.
    assert "access-control-allow-origin" not in simple.headers


def test_actual_request_from_trusted_origin_gets_credentials_headers():
    r = _client(TRUSTED).post(PATH, headers={"Origin": TRUSTED})
    assert r.headers["access-control-allow-origin"] == TRUSTED
    assert r.headers["access-control-allow-credentials"] == "true"


def test_wildcard_origin_dropped_because_credentials():
    client = _client("*," + TRUSTED)
    assert _preflight(client, "https://anything.example").status_code == 400
    assert _preflight(client, TRUSTED).status_code == 200


def test_explicit_anchored_preview_regex_allows_only_that_site():
    regex = r"^https://deploy-preview-[0-9]+--mysite\.netlify\.app$"
    client = _client(TRUSTED, regex)
    assert _preflight(client, "https://deploy-preview-12--mysite.netlify.app").status_code == 200
    assert _preflight(client, "https://deploy-preview-12--evil.netlify.app").status_code == 400


@pytest.mark.parametrize(
    "pattern",
    [
        r"https://.*\.netlify\.app$",      # old broad pattern, unanchored
        r"^https://.*\.netlify\.app$",     # open wildcard
        r"^https://.+\.netlify\.app$",
        r"^https://[^/]+\.netlify\.app$",
        r"^http://site\.netlify\.app$",    # not https
        r"^https://site\.netlify\.app",    # no end anchor
        r"^https://(unclosed$",
    ],
)
def test_unsafe_regex_is_ignored(pattern):
    assert safe_origin_regex(pattern) is None
    assert _preflight(_client(TRUSTED, pattern), "https://evil.netlify.app").status_code == 400


def test_no_regex_by_default():
    assert safe_origin_regex("") is None
    assert cors_middleware_kwargs(SimpleNamespace(cors_origins=[TRUSTED], cors_origin_regex=""))["allow_origin_regex"] is None
