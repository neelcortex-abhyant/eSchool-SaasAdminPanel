"""Private supporting documents attached to specific leave applications."""

from __future__ import annotations

import base64
import binascii
from datetime import datetime
from urllib.parse import quote

from fastapi import Response
from sqlalchemy.orm import Session

from app.models.tables import Leave, LeaveAttachment

MAX_FILES = 5
MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_TOTAL_BYTES = 4 * 1024 * 1024


def _error(status: int, detail: str):
    from app.services.v1.school_academics import AcademicError

    return AcademicError(status, detail)


def validate_files(files: list[tuple[str | None, bytes]]) -> list[dict]:
    from app.services.v1.document_storage import _detect_type, sanitize_filename

    if len(files) > MAX_FILES:
        raise _error(422, f"Attach at most {MAX_FILES} supporting documents.")
    result = []
    total = 0
    for filename, data in files:
        total += len(data)
        if len(data) > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
            raise _error(413, "Supporting documents must total 4 MB or less.")
        content_type, ext = _detect_type(data)
        name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        result.append(
            {
                "filename": sanitize_filename(name) or f"document.{ext}",
                "content_type": content_type,
                "content": data,
            }
        )
    return result


async def read_form_files(form) -> list[dict]:
    files: list[tuple[str | None, bytes]] = []
    total = 0
    for key, value in form.multi_items():
        if not hasattr(value, "read"):
            continue
        if not (
            key in {"file", "files", "attachment", "attachments"}
            or key.startswith(("file[", "files[", "attachment[", "attachments["))
        ):
            raise _error(422, "Unexpected file field.")
        if len(files) >= MAX_FILES:
            raise _error(422, f"Attach at most {MAX_FILES} supporting documents.")
        data = await value.read(MAX_FILE_BYTES + 1)
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            raise _error(413, "Supporting documents must total 4 MB or less.")
        files.append((getattr(value, "filename", None), data))
    return validate_files(files)


def decode_files(items) -> list[dict]:
    if not items:
        return []
    if not isinstance(items, list) or len(items) > MAX_FILES:
        raise _error(422, f"Attach at most {MAX_FILES} supporting documents.")
    files = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("content"), str):
            raise _error(422, "Invalid supporting document.")
        encoded = item["content"]
        if len(encoded) > (MAX_FILE_BYTES + 2) // 3 * 4:
            raise _error(413, "Supporting documents must total 4 MB or less.")
        try:
            data = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error):
            raise _error(422, "Invalid supporting document.") from None
        files.append((str(item.get("filename") or "document"), data))
    return validate_files(files)


def add_files(db: Session, leave: Leave, files: list[dict]) -> None:
    for item in files:
        db.add(
            LeaveAttachment(
                school_id=leave.school_id,
                leave_id=leave.id,
                filename=item["filename"],
                content_type=item["content_type"],
                size_bytes=len(item["content"]),
                content=item["content"],
                created_at=datetime.utcnow(),
            )
        )


def metadata(db: Session, school_id: int, leave_id: int) -> list[dict]:
    rows = (
        db.query(
            LeaveAttachment.id,
            LeaveAttachment.filename,
            LeaveAttachment.content_type,
            LeaveAttachment.size_bytes,
        )
        .filter(LeaveAttachment.school_id == school_id, LeaveAttachment.leave_id == leave_id)
        .order_by(LeaveAttachment.id)
        .all()
    )
    return [
        {
            "id": row.id,
            "title": row.filename,
            "content_type": row.content_type,
            "size_bytes": row.size_bytes,
            "url": f"/api/v1/school-admin/academics/leaves/{leave_id}/attachments/{row.id}",
        }
        for row in rows
    ]


def admin_fields(db: Session, school_id: int, leave_id: int) -> dict:
    docs = metadata(db, school_id, leave_id)
    return {
        "documents": docs,
        "document_url": docs[0]["url"] if docs else None,
        "document_title": docs[0]["title"] if docs else None,
    }


def mobile_files(db: Session, leave: Leave) -> list[dict]:
    from itsdangerous import URLSafeTimedSerializer

    from app.core.config import get_settings
    from app.services.mobile_flutter_compat import _public_api_base

    docs = metadata(db, leave.school_id, leave.id)
    if not docs:
        return []
    secret = get_settings().effective_session_secret
    if not secret:
        return []
    signer = URLSafeTimedSerializer(secret, salt="eschool-leave-attachment")
    result = []
    for doc in docs:
        token = signer.dumps(
            {"school_id": leave.school_id, "leave_id": leave.id, "id": doc["id"]}
        )
        ext = {
            "application/pdf": "pdf",
            "image/jpeg": "jpg",
            "image/png": "png",
            "image/webp": "webp",
        }.get(doc["content_type"], "")
        result.append(
            {
                "id": doc["id"],
                "type": "1",
                "file_name": doc["title"],
                "file_thumbnail": "",
                "file_url": f"{_public_api_base()}/api/leave-attachment?token={quote(token, safe='')}",
                "file_extension": ext,
                "type_detail": "",
            }
        )
    return result


def get_attachment(db: Session, school_id: int, leave_id: int, attachment_id: int) -> LeaveAttachment:
    leave = db.query(Leave).filter(Leave.id == leave_id, Leave.school_id == school_id).first()
    row = (
        db.query(LeaveAttachment)
        .filter(
            LeaveAttachment.id == attachment_id,
            LeaveAttachment.leave_id == leave_id,
            LeaveAttachment.school_id == school_id,
        )
        .first()
    )
    if leave is None or row is None:
        raise _error(404, "Document not found")
    return row


def file_response(row: LeaveAttachment) -> Response:
    return Response(
        content=bytes(row.content),
        media_type=row.content_type,
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(row.filename, safe='')}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
