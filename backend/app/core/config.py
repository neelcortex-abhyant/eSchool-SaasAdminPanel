from __future__ import annotations

from functools import lru_cache

from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Insecure local-only default. Production must never boot with this value.
DEV_SESSION_SECRET = "dev-session-secret"
# Minimum entropy for production cookie/session signing (itsdangerous).
MIN_PRODUCTION_SESSION_SECRET_LEN = 32


class Settings(BaseSettings):
    """Application settings — single Neon PostgreSQL database for all APIs.

    NEON_DATABASE_URL is required for runtime. Legacy MySQL and SQLite are removed.
    School isolation is logical (school_id), not physical (separate databases).
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)

    app_name: str = "eSchool SaaS"
    app_env: str = "local"
    app_debug: bool = True
    # Comma-separated browser origins for admin + student web local/dev.
    frontend_origin: str = (
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:3001,http://127.0.0.1:3001"
    )
    # Optional anchored regex for preview origins (e.g. one Netlify site's deploy
    # previews). Empty = only FRONTEND_ORIGIN. Validated in app/core/cors.py.
    cors_origin_regex: str = ""
    # Empty default: local/dev may still use DEV_SESSION_SECRET via env or tests.
    # Production refuses empty, the known insecure default, and short secrets.
    session_secret: str = Field(default="")
    session_lifetime_minutes: int = 120
    log_level: str = "INFO"

    redis_url: str = "redis://127.0.0.1:6380/0"
    app_url: str = "https://eschool-saas.wrteam.me"
    # Base hostname for default school subdomains (prefix.base).
    # When blank, the hostname of APP_URL is used (no hardcoded alternate base).
    school_base_domain: str = ""
    # NEVER true in production. create_schema is unit-test only.
    allow_ddl: bool = False
    pool_size: int = 5
    max_overflow: int = 10
    # Seconds to wait for a new Postgres connection before failing (a suspended Neon
    # compute or an unreachable host then fails fast instead of hanging the request).
    db_connect_timeout_seconds: int = 10
    # Proxies in front of the app that append to X-Forwarded-For (used by rate
    # limits to find the real client). 0 = use the socket peer. Render alone = 1;
    # Netlify proxy (forwarding x-forwarded-for) + Render = 2.
    trusted_proxy_hops: int = 0

    # Single Neon PostgreSQL for /api/v1 + legacy /api/student|admin|...
    neon_database_url: str = ""
    # Optional isolated Postgres URL for pytest (never the live app DB).
    test_database_url: str = ""
    v1_session_ttl_minutes: int = 10080
    # If set, matching existing v1_users.email is promoted to super_admin on startup.
    # Does not create users; never accept role from public signup.
    v1_super_admin_email: str = ""

    # Razorpay. One deployment uses one key pair: test processes use rzp_test_
    # key ids, and production uses rzp_live_. The secret and webhook secret stay
    # on the server. Order creation does not read the webhook secret.
    razorpay_key_id: str = ""
    razorpay_key_secret: SecretStr = SecretStr("")
    razorpay_webhook_secret: SecretStr = SecretStr("")
    razorpay_currency: str = "INR"

    # Outgoing mail for School Admin invitations and password resets. Mail is
    # only sent when smtp_host, smtp_from and admin_reset_url are all set.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    # Prefer SMTP_FROM; SMTP_FROM_EMAIL is accepted as an alias.
    smtp_from: str = Field(
        default="",
        validation_alias=AliasChoices("SMTP_FROM", "SMTP_FROM_EMAIL", "smtp_from"),
    )
    smtp_from_name: str = Field(
        default="",
        validation_alias=AliasChoices("SMTP_FROM_NAME", "smtp_from_name"),
    )
    # STARTTLS on smtp_port (587). Set smtp_use_ssl for implicit TLS (465) instead.
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    # Admin panel page that accepts ?token=. Never taken from the client request.
    admin_reset_url: str = ""
    password_reset_ttl_minutes: int = 60
    invite_ttl_minutes: int = 4320

    # Teacher/staff private document storage. Default ``none`` → uploads return 503
    # until backend=local and DOCUMENT_STORAGE_PATH point at a private directory.
    # Dual-backend deployments should use backend=s3 (S3-compatible: AWS/R2/MinIO).
    document_storage_backend: str = "none"
    document_storage_path: str = ""
    # DOCUMENT_S3_* preferred; plain S3_* aliases accepted for ops checklists.
    document_s3_bucket: str = Field(
        default="",
        validation_alias=AliasChoices("DOCUMENT_S3_BUCKET", "S3_BUCKET_NAME", "document_s3_bucket"),
    )
    document_s3_region: str = Field(
        default="auto",
        validation_alias=AliasChoices("DOCUMENT_S3_REGION", "S3_REGION", "document_s3_region"),
    )
    document_s3_endpoint_url: str = Field(
        default="",
        validation_alias=AliasChoices(
            "DOCUMENT_S3_ENDPOINT_URL", "S3_ENDPOINT_URL", "document_s3_endpoint_url"
        ),
    )
    document_s3_access_key_id: str = Field(
        default="",
        validation_alias=AliasChoices(
            "DOCUMENT_S3_ACCESS_KEY_ID", "S3_ACCESS_KEY_ID", "document_s3_access_key_id"
        ),
    )
    document_s3_secret_access_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices(
            "DOCUMENT_S3_SECRET_ACCESS_KEY",
            "S3_SECRET_ACCESS_KEY",
            "document_s3_secret_access_key",
        ),
    )
    document_s3_prefix: str = Field(
        default="documents",
        validation_alias=AliasChoices("DOCUMENT_S3_PREFIX", "S3_PREFIX", "document_s3_prefix"),
    )
    document_max_image_bytes: int = 5_242_880
    document_max_file_bytes: int = 10_485_760
    # Optional deploy provenance (set by CI/ops; never a secret).
    release_git_sha: str = ""

    # HTTP Basic credentials protecting /docs, /redoc, /openapi.json.
    # In production both must be set or documentation endpoints return 503.
    # Outside production, empty credentials leave docs open for local DX.
    docs_basic_auth_username: str = ""
    docs_basic_auth_password: SecretStr = SecretStr("")

    # Fernet key for school integration secrets at rest. Empty → encrypt ops return 503.
    school_secrets_key: SecretStr = SecretStr("")
    # Local directory for Super Admin backup artifacts. Empty → backup create returns 503.
    backup_storage_path: str = ""
    backup_retention_days: int = 30
    # Must be true to accept restore requests (records the request; does not drop Neon).
    allow_backup_restore: bool = False

    # Transport GPS breadcrumb hint for expires_at on new points. Purged by the API scheduler.
    gps_retention_days: int = 90
    # Background jobs inside the API process: subscription expiry and GPS retention.
    enable_background_jobs: bool = True
    background_jobs_interval_seconds: int = 3600

    # Firebase Cloud Messaging (HTTP v1). Prefer FIREBASE_SERVICE_ACCOUNT_JSON
    # (full service-account JSON). Alternately set project/client/private_key.
    # system_settings.firebase_private_key is only a short configured flag (255 chars).
    firebase_service_account_json: str = ""
    firebase_project_id: str = ""
    firebase_client_email: str = ""
    firebase_private_key: SecretStr = SecretStr("")
    # Public API origin used in Flutter chat attachment URLs. Empty → production hostname.
    public_api_url: str = ""
    # Optional Laravel Reverb / Pusher HTTP API. Empty → chat stays on HTTP poll.
    reverb_host: str = ""
    reverb_app_id: str = ""
    reverb_app_key: str = ""
    reverb_app_secret: SecretStr = SecretStr("")

    @property
    def is_production(self) -> bool:
        return (self.app_env or "").strip().lower() == "production"

    @property
    def effective_session_secret(self) -> str:
        """Secret used for legacy signed admin cookies (itsdangerous).

        Opaque v1 Bearer tokens are hashed (SHA-256) into ``auth_sessions`` and do
        not depend on this value. Rotating SESSION_SECRET invalidates signed
        cookie sessions only.
        """
        value = (self.session_secret or "").strip()
        if value:
            return value
        if self.is_production:
            return ""
        return DEV_SESSION_SECRET

    @property
    def mail_configured(self) -> bool:
        return bool(self.smtp_host.strip() and self.smtp_from.strip() and self.admin_reset_url.strip())

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.frontend_origin.split(",") if origin.strip()]

    @property
    def neon_configured(self) -> bool:
        return bool((self.neon_database_url or "").strip())

    @property
    def document_storage_configured(self) -> bool:
        backend = (self.document_storage_backend or "").strip().lower()
        if backend == "local":
            return bool((self.document_storage_path or "").strip())
        if backend == "s3":
            return bool(
                (self.document_s3_bucket or "").strip()
                and (self.document_s3_access_key_id or "").strip()
                and (self.document_s3_secret_access_key.get_secret_value() or "").strip()
            )
        return False

    @property
    def school_secrets_configured(self) -> bool:
        key = (self.school_secrets_key.get_secret_value() or "").strip()
        if not key:
            return False
        try:
            from cryptography.fernet import Fernet

            Fernet(key.encode("utf-8"))
        except Exception:
            return False
        return True

    @property
    def backup_storage_configured(self) -> bool:
        return bool((self.backup_storage_path or "").strip())

    @property
    def resolved_school_base_domain(self) -> str:
        """Hostname used to build default school subdomains."""
        explicit = (self.school_base_domain or "").strip().lower().rstrip(".")
        if explicit:
            return explicit
        from urllib.parse import urlparse

        host = (urlparse(self.app_url).hostname or "").strip().lower().rstrip(".")
        return host

    @property
    def school_base_domain_problem(self) -> str | None:
        """Why the resolved base domain must not be used for school hostnames, or None.

        Production must never build ``<slug>.localhost``, ``<slug>.<vendor demo host>``
        or ``<slug>.<hosting provider host>``. Outside production only an empty base
        is refused, so local development can keep ``localhost``.
        """
        base = self.resolved_school_base_domain
        if not base:
            return "School base domain is not configured (set SCHOOL_BASE_DOMAIN)"
        if not self.is_production:
            return None
        if "." not in base:
            return f"School base domain {base!r} is not a public domain (set SCHOOL_BASE_DOMAIN)"
        for blocked in _NON_PRODUCTION_BASE_SUFFIXES:
            if base == blocked or base.endswith("." + blocked):
                return f"School base domain {base!r} is not allowed in production (set SCHOOL_BASE_DOMAIN)"
        return None

    def production_session_secret_error(self) -> str | None:
        """Client-safe reason production must not boot, or None when SESSION_SECRET is OK."""
        if not self.is_production:
            return None
        value = (self.session_secret or "").strip()
        if not value:
            return (
                "SESSION_SECRET is required in production "
                f"(min {MIN_PRODUCTION_SESSION_SECRET_LEN} random characters)."
            )
        if value == DEV_SESSION_SECRET:
            return "SESSION_SECRET must not use the insecure development default in production."
        if len(value) < MIN_PRODUCTION_SESSION_SECRET_LEN:
            return (
                "SESSION_SECRET is too short for production "
                f"(min {MIN_PRODUCTION_SESSION_SECRET_LEN} characters)."
            )
        return None

    @model_validator(mode="after")
    def _reject_insecure_production_secrets(self) -> Settings:
        problem = self.production_session_secret_error()
        if problem is not None:
            raise ValueError(problem)
        if self.is_production and self.app_debug:
            raise ValueError("APP_DEBUG must be false in production.")
        return self


# Hosts that must never be the base of a production school hostname.
_NON_PRODUCTION_BASE_SUFFIXES = (
    "localhost",
    "local",
    "test",
    "example.com",
    "wrteam.me",
    "onrender.com",
    "netlify.app",
)


@lru_cache
def get_settings() -> Settings:
    return Settings()
