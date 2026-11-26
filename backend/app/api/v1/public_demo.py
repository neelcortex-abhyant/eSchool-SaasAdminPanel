"""Public marketing demo-request endpoint."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy.orm import Session

from app.api.deps import central_db
from app.core import rate_limit
from app.services.v1 import demo_requests as demo_svc
from app.services.v1.school_academics import AcademicError

router = APIRouter(prefix="/public", tags=["v1-public-demo"])


class DemoRequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=2, max_length=255)
    school_name: str = Field(..., min_length=2, max_length=255)
    email: EmailStr
    phone: str = Field(..., min_length=7, max_length=64)
    city: str | None = Field(default=None, max_length=80)
    students: int | None = Field(default=None, ge=0, le=999_999)
    message: str | None = Field(default=None, max_length=1000)


def _run(action):
    try:
        return action()
    except AcademicError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None


@router.post("/demo-requests", status_code=status.HTTP_201_CREATED)
def create_demo_request(
    body: DemoRequestBody,
    request: Request,
    db: Annotated[Session, Depends(central_db)],
):
    rate_limit.CONTACT_PER_IP.hit(rate_limit.client_ip(request))
    return _run(lambda: demo_svc.create_demo_request(db, body.model_dump()))
