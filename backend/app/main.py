from __future__ import annotations

import asyncio
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api.admin import router as admin_router
from app.api.admin_writes import router as admin_writes_router
from app.api.deps import ApiError
from app.core.cors import cors_middleware_kwargs
from app.api.docs_access import register_protected_docs
from app.api.mobile import router as mobile_router
from app.api.mobile_portal import router as mobile_portal_router
from app.api.school_logos import router as school_logos_router
from app.api.staff_and_writes import router as staff_and_writes_router
from app.api.staff_transport import router as staff_transport_router
from app.api.student_homework import router as student_homework_router
from app.api.student_study_materials import router as student_study_materials_router
from app.api.student_online_assessments import router as student_online_assessments_router
from app.api.student_offline_exams import router as student_offline_exams_router
from app.api.student_erp_reads import router as student_erp_reads_router
from app.api.student_reads import router as student_reads_router
from app.api.student_web_compat import router as student_web_compat_router
from app.api.teacher_portal import router as teacher_portal_router
from app.api.teacher_staff_flutter import router as teacher_staff_flutter_router
from app.api.stubs import router as stub_router
from app.api.v1.router import router as v1_router
from app.core.config import get_settings
from app.services.v1.school_branches import BranchError

logging.basicConfig(level=getattr(logging, get_settings().log_level.upper(), logging.INFO))
logger = logging.getLogger("eschool")

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Promote V1_SUPER_ADMIN_EMAIL to super_admin if that user already exists."""
    # Register Session before_flush branch_id safety net (Inventory B NOT NULL).
    from app.services.v1 import school_branches as _school_branches  # noqa: F401

    if settings.neon_configured and (settings.v1_super_admin_email or "").strip():
        try:
            from app.core.v1_database import get_v1_session_factory
            from app.services.v1 import auth_service

            db = get_v1_session_factory()()
            try:
                promoted = auth_service.bootstrap_super_admin(db)
                if promoted is not None:
                    logger.info("v1_super_admin_bootstrap email=%s", promoted.email)
            finally:
                db.close()
        except Exception:
            logger.exception("v1_super_admin_bootstrap_failed")
    from app.services.v1.document_storage import storage_config_error

    storage_problem = storage_config_error()
    if storage_problem:
        # Uploads will return 503 until this is fixed; say so at boot, not on first upload.
        logger.warning("document_storage_unavailable reason=%s", storage_problem)
    stop_jobs = asyncio.Event()
    jobs_task = None
    if settings.neon_configured and settings.enable_background_jobs:
        from app.services.v1.background_jobs import background_jobs_loop

        jobs_task = asyncio.create_task(background_jobs_loop(stop_jobs))
    try:
        yield
    finally:
        stop_jobs.set()
        if jobs_task is not None:
            jobs_task.cancel()
            try:
                await jobs_task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="InstituteEra API",
    version="0.1.0",
    description=(
        "InstituteEra school ERP API. "
        "Authenticate via `POST /api/v1/auth/login` and send the opaque session "
        "token as `Authorization: Bearer <token>`. "
        "Interactive docs (`/docs`, `/redoc`) require HTTP Basic credentials "
        "configured via `DOCS_BASIC_AUTH_USERNAME` / `DOCS_BASIC_AUTH_PASSWORD`."
    ),
    # Served via register_protected_docs (HTTP Basic gated).
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)


def custom_openapi():
    """Build OpenAPI schema and document Bearer session auth for Try it out."""
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
    components = schema.setdefault("components", {})
    security_schemes = components.setdefault("securitySchemes", {})
    # HTTPBearer on v1 deps already registers HTTPBearer; enrich description.
    security_schemes["HTTPBearer"] = {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "SessionToken",
        "description": (
            "Opaque session token from POST /api/v1/auth/login "
            "(not a JWT). Use Authorize → Bearer <token>."
        ),
    }
    app.openapi_schema = schema
    return app.openapi_schema


app.openapi = custom_openapi  # type: ignore[method-assign]

# Exact FRONTEND_ORIGIN list + optional anchored CORS_ORIGIN_REGEX; no blanket
# *.netlify.app trust while credentials are allowed (see app/core/cors.py).
app.add_middleware(CORSMiddleware, **cors_middleware_kwargs(settings))


@app.exception_handler(ApiError)
async def api_error_handler(_request: Request, exc: ApiError):
    return JSONResponse(content=exc.payload)


@app.exception_handler(BranchError)
async def branch_error_handler(_request: Request, exc: BranchError):
    """Raised while saving, outside the routes' own error mapping."""
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Catch-all: return JSON 500 with the real error so admin panel can display it.

    Logs the full traceback server-side. Response includes exception type/message and
    request_id so failed admissions (and other 500s) are diagnosable without grepping
    container logs first.
    """
    request_id = getattr(request.state, "request_id", None) or request.headers.get("X-Request-ID")
    logger.exception(
        "unhandled_error request_id=%s method=%s path=%s error_type=%s",
        request_id or "-",
        request.method,
        request.url.path,
        type(exc).__name__,
    )
    headers = {"X-Request-ID": request_id} if request_id else None
    # A database error's text holds the SQL and its values (emails, password hashes).
    message = (
        "Database error. Quote the request id to support."
        if isinstance(exc, SQLAlchemyError)
        else str(exc) or type(exc).__name__
    )
    return JSONResponse(
        status_code=500,
        content={
            "error": True,
            "message": message,
            "code": 500,
            "type": type(exc).__name__,
            "request_id": request_id,
            "path": request.url.path,
            "method": request.method,
        },
        headers=headers,
    )


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    school_code = request.headers.get("school-code") or ""
    started = time.perf_counter()
    request.state.request_id = request_id
    request.state.school_code = school_code
    response: Response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    elapsed_ms = (time.perf_counter() - started) * 1000
    logger.info(
        "request_id=%s school_code=%s method=%s path=%s status=%s elapsed_ms=%.1f",
        request_id,
        school_code or "-",
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
    )
    return response


@app.get("/")
def root():
    """Public API root — discovery links only; no secrets or infrastructure details."""
    current = get_settings()
    return {
        "app": "InstituteEra API",
        "status": "running",
        "environment": current.app_env,
        "message": "InstituteEra backend is operational",
        "health": "/health",
        "readiness": "/health/ready",
        "documentation": "/docs",
    }


@app.get("/health")
def health():
    """Liveness probe — does not open database connections."""
    from app.core.db_urls import safe_url_target

    neon_target = None
    if settings.neon_configured:
        neon_target = safe_url_target(settings.neon_database_url)
    payload = {
        "status": "ok",
        "app": settings.app_name,
        "env": settings.app_env,
        "database": {
            "engine": "postgresql+psycopg",
            "configured": settings.neon_configured,
            "target": neon_target,
            "tenancy": "school_id (single Neon database)",
        },
    }
    sha = (settings.release_git_sha or "").strip()
    if sha:
        payload["release_git_sha"] = sha[:64]
    return payload


@app.get("/ready")
def ready():
    """Readiness: config loaded; Neon URL must be present."""
    checks = {
        "settings": True,
        "allow_ddl": settings.allow_ddl,
        "neon_configured": settings.neon_configured,
    }
    if settings.allow_ddl and settings.app_env == "production":
        return Response(
            content='{"status":"fail","reason":"DDL enabled in production"}',
            media_type="application/json",
            status_code=503,
        )
    if not settings.neon_configured:
        return Response(
            content='{"status":"fail","reason":"NEON_DATABASE_URL not set"}',
            media_type="application/json",
            status_code=503,
        )
    return {"status": "ready", "checks": checks}


@app.get("/health/ready")
def health_ready():
    """Readiness with a real database round trip (SELECT 1).

    Use as the Render health check and as an external keep-warm ping, so a
    sleeping instance or a suspended Neon compute is woken before users sign in.
    Returns 503 when the database cannot be reached. Never returns secrets.
    """
    from sqlalchemy import text

    from app.core.database import get_engine

    if not settings.neon_configured:
        return JSONResponse({"status": "fail", "reason": "database not configured"}, status_code=503)
    started = time.perf_counter()
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        logger.warning("health_ready_db_failed error=%s", type(exc).__name__)
        return JSONResponse({"status": "fail", "reason": "database unreachable"}, status_code=503)
    db_ms = round((time.perf_counter() - started) * 1000, 1)
    return {"status": "ready", "database": "ok", "db_ms": db_ms}


app.include_router(mobile_router, prefix="/api")
app.include_router(student_reads_router, prefix="/api")
app.include_router(school_logos_router, prefix="/api")
app.include_router(mobile_portal_router, prefix="/api")
app.include_router(student_homework_router, prefix="/api")
app.include_router(student_study_materials_router, prefix="/api")
app.include_router(student_online_assessments_router, prefix="/api")
app.include_router(student_offline_exams_router, prefix="/api")
app.include_router(student_erp_reads_router, prefix="/api")
app.include_router(teacher_portal_router, prefix="/api")
app.include_router(teacher_staff_flutter_router, prefix="/api")
app.include_router(staff_and_writes_router, prefix="/api")
app.include_router(staff_transport_router, prefix="/api")
app.include_router(student_web_compat_router, prefix="/api")
app.include_router(stub_router, prefix="/api")
app.include_router(admin_router, prefix="/api/admin")
app.include_router(admin_writes_router, prefix="/api/admin")
app.include_router(v1_router)

register_protected_docs(app)

