"""Unauthenticated public school website lookup (safe fields only)."""

from __future__ import annotations

from sqlalchemy import func
from sqlalchemy.orm import Session

import json

from app.models.tables import (
    School,
    SchoolContentPage,
    SchoolFaq,
    SchoolGalleryItem,
    SchoolIntegrationSecret,
    SchoolSlider,
)
from app.services.v1.school_academics import AcademicError


def _status_label(status: int | None) -> str:
    # Match SCHOOL_DOMAINS_API_CONTRACT.md public payload.
    if status == 0:
        return "inactive"
    if status == 2:
        return "pending_approval"
    return "active"


def _slug_from_domain(domain: str | None, domain_type: str | None) -> str | None:
    if not domain or not str(domain).strip():
        return None
    host = str(domain).strip().lower()
    if domain_type == "custom":
        return host.split(".", 1)[0] or None
    # default / legacy: first label of stored FQDN (or whole value if no dot)
    return host.split(".", 1)[0] or host


def _content_page(db: Session, school_id: int, slug: str) -> dict | None:
    row = (
        db.query(SchoolContentPage)
        .filter(
            SchoolContentPage.school_id == school_id,
            SchoolContentPage.slug == slug,
            SchoolContentPage.deleted_at.is_(None),
        )
        .first()
    )
    if row is None:
        return None
    title = (row.title or "").strip() or None
    body = (row.body or "").strip() or None
    if not title and not body:
        return None
    return {"title": title, "body": body}


def _theme_and_city(db: Session | None, school_id: int) -> tuple[str | None, str | None, str | None]:
    if db is None:
        return None, None, None
    row = (
        db.query(SchoolIntegrationSecret)
        .filter(
            SchoolIntegrationSecret.school_id == school_id,
            SchoolIntegrationSecret.provider == "school_theme",
            SchoolIntegrationSecret.deleted_at.is_(None),
        )
        .first()
    )
    if row is None or not row.public_config_json:
        return None, None, None
    try:
        data = json.loads(row.public_config_json) or {}
    except (TypeError, ValueError):
        return None, None, None
    if not isinstance(data, dict):
        return None, None, None
    city = str(data.get("city") or "").strip() or None
    primary = str(data.get("theme_primary") or "").strip() or None
    secondary = str(data.get("theme_secondary") or "").strip() or None
    return city, primary, secondary


def _public_lists(db: Session | None, school_id: int) -> dict:
    empty = {"faqs": [], "sliders": [], "gallery": [], "privacy_policy": None, "terms_condition": None, "refund_cancellation": None}
    if db is None:
        return empty
    faqs = (
        db.query(SchoolFaq)
        .filter(SchoolFaq.school_id == school_id, SchoolFaq.deleted_at.is_(None), SchoolFaq.status == 1)
        .order_by(SchoolFaq.sort_order.asc(), SchoolFaq.id.asc())
        .all()
    )
    sliders = (
        db.query(SchoolSlider)
        .filter(SchoolSlider.school_id == school_id, SchoolSlider.deleted_at.is_(None), SchoolSlider.status == 1)
        .order_by(SchoolSlider.sort_order.asc(), SchoolSlider.id.asc())
        .all()
    )
    gallery = (
        db.query(SchoolGalleryItem)
        .filter(SchoolGalleryItem.school_id == school_id, SchoolGalleryItem.deleted_at.is_(None))
        .order_by(SchoolGalleryItem.sort_order.asc(), SchoolGalleryItem.id.asc())
        .all()
    )
    return {
        "faqs": [{"question": row.question, "answer": row.answer} for row in faqs],
        "sliders": [{"title": row.title, "image_url": row.image_url, "link_url": row.link_url} for row in sliders],
        "gallery": [{"title": row.title, "image_url": row.image_url} for row in gallery],
        "privacy_policy": _content_page(db, school_id, "privacy_policy"),
        "terms_condition": _content_page(db, school_id, "terms_condition"),
        "refund_cancellation": _content_page(db, school_id, "refund_cancellation"),
    }


def _public_payload(school: School, db: Session | None = None) -> dict:
    domain = (school.domain or "").strip() or None
    domain_type = (school.domain_type or "").strip() or None
    verified = int(school.domain_verified or 0) == 1
    custom_domain = domain if domain_type == "custom" else None
    if domain_type == "custom":
        domain_status = "verified" if verified else "pending"
    elif domain:
        domain_status = "verified" if verified or domain_type in (None, "default") else "pending"
    else:
        domain_status = "not_started"

    return {
        "school_id": school.id,
        "name": school.name,
        "slug": _slug_from_domain(domain, domain_type),
        # Full stored hostname (e.g. "qa-sunrise-1105.schoolsarthi.com"); null when none.
        "hostname": domain.lower() if domain else None,
        "tagline": school.tagline or None,
        "logo": school.logo or None,
        "address": school.address or None,
        "city": _theme_and_city(db, school.id)[0],
        "phone": school.support_phone or None,
        "email": school.support_email or None,
        "theme_primary": _theme_and_city(db, school.id)[1],
        "theme_secondary": _theme_and_city(db, school.id)[2],
        "about": (_content_page(db, school.id, "about_us") or {}).get("body") if db is not None else None,
        "web_content": _content_page(db, school.id, "web_content") if db is not None else None,
        "contact_us": _content_page(db, school.id, "contact_us") if db is not None else None,
        "about_us": _content_page(db, school.id, "about_us") if db is not None else None,
        **_public_lists(db, school.id),
        "admissions_open": True,
        "status": _status_label(school.status),
        "setup_complete": bool(school.provisioned_at),
        "custom_domain": custom_domain,
        "domain_status": domain_status,
    }


def lookup_by_host(db: Session, host: str) -> dict:
    raw = (host or "").strip().lower()
    if not raw:
        raise AcademicError(422, "host is required")
    # Strip scheme/port/path if a full URL was passed.
    if "://" in raw:
        raw = raw.split("://", 1)[1]
    raw = raw.split("/", 1)[0]
    raw = raw.split(":", 1)[0]
    if not raw:
        raise AcademicError(422, "host is required")

    school = (
        db.query(School)
        .filter(
            School.deleted_at.is_(None),
            School.domain.isnot(None),
            func.lower(func.btrim(School.domain)) == raw,
        )
        .first()
    )
    if school is None:
        raise AcademicError(404, "School not found")

    dtype = (school.domain_type or "").strip() or None
    if dtype == "custom" and int(school.domain_verified or 0) != 1:
        raise AcademicError(404, "School not found")

    payload = _public_payload(school, db)
    about = payload.get("about_us") or {}
    if about.get("body"):
        payload["about"] = about["body"]
    elif (payload.get("web_content") or {}).get("body"):
        payload["about"] = payload["web_content"]["body"]
    return payload


def lookup_by_code(db: Session, code: str) -> dict:
    """Lookup by public school ``code`` (tenant identifier), safe fields only."""
    key = (code or "").strip()
    if not key:
        raise AcademicError(422, "code is required")
    school = (
        db.query(School)
        .filter(
            School.deleted_at.is_(None),
            School.code.isnot(None),
            func.lower(func.btrim(School.code)) == key.lower(),
        )
        .first()
    )
    if school is None:
        raise AcademicError(404, "School not found")
    payload = _public_payload(school, db)
    about = payload.get("about_us") or {}
    if about.get("body"):
        payload["about"] = about["body"]
    elif (payload.get("web_content") or {}).get("body"):
        payload["about"] = payload["web_content"]["body"]
    # For code lookup, surface the public code (not admin secrets).
    payload["code"] = school.code
    return payload
