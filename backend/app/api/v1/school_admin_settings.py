"""School Admin settings / CMS / support routes (mounted under /school-admin)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy.orm import Session

from app.api.deps import central_db
from app.schemas.v1 import school_admin_settings_responses as settings_out
from app.api.v1.deps import AuthContext, require_school_admin, require_school_permission
from app.core import rate_limit
from app.services.v1 import rbac
from app.services.v1 import school_domain as domain_svc
from app.services.v1 import school_settings_cms as cms
from app.services.v1.school_academics import AcademicError

router = APIRouter(prefix="", tags=["v1-school-admin-settings"])
public_router = APIRouter(prefix="/public", tags=["v1-public-contact"])

require_settings = require_school_permission(rbac.PERM_SETTINGS)


def require_leave_read(
    auth: Annotated[AuthContext, Depends(require_school_admin)],
    db: Annotated[Session, Depends(central_db)],
) -> AuthContext:
    granted = set(rbac.permissions_for(db, auth.user))
    if rbac.PERM_SETTINGS not in granted and rbac.PERM_TEACHERS not in granted:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied")
    return auth


def _school_id(auth: AuthContext) -> int:
    return int(auth.user.school_id)  # type: ignore[arg-type]


def _run(action):
    try:
        return action()
    except AcademicError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None


# ---- Body models (extra=forbid) ----


class ContentUpsertBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=255)
    body: str | None = Field(default=None, max_length=100_000)


class FaqCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(..., min_length=1, max_length=512)
    answer: str = Field(default="", max_length=100_000)
    sort_order: int | None = 0
    status: int | None = 1


class FaqPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str | None = Field(default=None, min_length=1, max_length=512)
    answer: str | None = Field(default=None, max_length=100_000)
    sort_order: int | None = None
    status: int | None = None


class LeaveSettingsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy: dict[str, Any] | list[Any] | None = None
    notes: str | None = None


class LeaveTypeCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=128)
    description: str | None = None
    is_paid: bool = True
    days_per_year: int | None = Field(default=None, ge=0)
    applies_to: str | None = Field(default="all", max_length=64)
    is_active: bool = True
    key: str | None = Field(default=None, max_length=64, description="Alias for code")


class LeaveTypePatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = None
    is_paid: bool | None = None
    days_per_year: int | None = Field(default=None, ge=0)
    applies_to: str | None = Field(default=None, max_length=64)
    is_active: bool | None = None


class OnlineExamTermsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=255)
    body: str | None = Field(default=None, max_length=100_000)


class EmailTemplateCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(..., min_length=1, max_length=64)
    subject: str = Field(..., min_length=1, max_length=255)
    body_text: str = Field(default="")
    body_html: str | None = None
    locale: str = Field(default="en", max_length=16)


class EmailTemplatePatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str | None = Field(default=None, min_length=1, max_length=64)
    subject: str | None = Field(default=None, min_length=1, max_length=255)
    body_text: str | None = None
    body_html: str | None = None
    locale: str | None = Field(default=None, max_length=16)


class IntegrationUpsertBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    public_config: dict[str, Any] | None = None
    secret: str | None = None
    clear_secret: bool | None = False


class FormFieldCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_type: str = Field(..., min_length=1, max_length=32)
    field_key: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=255)
    field_type: str = Field(..., min_length=1, max_length=32)
    required: int | bool | None = 0
    options: list[Any] | dict[str, Any] | None = None
    sort_order: int | None = 0


class FormFieldPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_type: str | None = Field(default=None, max_length=32)
    field_key: str | None = Field(default=None, max_length=64)
    label: str | None = Field(default=None, max_length=255)
    field_type: str | None = Field(default=None, max_length=32)
    required: int | bool | None = None
    options: list[Any] | dict[str, Any] | None = None
    sort_order: int | None = None


class ContactInquiryPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = Field(..., min_length=1, max_length=32)


class SupportTicketCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str = Field(..., min_length=1, max_length=255)
    body: str = Field(..., min_length=1)
    priority: str | None = Field(default="normal", max_length=32)
    opener_type: str | None = Field(default="school_admin", max_length=32)
    opener_ref: str | None = Field(default=None, max_length=64)


class SupportTicketPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str | None = Field(default=None, max_length=255)
    status: str | None = Field(default=None, max_length=32)
    priority: str | None = Field(default=None, max_length=32)


class SupportTicketMessageBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(..., min_length=1)
    author_type: str | None = Field(default="school_admin", max_length=32)
    author_ref: str | None = Field(default=None, max_length=64)


class PublicContactBody(BaseModel):
    """Public (no-auth) website enquiry. Strict: unknown fields and oversized input -> 422."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=120)
    email: EmailStr = Field(..., max_length=254)
    # Digits with optional leading +, spaces, hyphens, brackets; 7-15 digits in total.
    phone: str | None = Field(default=None, max_length=20, pattern=r"^\+?[0-9 ()\-]{7,20}$")
    subject: str = Field(..., min_length=1, max_length=200)
    message: str = Field(..., min_length=1, max_length=5000)

    @field_validator("phone")
    @classmethod
    def _phone_digits(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        digits = sum(ch.isdigit() for ch in value)
        if not 7 <= digits <= 15:
            raise ValueError("phone must have 7 to 15 digits")
        return value

    @field_validator("name", "subject", "message")
    @classmethod
    def _no_control_chars(cls, value: str) -> str:
        if any((ord(ch) < 32 and ord(ch) not in (9, 10, 13)) or ord(ch) == 127 for ch in value):
            raise ValueError("contains control characters")
        return value


# ---- Phase A: content + FAQ ----


@router.get("/content/{slug}", responses=settings_out.json_response(settings_out.ContentPageOut))
def get_content(
    slug: str,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.get_content(db, _school_id(auth), slug))


@router.put("/content/{slug}", responses=settings_out.json_response(settings_out.ContentPageOut))
def put_content(
    slug: str,
    body: ContentUpsertBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(
        lambda: cms.put_content(db, _school_id(auth), slug, body.model_dump(exclude_unset=True))
    )


@router.get("/web-content", responses=settings_out.json_response(settings_out.ContentPageOut))
def get_web_content(
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.get_web_content(db, _school_id(auth)))


@router.put("/web-content", responses=settings_out.json_response(settings_out.ContentPageOut))
def put_web_content(
    body: ContentUpsertBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(
        lambda: cms.put_web_content(db, _school_id(auth), body.model_dump(exclude_unset=True))
    )


@router.get("/faqs", responses=settings_out.json_response(settings_out.FaqListOut))
def list_faqs(
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
):
    return _run(lambda: cms.list_faqs(db, _school_id(auth), page=page, page_size=page_size))


@router.post("/faqs", status_code=status.HTTP_201_CREATED, responses=settings_out.json_response(settings_out.FaqOut, status_code=201))
def create_faq(
    body: FaqCreateBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.create_faq(db, _school_id(auth), body.model_dump(exclude_unset=True)))


@router.patch("/faqs/{faq_id}", responses=settings_out.json_response(settings_out.FaqOut))
def patch_faq(
    faq_id: int,
    body: FaqPatchBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(
        lambda: cms.update_faq(db, _school_id(auth), faq_id, body.model_dump(exclude_unset=True))
    )


@router.delete("/faqs/{faq_id}", responses=settings_out.json_response(settings_out.OkIdOut))
def delete_faq(
    faq_id: int,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.soft_delete_faq(db, _school_id(auth), faq_id))


# ---- Phase B ----


@router.get("/leave-settings", responses=settings_out.json_response(settings_out.LeaveSettingsOut))
def get_leave_settings(
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.get_leave_settings(db, _school_id(auth)))


@router.put("/leave-settings", responses=settings_out.json_response(settings_out.LeaveSettingsOut))
def put_leave_settings(
    body: LeaveSettingsBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(
        lambda: cms.put_leave_settings(db, _school_id(auth), body.model_dump(exclude_unset=True))
    )


@router.get("/leave-types", responses=settings_out.json_response(settings_out.LeaveTypeListOut))
def list_leave_types(
    auth: Annotated[AuthContext, Depends(require_leave_read)],
    db: Annotated[Session, Depends(central_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    active_only: bool = Query(False),
):
    return _run(
        lambda: cms.list_leave_types(
            db, _school_id(auth), page=page, page_size=page_size, active_only=active_only
        )
    )


@router.post(
    "/leave-types",
    status_code=status.HTTP_201_CREATED,
    responses=settings_out.json_response(settings_out.LeaveTypeOut, status_code=201),
)
def create_leave_type(
    body: LeaveTypeCreateBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(
        lambda: cms.create_leave_type(db, _school_id(auth), body.model_dump(exclude_unset=True))
    )


@router.get("/leave-types/{row_id}", responses=settings_out.json_response(settings_out.LeaveTypeOut))
def get_leave_type(
    row_id: int,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.get_leave_type(db, _school_id(auth), row_id))


@router.patch("/leave-types/{row_id}", responses=settings_out.json_response(settings_out.LeaveTypeOut))
def patch_leave_type(
    row_id: int,
    body: LeaveTypePatchBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(
        lambda: cms.update_leave_type(
            db, _school_id(auth), row_id, body.model_dump(exclude_unset=True)
        )
    )


@router.delete("/leave-types/{row_id}", responses=settings_out.json_response(settings_out.OkIdOut))
def delete_leave_type(
    row_id: int,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.soft_delete_leave_type(db, _school_id(auth), row_id))


@router.get("/leave-balances", responses=settings_out.json_response(settings_out.LeaveBalanceListOut))
def list_leave_balances(
    auth: Annotated[AuthContext, Depends(require_leave_read)],
    db: Annotated[Session, Depends(central_db)],
    user_id: int | None = Query(default=None, ge=1),
    year: int | None = Query(default=None, ge=2000, le=2100),
):
    return _run(
        lambda: cms.list_leave_balances(db, _school_id(auth), user_id=user_id, year=year)
    )


@router.get("/online-exam-terms", responses=settings_out.json_response(settings_out.OnlineExamTermsOut))
def get_online_exam_terms(
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.get_online_exam_terms(db, _school_id(auth)))


@router.put("/online-exam-terms", responses=settings_out.json_response(settings_out.OnlineExamTermsOut))
def put_online_exam_terms(
    body: OnlineExamTermsBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(
        lambda: cms.put_online_exam_terms(
            db, _school_id(auth), body.model_dump(exclude_unset=True)
        )
    )


# ---- Phase C ----


@router.get("/email-templates", responses=settings_out.json_response(settings_out.EmailTemplateListOut))
def list_email_templates(
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
):
    return _run(
        lambda: cms.list_email_templates(db, _school_id(auth), page=page, page_size=page_size)
    )


@router.post("/email-templates", status_code=status.HTTP_201_CREATED, responses=settings_out.json_response(settings_out.EmailTemplateOut, status_code=201))
def create_email_template(
    body: EmailTemplateCreateBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(
        lambda: cms.create_email_template(
            db, _school_id(auth), body.model_dump(exclude_unset=True)
        )
    )


@router.get("/email-templates/{template_id}", responses=settings_out.json_response(settings_out.EmailTemplateOut))
def get_email_template(
    template_id: int,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.get_email_template(db, _school_id(auth), template_id))


@router.patch("/email-templates/{template_id}", responses=settings_out.json_response(settings_out.EmailTemplateOut))
def patch_email_template(
    template_id: int,
    body: EmailTemplatePatchBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(
        lambda: cms.update_email_template(
            db, _school_id(auth), template_id, body.model_dump(exclude_unset=True)
        )
    )


@router.delete("/email-templates/{template_id}", responses=settings_out.json_response(settings_out.OkIdOut))
def delete_email_template(
    template_id: int,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.soft_delete_email_template(db, _school_id(auth), template_id))


# ---- Phase D ----


@router.get("/whatsapp-settings", responses=settings_out.json_response(settings_out.IntegrationSettingsOut))
def get_whatsapp_settings(
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.get_whatsapp_settings(db, _school_id(auth)))


@router.put("/whatsapp-settings", responses=settings_out.json_response(settings_out.IntegrationSettingsOut))
def put_whatsapp_settings(
    body: IntegrationUpsertBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(
        lambda: cms.put_whatsapp_settings(
            db, _school_id(auth), body.model_dump(exclude_unset=True)
        )
    )


class WhatsAppSendBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to: str = Field(..., min_length=8, max_length=32)
    message: str = Field(..., min_length=1, max_length=4000)


@router.post("/whatsapp-settings/send", responses=settings_out.json_response(settings_out.SettingsWriteOut))
def send_whatsapp_settings(
    body: WhatsAppSendBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.send_whatsapp_message(db, _school_id(auth), to=body.to, message=body.message))


@router.get("/school-theme")
def get_school_theme(
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.get_school_theme(db, _school_id(auth)))


@router.put("/school-theme", responses=settings_out.json_response(settings_out.SettingsWriteOut))
def put_school_theme(
    body: IntegrationUpsertBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.put_school_theme(db, _school_id(auth), body.model_dump(exclude_unset=True)))


@router.get("/payment-gateway-settings", responses=settings_out.json_response(settings_out.IntegrationSettingsOut))
def get_payment_gateway_settings(
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.get_payment_gateway_settings(db, _school_id(auth)))


@router.put("/payment-gateway-settings", responses=settings_out.json_response(settings_out.IntegrationSettingsOut))
def put_payment_gateway_settings(
    body: IntegrationUpsertBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(
        lambda: cms.put_payment_gateway_settings(
            db, _school_id(auth), body.model_dump(exclude_unset=True)
        )
    )


@router.get("/third-party-integrations", responses=settings_out.json_response(settings_out.IntegrationSettingsListOut))
def list_third_party_integrations(
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.list_third_party_integrations(db, _school_id(auth)))


@router.put("/third-party-integrations/{provider}", responses=settings_out.json_response(settings_out.IntegrationSettingsOut))
def put_third_party_integration(
    provider: str,
    body: IntegrationUpsertBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(
        lambda: cms.put_third_party_integration(
            db, _school_id(auth), provider, body.model_dump(exclude_unset=True)
        )
    )


# ---- Phase E ----


@router.get("/user-form-fields", responses=settings_out.json_response(settings_out.UserFormFieldListOut))
def list_user_form_fields(
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
    entity_type: str | None = Query(default=None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
):
    return _run(
        lambda: cms.list_form_fields(
            db,
            _school_id(auth),
            entity_type=entity_type,
            page=page,
            page_size=page_size,
        )
    )


@router.post("/user-form-fields", status_code=status.HTTP_201_CREATED, responses=settings_out.json_response(settings_out.UserFormFieldOut, status_code=201))
def create_user_form_field(
    body: FormFieldCreateBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(
        lambda: cms.create_form_field(db, _school_id(auth), body.model_dump(exclude_unset=True))
    )


@router.patch("/user-form-fields/{field_id}", responses=settings_out.json_response(settings_out.UserFormFieldOut))
def patch_user_form_field(
    field_id: int,
    body: FormFieldPatchBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(
        lambda: cms.update_form_field(
            db, _school_id(auth), field_id, body.model_dump(exclude_unset=True)
        )
    )


@router.delete("/user-form-fields/{field_id}", responses=settings_out.json_response(settings_out.OkIdOut))
def delete_user_form_field(
    field_id: int,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.soft_delete_form_field(db, _school_id(auth), field_id))


class FormValuesPutBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    values: dict[str, Any]


class EmailSendBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audience: str = Field(..., min_length=1, max_length=32)
    template_id: int | None = Field(default=None, ge=1)
    student_id: int | None = Field(default=None, ge=1)
    staff_id: int | None = Field(default=None, ge=1)
    class_section_id: int | None = Field(default=None, ge=1)
    class_id: int | None = Field(default=None, ge=1)
    email: str | None = Field(default=None, max_length=255)
    name: str | None = Field(default=None, max_length=255)
    subject: str | None = Field(default=None, max_length=255)
    body_text: str | None = None
    body_html: str | None = None


@router.get("/form-values")
def get_form_values(
    auth: Annotated[AuthContext, Depends(require_school_admin)],
    db: Annotated[Session, Depends(central_db)],
    entity_type: str = Query(...),
    entity_id: int = Query(..., ge=1),
):
    return _run(lambda: cms.list_form_values(db, _school_id(auth), entity_type, entity_id))


@router.put("/form-values", responses=settings_out.json_response(settings_out.SettingsWriteOut))
def put_form_values(
    body: FormValuesPutBody,
    auth: Annotated[AuthContext, Depends(require_school_admin)],
    db: Annotated[Session, Depends(central_db)],
    entity_type: str = Query(...),
    entity_id: int = Query(..., ge=1),
):
    return _run(lambda: cms.put_form_values(db, _school_id(auth), entity_type, entity_id, body.model_dump()))


@router.post("/emails/preview", responses=settings_out.json_response(settings_out.SettingsWriteOut))
def preview_school_email(
    body: EmailSendBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    def preview():
        recipients = cms.resolve_email_recipients(
            db, _school_id(auth), body.model_dump(exclude_unset=True)
        )
        return {"count": len(recipients)}

    return _run(preview)


@router.post("/emails/send", responses=settings_out.json_response(settings_out.SettingsWriteOut))
def send_school_email(
    body: EmailSendBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.send_school_email(db, _school_id(auth), body.model_dump(exclude_unset=True)))


@router.get("/emails")
def list_school_emails(
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
):
    return _run(lambda: cms.list_email_sends(db, _school_id(auth), page=page, page_size=page_size))


# ---- Phase F ----


@router.get("/contact-inquiries", responses=settings_out.json_response(settings_out.ContactInquiryListOut))
def list_contact_inquiries(
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
):
    return _run(
        lambda: cms.list_contact_inquiries(
            db,
            _school_id(auth),
            status_filter=status_filter,
            page=page,
            page_size=page_size,
        )
    )


@router.get("/contact-inquiries/{inquiry_id}", responses=settings_out.json_response(settings_out.ContactInquiryOut))
def get_contact_inquiry(
    inquiry_id: int,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.get_contact_inquiry(db, _school_id(auth), inquiry_id))


@router.patch("/contact-inquiries/{inquiry_id}", responses=settings_out.json_response(settings_out.ContactInquiryOut))
def patch_contact_inquiry(
    inquiry_id: int,
    body: ContactInquiryPatchBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(
        lambda: cms.patch_contact_inquiry(
            db, _school_id(auth), inquiry_id, body.model_dump(exclude_unset=True)
        )
    )


@router.get("/support-tickets", responses=settings_out.json_response(settings_out.SupportTicketListOut))
def list_support_tickets(
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
):
    return _run(
        lambda: cms.list_support_tickets(
            db,
            _school_id(auth),
            status_filter=status_filter,
            page=page,
            page_size=page_size,
        )
    )


@router.post("/support-tickets", status_code=status.HTTP_201_CREATED, responses=settings_out.json_response(settings_out.SupportTicketOut, status_code=201))
def create_support_ticket(
    body: SupportTicketCreateBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    payload = body.model_dump(exclude_unset=True)
    if not payload.get("opener_ref"):
        payload["opener_ref"] = str(auth.user.id)
    return _run(lambda: cms.create_support_ticket(db, _school_id(auth), payload))


@router.get("/support-tickets/{ticket_id}", responses=settings_out.json_response(settings_out.SupportTicketOut))
def get_support_ticket(
    ticket_id: int,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: cms.get_support_ticket(db, _school_id(auth), ticket_id))


@router.patch("/support-tickets/{ticket_id}", responses=settings_out.json_response(settings_out.SupportTicketOut))
def patch_support_ticket(
    ticket_id: int,
    body: SupportTicketPatchBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(
        lambda: cms.patch_support_ticket(
            db, _school_id(auth), ticket_id, body.model_dump(exclude_unset=True)
        )
    )


@router.post("/support-tickets/{ticket_id}/messages", status_code=status.HTTP_201_CREATED, responses=settings_out.json_response(settings_out.SupportTicketMessageOut, status_code=201))
def add_support_ticket_message(
    ticket_id: int,
    body: SupportTicketMessageBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    payload = body.model_dump(exclude_unset=True)
    if not payload.get("author_ref"):
        payload["author_ref"] = str(auth.user.id)
    return _run(
        lambda: cms.add_support_ticket_message(db, _school_id(auth), ticket_id, payload)
    )


# ---- Website / custom domain (settings.manage) ----


class DomainPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    custom_domain: str | None = Field(default=None, max_length=253)


@router.get("/domain", responses=settings_out.json_response(settings_out.DomainSettingsOut))
def get_domain_settings(
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: domain_svc.get_domain_settings(db, _school_id(auth)))


@router.patch("/domain", responses=settings_out.json_response(settings_out.DomainSettingsOut))
def patch_domain_settings(
    body: DomainPatchBody,
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    # Always apply custom_domain (including explicit null to clear).
    payload = body.model_dump()
    return _run(
        lambda: domain_svc.set_custom_domain(
            db, _school_id(auth), payload.get("custom_domain")
        )
    )


@router.post(
    "/domain/verify",
    responses=settings_out.json_response(settings_out.DomainSettingsOut),
)
def verify_domain_settings(
    auth: Annotated[AuthContext, Depends(require_settings)],
    db: Annotated[Session, Depends(central_db)],
):
    return _run(lambda: domain_svc.verify_custom_domain(db, _school_id(auth)))


# ---- Public contact (rate-limited; school resolved by code) ----


@public_router.post(
    "/schools/{code}/contact-inquiries",
    status_code=status.HTTP_201_CREATED,
    responses=settings_out.json_response(settings_out.ContactInquiryOut, status_code=201),
)
def public_create_contact_inquiry(
    code: str,
    body: PublicContactBody,
    request: Request,
    db: Annotated[Session, Depends(central_db)],
):
    rate_limit.CONTACT_PER_IP.hit(rate_limit.client_ip(request))
    return _run(
        lambda: cms.create_public_contact_inquiry(
            db, code, body.model_dump(exclude_unset=True)
        )
    )
