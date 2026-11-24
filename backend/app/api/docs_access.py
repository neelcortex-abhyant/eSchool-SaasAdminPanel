"""Protected OpenAPI documentation routes (/docs, /redoc, /openapi.json).

Uses HTTP Basic credentials from environment variables. Does not alter
application API authentication (opaque Bearer session tokens).
"""

from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from app.core.config import Settings, get_settings

_basic = HTTPBasic(auto_error=False)

DOCS_UNAVAILABLE_DETAIL = (
    "API documentation is unavailable. Set DOCS_BASIC_AUTH_USERNAME and "
    "DOCS_BASIC_AUTH_PASSWORD."
)


def _configured_docs_credentials(settings: Settings) -> tuple[str, str] | None:
    user = (settings.docs_basic_auth_username or "").strip()
    password = (settings.docs_basic_auth_password.get_secret_value() or "").strip()
    if user and password:
        return user, password
    return None


def require_docs_access(
    credentials: Annotated[HTTPBasicCredentials | None, Depends(_basic)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """Gate documentation endpoints.

    - Credentials configured → require matching HTTP Basic.
    - Production without credentials → 503 (never leave docs open).
    - Non-production without credentials → allow (local/dev DX).
    """
    configured = _configured_docs_credentials(settings)
    if configured is None:
        if (settings.app_env or "").strip().lower() == "production":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=DOCS_UNAVAILABLE_DETAIL,
            )
        return

    expected_user, expected_password = configured
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Basic"},
        )
    user_ok = secrets.compare_digest(credentials.username, expected_user)
    pass_ok = secrets.compare_digest(credentials.password, expected_password)
    if not (user_ok and pass_ok):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid documentation credentials",
            headers={"WWW-Authenticate": "Basic"},
        )


def register_protected_docs(app: FastAPI) -> None:
    """Mount /docs, /redoc, and /openapi.json behind require_docs_access."""

    @app.get("/openapi.json", include_in_schema=False)
    async def openapi_json(_: Annotated[None, Depends(require_docs_access)]):
        return JSONResponse(app.openapi())

    @app.get("/docs", include_in_schema=False, response_class=HTMLResponse)
    async def swagger_ui(_: Annotated[None, Depends(require_docs_access)]):
        return get_swagger_ui_html(
            openapi_url="/openapi.json",
            title=f"{app.title} — Docs",
            swagger_ui_parameters={"persistAuthorization": True},
        )

    @app.get("/redoc", include_in_schema=False, response_class=HTMLResponse)
    async def redoc_ui(_: Annotated[None, Depends(require_docs_access)]):
        return get_redoc_html(openapi_url="/openapi.json", title=f"{app.title} — ReDoc")
