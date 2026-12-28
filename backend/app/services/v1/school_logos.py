"""School logo files: public images with unguessable names, kept in document storage."""

from __future__ import annotations

import re
import uuid

from app.services.v1.document_storage import get_storage, require_storage
from app.services.v1.school_academics import AcademicError

MAX_LOGO_BYTES = 2 * 1024 * 1024
LOGO_PATH = "/api/school-logos"
_NAME_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.(png|jpg|webp|gif)"
)
_CONTENT_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "webp": "image/webp",
    "gif": "image/gif",
}


def _extension(data: bytes) -> str:
    """Image kind from the file's own bytes; the claimed name and type are not trusted."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    raise AcademicError(422, "Logo must be a PNG, JPEG, WEBP, or GIF image.")


def save_logo(data: bytes) -> dict:
    if not data or len(data) > MAX_LOGO_BYTES:
        raise AcademicError(422, "Logo image must be 2 MB or smaller.")
    name = f"{uuid.uuid4()}.{_extension(data)}"
    require_storage()
    get_storage().put(f"school-logos/{name}", data)
    return {"logo": f"{LOGO_PATH}/{name}"}


def read_logo(name: str) -> tuple[bytes, str]:
    match = _NAME_RE.fullmatch(name)
    if match is None:
        raise AcademicError(404, "Logo not found")
    require_storage()
    return get_storage().get(f"school-logos/{name}"), _CONTENT_TYPES[match.group(1)]
