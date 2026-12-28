"""Upload and serve school logos.

Uploading needs no login because the public registration form uses it too; it is limited
per IP address. The returned path goes into a school's ``logo`` field.
"""

from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, Request, Response, UploadFile, status
from pydantic import BaseModel

from app.core import rate_limit
from app.services.v1 import school_logos as logos
from app.services.v1.school_academics import AcademicError

router = APIRouter(prefix="/school-logos", tags=["school-logos"])


class SchoolLogoOut(BaseModel):
    logo: str


def _run(action):
    try:
        return action()
    except AcademicError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None


@router.post("", status_code=status.HTTP_201_CREATED, response_model=SchoolLogoOut)
def upload_school_logo(request: Request, file: UploadFile = File(...)):
    rate_limit.LOGO_PER_IP.hit(rate_limit.client_ip(request))
    data = file.file.read(logos.MAX_LOGO_BYTES + 1)
    return _run(lambda: logos.save_logo(data))


@router.get(
    "/{name}",
    response_class=Response,
    responses={200: {"content": {"image/*": {"schema": {"type": "string", "format": "binary"}}}}},
)
def get_school_logo(name: str):
    data, content_type = _run(lambda: logos.read_logo(name))
    return Response(
        content=data,
        media_type=content_type,
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )
