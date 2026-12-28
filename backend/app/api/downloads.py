"""File responses shared by the panel and app routes."""

from __future__ import annotations

from urllib.parse import quote

from fastapi import Response

PRIVATE_FILE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "private, no-store",
}


def download_response(data: bytes, content_type: str, filename: str | None) -> Response:
    """Private attachment response. Headers are latin-1, so the plain filename is ASCII-only."""
    safe_name = (filename or "download").replace('"', "").replace("\r", "").replace("\n", "")
    ascii_name = safe_name.encode("ascii", "replace").decode("ascii").replace("?", "_")
    headers = {
        "Content-Disposition": f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(safe_name)}',
        **PRIVATE_FILE_HEADERS,
    }
    return Response(content=data, media_type=content_type, headers=headers)
