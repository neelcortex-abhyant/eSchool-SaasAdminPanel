"""Offline tests: production refuses insecure SESSION_SECRET defaults."""

from __future__ import annotations

import pytest

from app.core.config import (
    DEV_SESSION_SECRET,
    MIN_PRODUCTION_SESSION_SECRET_LEN,
    Settings,
    get_settings,
)


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_local_allows_empty_session_secret_and_uses_dev_fallback(monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("APP_DEBUG", "true")
    monkeypatch.delenv("SESSION_SECRET", raising=False)
    settings = Settings(_env_file=None)
    assert settings.effective_session_secret == DEV_SESSION_SECRET
    assert settings.production_session_secret_error() is None


def test_production_rejects_missing_session_secret(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_DEBUG", "false")
    monkeypatch.delenv("SESSION_SECRET", raising=False)
    with pytest.raises(Exception, match="SESSION_SECRET is required"):
        Settings(_env_file=None)


def test_production_rejects_dev_default(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_DEBUG", "false")
    monkeypatch.setenv("SESSION_SECRET", DEV_SESSION_SECRET)
    with pytest.raises(Exception, match="insecure development default"):
        Settings(_env_file=None)


def test_production_rejects_short_session_secret(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_DEBUG", "false")
    monkeypatch.setenv("SESSION_SECRET", "short-secret")
    with pytest.raises(Exception, match="too short"):
        Settings(_env_file=None)


def test_production_accepts_long_random_session_secret(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_DEBUG", "false")
    secret = "a" * MIN_PRODUCTION_SESSION_SECRET_LEN
    monkeypatch.setenv("SESSION_SECRET", secret)
    settings = Settings(_env_file=None)
    assert settings.effective_session_secret == secret
    assert settings.production_session_secret_error() is None


def test_production_rejects_debug_true(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_DEBUG", "true")
    monkeypatch.setenv("SESSION_SECRET", "b" * MIN_PRODUCTION_SESSION_SECRET_LEN)
    with pytest.raises(Exception, match="APP_DEBUG"):
        Settings(_env_file=None)


def test_s3_env_aliases_populate_document_fields(monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("APP_DEBUG", "true")
    monkeypatch.delenv("SESSION_SECRET", raising=False)
    monkeypatch.setenv("DOCUMENT_STORAGE_BACKEND", "s3")
    monkeypatch.setenv("S3_BUCKET_NAME", "instituteera-documents")
    monkeypatch.setenv("S3_ENDPOINT_URL", "https://example.r2.cloudflarestorage.com")
    monkeypatch.setenv("S3_ACCESS_KEY_ID", "akid")
    monkeypatch.setenv("S3_SECRET_ACCESS_KEY", "secret")
    monkeypatch.setenv("S3_REGION", "auto")
    settings = Settings(_env_file=None)
    assert settings.document_s3_bucket == "instituteera-documents"
    assert settings.document_s3_endpoint_url.endswith("r2.cloudflarestorage.com")
    assert settings.document_s3_access_key_id == "akid"
    assert settings.document_s3_secret_access_key.get_secret_value() == "secret"
    assert settings.document_storage_configured is True


def test_smtp_from_email_alias(monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("APP_DEBUG", "true")
    monkeypatch.delenv("SESSION_SECRET", raising=False)
    monkeypatch.setenv("SMTP_FROM_EMAIL", "noreply@instituteera.com")
    monkeypatch.setenv("SMTP_FROM_NAME", "InstituteEra")
    settings = Settings(_env_file=None)
    assert settings.smtp_from == "noreply@instituteera.com"
    assert settings.smtp_from_name == "InstituteEra"
