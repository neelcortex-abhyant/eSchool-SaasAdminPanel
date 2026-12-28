"""Durable school logo and certificate-signature files on the API host."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from app.core.config import get_settings
from app.services.v1.school_academics import AcademicError

MAX_LOGO_BYTES = 2 * 1024 * 1024
LOGO_NAME_OK = (
    __import__("re").compile(
        r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.(png|jpg|webp|gif)$",
        __import__("re").I,
    )
)
MIME = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}


def sniff_image(buf: bytes) -> str | None:
    if len(buf) >= 8 and buf[0] == 0x89 and buf[1:4] == b"PNG":
        return "png"
    if len(buf) >= 3 and buf[0] == 0xFF and buf[1] == 0xD8 and buf[2] == 0xFF:
        return "jpg"
    head = buf[:6]
    if head in (b"GIF87a", b"GIF89a"):
        return "gif"
    if len(buf) >= 12 and buf[:4] == b"RIFF" and buf[8:12] == b"WEBP":
        return "webp"
    return None


def logo_dir() -> Path:
    settings = get_settings()
    configured = (getattr(settings, "document_storage_path", "") or "").strip()
    root = Path(configured) if configured else Path(__file__).resolve().parents[3] / "data"
    path = root / "school-logos"
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_logo(data: bytes) -> dict:
    if not data or len(data) > MAX_LOGO_BYTES:
        raise AcademicError(422, "Logo image must be 2 MB or smaller.")
    kind = sniff_image(data)
    if not kind:
        raise AcademicError(422, "Logo must be a PNG, JPEG, WEBP, or GIF image.")
    name = f"{uuid.uuid4()}.{kind}"
    (logo_dir() / name).write_bytes(data)
    return {"name": name, "logo": f"/api/v1/public/schools/logos/{name}"}


def logo_path(name: str) -> Path | None:
    if not LOGO_NAME_OK.match(name or ""):
        return None
    root = logo_dir().resolve()
    full = (root / name).resolve()
    if full.parent != root or not full.is_file():
        return None
    return full


def content_type_for(name: str) -> str:
    ext = name.rsplit(".", 1)[-1].lower()
    return MIME.get(ext, "application/octet-stream")


def resolve_stored_image(url: str | None) -> Path | None:
    """Map a stored logo URL to a local file when this API host holds it."""
    raw = (url or "").strip()
    if not raw:
        return None
    name = raw.rsplit("/", 1)[-1]
    found = logo_path(name)
    if found is not None:
        return found
    # Older Next.js uploads lived beside the admin panel.
    next_root = Path(__file__).resolve().parents[4] / "admin-web" / "data" / "school-logos" / name
    if next_root.is_file() and LOGO_NAME_OK.match(name):
        return next_root
    env_dir = (os.environ.get("SCHOOL_LOGO_DIR") or "").strip()
    if env_dir:
        candidate = Path(env_dir) / name
        if candidate.is_file() and LOGO_NAME_OK.match(name):
            return candidate
    return None
