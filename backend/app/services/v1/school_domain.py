"""School Admin custom-domain settings (contract: SCHOOL_DOMAINS_API_CONTRACT.md §6).

Uses existing ``schools.domain`` / ``domain_type`` / ``domain_verified`` columns.
Verification token is derived (HMAC) so no extra columns are required for deploy.
DNS checks use Cloudflare DNS-over-HTTPS (no extra Python dependency).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.tables import School
from app.services.v1.school_academics import AcademicError

_HOST_RE = re.compile(
    r"^(?=.{1,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)(?:\.(?!-)[a-z0-9-]{1,63}(?<!-))+$"
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _owned_school(db: Session, school_id: int) -> School:
    row = db.get(School, school_id)
    if row is None or getattr(row, "deleted_at", None) is not None:
        raise AcademicError(404, "School not found")
    return row


def _base_domain() -> str:
    settings = get_settings()
    problem = settings.school_base_domain_problem
    if problem:
        raise AcademicError(500, problem)
    return settings.resolved_school_base_domain


def _slug_from_school(school: School, base: str) -> str:
    host = (school.domain or "").strip().lower().rstrip(".")
    if not host:
        return ""
    suffix = "." + base.lower()
    if host.endswith(suffix):
        return host[: -len(suffix)]
    # custom domain: derive a display slug from the left-most label
    return host.split(".", 1)[0]


def _verification_token(school_id: int, custom_domain: str) -> str:
    secret = get_settings().effective_session_secret or "dev-session-secret"
    digest = hmac.new(
        secret.encode("utf-8"),
        f"{school_id}:{custom_domain.lower()}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:24]
    return f"eschool-verify-{digest}"


def _domain_status(school: School) -> str:
    dtype = (school.domain_type or "").strip().lower()
    if dtype == "custom":
        return "verified" if int(school.domain_verified or 0) == 1 else "pending"
    if dtype == "default" and (school.domain or "").strip():
        return "not_started"
    return "not_started"


def _settings_payload(
    school: School,
    *,
    last_checked_at: str | None = None,
    last_error: str | None = None,
) -> dict[str, Any]:
    base = _base_domain()
    slug = _slug_from_school(school, base)
    dtype = (school.domain_type or "default").strip().lower() or "default"
    custom = (school.domain or "").strip().lower() if dtype == "custom" else None
    if custom == "":
        custom = None
    default_url = f"https://{slug}.{base}" if slug else None
    verification = None
    if custom:
        token = _verification_token(school.id, custom)
        verification = {
            "txt_name": f"_eschool-verify.{custom}",
            "txt_value": token,
            "cname_name": custom,
            "cname_target": f"{slug}.{base}" if slug else base,
        }
    return {
        "slug": slug,
        "default_url": default_url,
        "domain_type": "custom" if dtype == "custom" else "default",
        "custom_domain": custom,
        "domain_status": _domain_status(school),
        "verification": verification,
        "last_checked_at": last_checked_at,
        "last_error": last_error,
    }


def get_domain_settings(db: Session, school_id: int) -> dict[str, Any]:
    return _settings_payload(_owned_school(db, school_id))


def _normalize_custom_domain(raw: str | None) -> str | None:
    if raw is None:
        return None
    value = str(raw).strip().lower()
    if not value:
        return None
    value = value.removeprefix("https://").removeprefix("http://").split("/")[0].split(":")[0]
    value = value.strip(".").lower()
    if not _HOST_RE.match(value):
        raise AcademicError(422, "custom_domain must be a valid hostname")
    if value.endswith(".localhost") or value == "localhost":
        raise AcademicError(422, "custom_domain cannot use localhost")
    for blocked in ("onrender.com", "netlify.app", "example.com"):
        if value == blocked or value.endswith("." + blocked):
            raise AcademicError(422, f"custom_domain cannot use {blocked}")
    base = _base_domain().lower()
    if value == base or value.endswith("." + base):
        raise AcademicError(422, "custom_domain cannot be on the platform base domain")
    return value


def set_custom_domain(db: Session, school_id: int, custom_domain: str | None) -> dict[str, Any]:
    school = _owned_school(db, school_id)
    base = _base_domain()
    normalized = _normalize_custom_domain(custom_domain)
    if normalized is None:
        # Clear custom domain → restore default subdomain host if we can derive a slug.
        slug = _slug_from_school(school, base)
        if not slug and school.name:
            slug = re.sub(r"[^a-z0-9]+", "-", school.name.lower()).strip("-")[:40]
        if slug:
            school.domain = f"{slug}.{base}"
            school.domain_type = "default"
            school.domain_verified = 1
        else:
            school.domain = None
            school.domain_type = "default"
            school.domain_verified = 0
    else:
        clash = db.scalar(
            select(School.id).where(
                School.id != school_id,
                School.deleted_at.is_(None),
                func.lower(func.btrim(School.domain)) == normalized,
            )
        )
        if clash is not None:
            raise AcademicError(409, "This custom domain is already used by another school.")
        school.domain = normalized
        school.domain_type = "custom"
        school.domain_verified = 0
    school.updated_at = _utcnow()
    db.add(school)
    db.commit()
    db.refresh(school)
    return _settings_payload(school)


def _doh_json(name: str, rtype: str) -> dict[str, Any]:
    query = urllib.parse.urlencode({"name": name, "type": rtype})
    req = urllib.request.Request(
        f"https://cloudflare-dns.com/dns-query?{query}",
        headers={"Accept": "application/dns-json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        raise AcademicError(503, "DNS lookup is temporarily unavailable") from exc


def _txt_values(name: str) -> list[str]:
    data = _doh_json(name, "TXT")
    out: list[str] = []
    for ans in data.get("Answer") or []:
        if int(ans.get("type") or 0) != 16:
            continue
        raw = str(ans.get("data") or "").strip().strip('"')
        out.append(raw.replace('" "', "").replace('"', ""))
    return out


def _cname_targets(name: str) -> list[str]:
    data = _doh_json(name, "CNAME")
    out: list[str] = []
    for ans in data.get("Answer") or []:
        if int(ans.get("type") or 0) != 5:
            continue
        out.append(str(ans.get("data") or "").strip().rstrip(".").lower())
    return out


def verify_custom_domain(db: Session, school_id: int) -> dict[str, Any]:
    school = _owned_school(db, school_id)
    if (school.domain_type or "").strip().lower() != "custom" or not (school.domain or "").strip():
        raise AcademicError(422, "No custom domain is configured to verify")
    custom = school.domain.strip().lower()
    base = _base_domain()
    slug = _slug_from_school(school, base)
    expected_txt = _verification_token(school.id, custom)
    expected_cname = f"{slug}.{base}".lower() if slug else base.lower()
    checked_at = _utcnow().isoformat() + "Z"

    txt_ok = expected_txt in _txt_values(f"_eschool-verify.{custom}")
    cname_ok = expected_cname in _cname_targets(custom)

    if txt_ok and cname_ok:
        school.domain_verified = 1
        school.updated_at = _utcnow()
        db.add(school)
        db.commit()
        db.refresh(school)
        return _settings_payload(school, last_checked_at=checked_at, last_error=None)

    errors = []
    if not txt_ok:
        errors.append("The TXT record wasn't found yet")
    if not cname_ok:
        errors.append(f"CNAME must point to {expected_cname}")
    # Keep pending; do not flip to failed automatically in this synchronous check.
    school.domain_verified = 0
    school.updated_at = _utcnow()
    db.add(school)
    db.commit()
    db.refresh(school)
    return _settings_payload(
        school,
        last_checked_at=checked_at,
        last_error=". ".join(errors) + ". DNS changes can take up to 48 hours to appear.",
    )
