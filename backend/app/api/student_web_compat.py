"""Student-web routes that were still Laravel contract stubs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional, Tuple

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy.orm import Session

from app.api.deps import central_db, require_student_user, require_tenant_user
from app.core.config import get_settings
from app.core.responses import fail, ok
from app.core.security import utcnow
from app.models.tables import ClassSection, School, SchoolIntegrationSecret, Student, User
from app.services import mobile_live_tracking as tracking
from app.services import mobile_portal as portal
from app.services.mobile_auth import find_school, user_roles, validation_error
from sqlalchemy import select

router = APIRouter(tags=["student-web-compat"])

BACKEND_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = BACKEND_ROOT / "data"


def _append_jsonl(path: Path, event: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, default=str) + "\n")


@router.get("/system-settings")
async def system_settings(
    school_code: Optional[str] = Query(default=None),
    central: Session = Depends(central_db),
):
    from app.api.student_reads import _system_settings_map

    settings = _system_settings_map(central)
    school = find_school(central, school_code) if school_code else None
    logo = (school.logo if school is not None else "") or settings.get("horizontal_logo", "") or settings.get("logo", "")
    data = {
        "vertical_logo": settings.get("vertical_logo", "") or logo,
        "horizontal_logo": logo,
        "favicon": settings.get("favicon", "") or logo,
        "student_web_background_image": settings.get("student_web_background_image", ""),
        "theme_color": settings.get("theme_color", "") or "#1D4ED8",
        "student_parent_privacy_policy": settings.get("student_parent_privacy_policy", ""),
        "student_terms_condition": settings.get("student_terms_condition", ""),
        "student_web_maintenance": settings.get("web_maintenance", "0"),
        "system_name": (school.name if school is not None else "") or settings.get("system_name", ""),
        "tag_line": (school.tagline if school is not None else "") or settings.get("tag_line", ""),
    }
    return ok("Data Fetched Successfully", data)


@router.get("/student/web-sliders")
async def student_web_sliders(
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, _user, school = tenant
    return portal.list_sliders(db, school.id)


@router.post("/class-section/teachers")
async def class_section_teachers(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    class_section_id = await _class_section_id(request)
    if class_section_id is None:
        return validation_error("The class section id field is required.")
    section = db.get(ClassSection, class_section_id)
    if section is None or section.deleted_at is not None:
        return fail("Class section not found", code=404)
    student = _student_for_section(db, school, user, class_section_id)
    if student is None:
        return fail("Unauthorized Access", code=403)
    return portal.list_teachers_for_child(db, school, student)


@router.get("/student/transportation/live-tracking")
async def student_transportation_live_tracking(
    user_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    return tracking.student_live_tracking(db, school, user, user_id)


@router.get("/transportation/live-tracking/session")
async def transportation_live_tracking_session(
    x_tracking_token: Optional[str] = Header(default=None, alias="X-Tracking-Token"),
    central: Session = Depends(central_db),
):
    return tracking.tracking_session(central, x_tracking_token)


@router.post("/subscription/webhook/razorpay")
async def subscription_webhook_razorpay(
    request: Request,
    db: Session = Depends(central_db),
):
    from app.services.v1.payment_order_service import PaymentOrderError
    from app.services.v1.payment_verification_service import process_razorpay_webhook

    raw_body = await request.body()
    try:
        outcome = process_razorpay_webhook(
            db,
            raw_body=raw_body,
            signature=request.headers.get("x-razorpay-signature", ""),
            event_id=request.headers.get("x-razorpay-event-id", ""),
            settings=get_settings(),
        )
    except PaymentOrderError as exc:
        return JSONResponse({"received": False, "detail": exc.detail}, status_code=exc.status_code)
    if outcome.status_code != 200:
        return JSONResponse({"received": False, "detail": outcome.detail}, status_code=outcome.status_code)
    return {"received": True}


@router.post("/subscription/webhook/stripe")
async def subscription_webhook_stripe(request: Request):
    raw = await request.body()
    try:
        body = json.loads(raw.decode("utf-8") or "{}") if raw else {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        body = {"raw": raw.decode("utf-8", errors="replace") if raw else ""}
    _append_jsonl(
        DATA_DIR / "webhook_events.jsonl",
        {"provider": "stripe-subscription", "at": utcnow().isoformat(), "body": body},
    )
    return {"error": False, "message": "Webhook received", "code": 200, "data": None}


@router.get("/whatsapp/webhook/{schoolCode}")
async def whatsapp_webhook_verify(
    schoolCode: str,
    request: Request,
    db: Session = Depends(central_db),
):
    school = find_school(db, schoolCode)
    if school is None:
        return PlainTextResponse("Unknown school", status_code=404)
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge")
    expected = _whatsapp_verify_token(db, school.id)
    if mode == "subscribe" and expected and token == expected and challenge:
        return PlainTextResponse(challenge)
    return PlainTextResponse("Verification failed", status_code=403)


@router.post("/whatsapp/webhook/{schoolCode}")
async def whatsapp_webhook_receive(
    schoolCode: str,
    request: Request,
    db: Session = Depends(central_db),
):
    school = find_school(db, schoolCode)
    if school is None:
        return JSONResponse({"error": True, "message": "Unknown school"}, status_code=404)
    raw = await request.body()
    try:
        body = json.loads(raw.decode("utf-8") or "{}") if raw else {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        body = {"raw": raw.decode("utf-8", errors="replace") if raw else ""}
    _append_jsonl(
        DATA_DIR / "whatsapp_webhook_events.jsonl",
        {"school_id": school.id, "school_code": schoolCode, "at": utcnow().isoformat(), "body": body},
    )
    return {"ok": True}


def _whatsapp_verify_token(db: Session, school_id: int) -> str:
    row = db.scalar(
        select(SchoolIntegrationSecret).where(
            SchoolIntegrationSecret.school_id == school_id,
            SchoolIntegrationSecret.provider == "whatsapp_meta",
            SchoolIntegrationSecret.deleted_at.is_(None),
        )
    )
    if row is None or not row.public_config_json:
        return ""
    try:
        public = json.loads(row.public_config_json)
    except json.JSONDecodeError:
        return ""
    if isinstance(public, dict):
        return str(public.get("verify_token") or "").strip()
    return ""


async def _class_section_id(request: Request) -> int | None:
    content_type = (request.headers.get("content-type") or "").lower()
    raw = None
    if "application/json" in content_type:
        try:
            body = await request.json()
        except Exception:
            body = {}
        if isinstance(body, dict):
            raw = body.get("class_section_id")
    else:
        form = await request.form()
        raw = form.get("class_section_id")
    if raw in (None, ""):
        raw = request.query_params.get("class_section_id")
    try:
        return int(raw) if raw not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _student_for_section(db: Session, school: School, user: User, class_section_id: int) -> Student | None:
    roles = user_roles(db, user.id)
    if "Guardian" in roles or "Parent" in roles:
        for child in portal.guardian_children(db, user, school.id):
            if child.class_section_id == class_section_id:
                return child
        return None
    student = portal.student_for_user(db, user, school.id)
    if student is None or student.class_section_id != class_section_id:
        return None
    return student
