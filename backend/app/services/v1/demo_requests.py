"""Public marketing demo-request intake (platform-wide, not school-scoped)."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.exc import ProgrammingError, OperationalError
from sqlalchemy.orm import Session

from app.models.tables import DemoRequest
from app.services.v1.school_academics import AcademicError


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def create_demo_request(db: Session, body: dict) -> dict:
    name = str(body.get("name") or "").strip()
    school_name = str(body.get("school_name") or "").strip()
    email = str(body.get("email") or "").strip().lower()
    phone = str(body.get("phone") or "").strip()
    city = (str(body.get("city")).strip() if body.get("city") is not None else "") or None
    message = (str(body.get("message")).strip() if body.get("message") is not None else "") or None
    students_raw = body.get("students")
    students: int | None
    if students_raw is None or students_raw == "":
        students = None
    else:
        try:
            students = int(students_raw)
        except (TypeError, ValueError) as exc:
            raise AcademicError(422, "students must be a whole number") from exc
        if students < 0 or students > 999_999:
            raise AcademicError(422, "students must be between 0 and 999999")

    if len(name) < 2:
        raise AcademicError(422, "name is required")
    if len(school_name) < 2:
        raise AcademicError(422, "school_name is required")
    if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
        raise AcademicError(422, "email is invalid")
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) < 7 or len(digits) > 15:
        raise AcademicError(422, "phone is invalid")
    if message is not None and len(message) > 1000:
        raise AcademicError(422, "message must be at most 1000 characters")

    row = DemoRequest(
        name=name[:255],
        school_name=school_name[:255],
        email=email[:255],
        phone=phone[:64],
        city=(city[:80] if city else None),
        students=students,
        message=message,
        status="new",
        created_at=_utcnow(),
        updated_at=_utcnow(),
    )
    db.add(row)
    try:
        db.commit()
    except (ProgrammingError, OperationalError) as exc:
        db.rollback()
        raise AcademicError(
            503,
            "Demo requests are not available yet (database table pending migration).",
        ) from exc
    db.refresh(row)
    return {
        "id": row.id,
        "status": row.status,
        "message": "Demo request received.",
    }
