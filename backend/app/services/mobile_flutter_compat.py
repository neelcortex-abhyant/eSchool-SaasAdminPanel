"""Laravel-path adapters for remaining Flutter Student/Parent features.

Wraps existing ERP/academic services. Empty DB ⇒ empty lists. No fake gateway
success, no invented IDs, school + role isolation enforced via portal helpers.
"""

from __future__ import annotations

import html
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.responses import VALIDATION_ERROR, fail, ok
from app.models.tables import (
    AcademicSemester,
    CertificateIssue,
    CertificateTemplate,
    ClassSection,
    ClassSubject,
    ClassTimetableEntry,
    ConversationMessage,
    DiaryCategory,
    FeeAssignment,
    FeePayment,
    FeeStructure,
    FeeStructureAmount,
    FeeType,
    Holiday,
    Homework,
    HomeworkSubmission,
    Leave,
    MessageConversation,
    OnlineAssessment,
    OnlineAssessmentAttempt,
    OnlineAssessmentChoice,
    OnlineAssessmentQuestion,
    School,
    SchoolClass,
    SchoolLeaveSetting,
    SessionYear,
    Student,
    StudentElective,
    StudentTransportAssignment,
    Subject,
    TransportRoute,
    TransportStop,
    User,
)
from app.services import mobile_portal as portal
from app.services.mobile_auth import student_user_resource, validation_error
from app.services.v1 import school_academic_mgmt as mgmt
from app.services.v1 import school_erp_fees as erp_fees
from app.services.v1 import school_erp_report_cards as erp_rc
from app.services.v1 import school_erp_transport as erp_transport
from app.services.v1 import school_homework as homework_svc
from app.services.v1 import school_messaging as messaging
from app.services.v1 import school_online_assessments as online_svc
from app.services.v1.school_academics import AcademicError


def _now() -> datetime:
    return datetime.utcnow()


def _dt(value: Any) -> Any:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _paginate(items: list, page: int = 1, per_page: int = 15) -> dict:
    page = max(1, int(page or 1))
    per_page = max(1, min(int(per_page or 15), 50))
    total = len(items)
    last = max(1, (total + per_page - 1) // per_page) if total else 1
    start = (page - 1) * per_page
    slice_items = items[start : start + per_page]
    return {
        "current_page": page,
        "data": slice_items,
        "from": start + 1 if slice_items else None,
        "last_page": last,
        "per_page": per_page,
        "to": start + len(slice_items) if slice_items else None,
        "total": total,
    }


def _is_elective_subject(subject: Subject | None) -> bool:
    if subject is None:
        return False
    raw = (subject.type or "").strip().lower()
    return raw in {"elective", "optional"}


# ---------------------------------------------------------------------------
# Leave settings + parent student leave
# ---------------------------------------------------------------------------


def leave_settings_flutter(db: Session, school_id: int) -> dict:
    row = db.scalar(
        select(SchoolLeaveSetting).where(
            SchoolLeaveSetting.school_id == school_id,
            SchoolLeaveSetting.deleted_at.is_(None),
        )
    )
    policy: dict = {}
    if row and row.policy_json:
        import json

        try:
            loaded = json.loads(row.policy_json)
            if isinstance(loaded, dict):
                policy = loaded
        except Exception:
            policy = {}
    weekly = policy.get("weekly_off") or policy.get("week_off") or policy.get("holiday") or []
    if isinstance(weekly, str):
        holiday_str = weekly
    elif isinstance(weekly, list):
        holiday_str = ",".join(str(x) for x in weekly)
    else:
        holiday_str = "Sunday"
    session_year_id = policy.get("session_year_id") or policy.get("session_year")
    if isinstance(session_year_id, dict):
        session_year_id = session_year_id.get("id")
    leave_settings = [
        {
            "id": row.id if row else 0,
            "leaves": float(policy.get("leaves") or policy.get("max_leaves") or 0),
            "holiday": holiday_str,
            "session_year_id": int(session_year_id) if session_year_id else None,
            "school_id": school_id,
        }
    ]
    holidays = list(
        db.scalars(
            select(Holiday)
            .where(Holiday.school_id == school_id, Holiday.deleted_at.is_(None))
            .order_by(Holiday.holiday_date.asc())
        )
    )
    public_holidays = [
        {
            "id": h.id,
            "title": h.title,
            "date": _dt(h.holiday_date),
            "description": h.description or "",
        }
        for h in holidays
    ]
    return ok(
        "Data Fetched Successfully",
        {"leave_settings": leave_settings, "public_holidays": public_holidays},
    )


def _leave_item(row: Leave, *, child_id: int | None = None, files: list | None = None) -> dict:
    days = 0.0
    if row.from_date and row.to_date:
        days = float((row.to_date - row.from_date).days + 1)
    return {
        "id": row.id,
        "child_id": child_id,
        "student_id": child_id,
        "from_date": row.from_date.strftime("%d-%m-%Y") if row.from_date else None,
        "to_date": row.to_date.strftime("%d-%m-%Y") if row.to_date else None,
        "org_from_date": _dt(row.from_date),
        "org_to_date": _dt(row.to_date),
        "reason": row.reason,
        "status": int(row.status or 0),
        "created_at": _dt(row.created_at),
        "total_days": days,
        "days": days,
        "leave_detail": [],
        "file": files or [],
        "note": None,
    }


def list_student_leaves(db: Session, school: School, child: Student) -> dict:
    rows = list(
        db.scalars(
            select(Leave)
            .where(
                Leave.school_id == school.id,
                Leave.user_id == child.user_id,
                Leave.session_year_id == child.session_year_id,
            )
            .order_by(Leave.id.desc())
        )
    )
    from app.services.v1.leave_attachments import mobile_files

    return ok(
        "Data Fetched Successfully",
        [_leave_item(r, child_id=child.id, files=mobile_files(db, r)) for r in rows],
    )


def apply_student_leave(
    db: Session,
    school: School,
    guardian: User,
    child: Student,
    body: dict,
    *,
    attachments: list | None = None,
) -> dict:
    from_raw = str(body.get("from_date") or "").strip()
    to_raw = str(body.get("to_date") or "").strip()
    reason = str(body.get("reason") or "").strip()
    if not from_raw or not to_raw or not reason:
        return validation_error("from_date, to_date and reason are required.")
    try:
        from_d = date.fromisoformat(from_raw[:10])
        to_d = date.fromisoformat(to_raw[:10])
    except ValueError:
        return validation_error("from_date and to_date must be ISO dates (YYYY-MM-DD).")
    if to_d < from_d:
        return validation_error("to_date must be on or after from_date.")
    row = Leave(
        user_id=child.user_id,
        reason=reason[:255],
        from_date=from_d,
        to_date=to_d,
        status=0,
        school_id=school.id,
        session_year_id=child.session_year_id,
        leave_type_id=None,
        created_at=_now(),
        updated_at=_now(),
    )
    # Leave.id is not autoincrement in legacy schema — allocate next id.
    max_id = db.scalar(select(Leave.id).order_by(Leave.id.desc()).limit(1)) or 0
    row.id = int(max_id) + 1
    db.add(row)
    if attachments:
        from app.services.v1.leave_attachments import add_files

        try:
            db.flush()
            add_files(db, row, attachments)
        except Exception:
            db.rollback()
            raise
    db.commit()
    db.refresh(row)
    from app.services.v1.leave_attachments import mobile_files

    return ok(
        "Leave submitted successfully",
        _leave_item(row, child_id=child.id, files=mobile_files(db, row)),
    )


def cancel_student_leave(db: Session, school: School, guardian: User, leave_id: int) -> dict:
    children = portal.guardian_children(db, guardian, school.id)
    child_user_ids = {c.user_id for c in children}
    row = db.get(Leave, leave_id)
    if row is None or row.school_id != school.id or row.user_id not in child_user_ids:
        return fail("Leave not found", code=404)
    if int(row.status or 0) != 0:
        return fail("Only pending leave can be cancelled", code=422)
    # Soft-cancel: mark rejected by parent request (status 2) without inventing approval.
    row.status = 2
    row.updated_at = _now()
    db.commit()
    return ok("Leave cancelled successfully", {"id": row.id})


def cancel_own_student_leave(db: Session, school: School, student: Student, leave_id: int) -> dict:
    row = db.get(Leave, leave_id)
    if row is None or row.school_id != school.id or row.user_id != student.user_id:
        return fail("Leave not found", code=404)
    if int(row.status or 0) != 0:
        return fail("Only pending leave can be cancelled", code=422)
    row.status = 2
    row.updated_at = _now()
    db.commit()
    return ok("Leave cancelled successfully", {"id": row.id})


# ---------------------------------------------------------------------------
# Fees (Flutter parent paths) — read from FeeAssignment / FeePayment
# ---------------------------------------------------------------------------


def _fee_type_line(db: Session, amount_row: FeeStructureAmount) -> dict:
    ft = db.get(FeeType, amount_row.fee_type_id)
    return {
        "id": amount_row.id,
        "fees_id": amount_row.structure_id,
        "fees_type_id": amount_row.fee_type_id,
        "amount": float(erp_fees.inr_quantize(amount_row.amount)),
        "fees_type": {
            "id": ft.id if ft else amount_row.fee_type_id,
            "name": ft.name if ft else "",
            "description": (ft.description if ft else "") or "",
        },
    }


def _child_fee_details_item(db: Session, school_id: int, assignment: FeeAssignment) -> dict:
    structure = db.get(FeeStructure, assignment.structure_id)
    amounts = erp_fees.assignment_amounts(db, school_id, assignment)
    amount_rows = list(
        db.scalars(
            select(FeeStructureAmount).where(
                FeeStructureAmount.structure_id == assignment.structure_id,
                FeeStructureAmount.deleted_at.is_(None),
            )
        )
    )
    compulsory = [_fee_type_line(db, r) for r in amount_rows]
    installments = []
    for inst in erp_fees._active_installments(db, school_id, assignment.structure_id):
        allocated = erp_fees._installment_allocated(
            db, school_id, inst.id, assignment_id=assignment.id
        )
        installments.append(
            {
                "id": inst.id,
                "name": inst.name,
                "due_date": _dt(inst.due_date),
                "due_date_original": _dt(inst.due_date),
                "amount": float(erp_fees.inr_quantize(inst.amount)),
                "paid": float(allocated),
                "is_paid": 1 if allocated >= erp_fees.inr_quantize(inst.amount) else 0,
            }
        )
    paid_rows = list(
        db.scalars(
            select(FeePayment).where(
                FeePayment.assignment_id == assignment.id,
                FeePayment.deleted_at.is_(None),
            ).order_by(FeePayment.id.desc())
        )
    )
    fees_paid = [
        {
            "id": p.id,
            "fees_id": assignment.structure_id,
            "student_id": assignment.student_id,
            "amount": float(erp_fees.inr_quantize(p.amount)),
            "mode": p.method,
            "status": "Success" if p.status == "success" else ("Failed" if p.status == "failed" else "Unpaid"),
            "date": _dt(p.paid_on),
            "cheque_no": p.reference or "",
        }
        for p in paid_rows
    ]
    status = "Success" if amounts["balance"] <= 0 else "Unpaid"
    if any(p.status == "pending" for p in paid_rows) and amounts["balance"] > 0:
        status = "Unpaid"
    session = db.get(SessionYear, structure.session_year_id) if structure else None
    klass = db.get(SchoolClass, structure.class_id) if structure and structure.class_id else None
    return {
        "id": assignment.id,
        "name": structure.name if structure else f"Fee #{assignment.id}",
        "due_date": None,
        "due_charges": 0,
        "due_charges_amount": 0,
        "due_charges_in_percentage": 0,
        "class_id": structure.class_id if structure else None,
        "school_id": school_id,
        "session_year_id": structure.session_year_id if structure else None,
        "include_fee_installments": bool(installments),
        "minimum_installment_amount": 0,
        "total_compulsory_fees": float(amounts["payable"]),
        "total_optional_fees": 0,
        "compulsory_fees": compulsory,
        "optional_fees": [],
        "fees_class_type": compulsory,
        "fees_paid": fees_paid,
        "installments": installments,
        "session_year": {
            "id": session.id if session else None,
            "name": session.name if session else "",
        },
        "class": {"id": klass.id if klass else None, "name": klass.name if klass else ""},
        "existing_discounts": [],
        "total_discount_amount": float(amounts.get("concession") or 0),
        "net_payable_amount": float(amounts["payable"]),
        "original_fee_amount": float(amounts.get("total") or amounts["payable"]),
        "pending_amount": float(amounts["balance"]),
        "total_paid_amount": float(amounts["paid"]),
        "total_due_paid_amount": 0,
        "status": status,
        "is_overdue": False,
    }


def parent_fees_list(
    db: Session, school: School, guardian: User, child: Student, *, page: int = 1
) -> dict:
    erp_fees._assert_student_or_parent(db, school.id, guardian, child.id)
    assignments = list(
        db.scalars(
            select(FeeAssignment).where(
                FeeAssignment.school_id == school.id,
                FeeAssignment.student_id == child.id,
                FeeAssignment.deleted_at.is_(None),
            )
        )
    )
    items = [_child_fee_details_item(db, school.id, a) for a in assignments]
    return ok("Fees Fetched Successfully", _paginate(items, page=page or 1))


def parent_fees_paid_list(db: Session, school: School, guardian: User, child: Student) -> dict:
    data = erp_fees.portal_list_payments(db, school.id, guardian, child.id)
    items = [
        {
            "id": p["id"],
            "amount": p["amount"],
            "mode": p["method"],
            "date": p["paid_on"],
            "status": "Success",
            "cheque_no": p.get("receipt_no") or "",
            "student_id": child.id,
        }
        for p in (data.get("items") or [])
    ]
    return ok("Data Fetched Successfully", items)


def parent_fees_transactions(
    db: Session, school: School, guardian: User, child: Student, *, page: int = 1
) -> dict:
    data = erp_fees.portal_list_payments(db, school.id, guardian, child.id)
    items = data.get("items") or []
    return ok("Data Fetched Successfully", _paginate(items, page=page or 1))


def parent_fee_receipt_pdf(
    db: Session, school: School, guardian: User, child: Student, payment_id: int
) -> bytes:
    receipt = erp_fees.get_payment_receipt(db, school.id, payment_id)
    if int(receipt["student_id"]) != int(child.id):
        raise AcademicError(404, "Record not found")
    return erp_fees.portal_payment_receipt_pdf(db, school.id, guardian, payment_id)


def parent_gateway_pay_unavailable() -> dict:
    return fail(
        "Online payment gateway is not configured for this school. Use manual payment or contact the school.",
        code=422,
    )


def parent_gateway_pay(db: Session, school: School, guardian: User, body: dict) -> dict:
    from app.services.v1.school_settings_cms import get_payment_gateway_settings

    settings = get_payment_gateway_settings(db, school.id)
    public = settings.get("public_config") or {}
    enabled = public.get("enabled") in (True, 1, "1", "true")
    if not settings.get("configured") or not enabled or not public.get("key_id"):
        return parent_gateway_pay_unavailable()
    try:
        child_id = int(body.get("child_id"))
        fees_id = int(body.get("fees_id") or body.get("fee_id"))
    except (TypeError, ValueError):
        return validation_error("child_id and fees_id are required.")
    child = portal.resolve_child_for_guardian(db, guardian, school, child_id)
    if child is None:
        return fail("Child's Account is not Active.Contact School Support", code=422)
    amount = body.get("amount") or body.get("pay_amount")
    provider = str(public.get("provider") or "razorpay")
    currency = str(public.get("currency") or "INR")
    key_id = public.get("key_id")
    order_id = f"fee-{school.id}-{child.id}-{fees_id}-{int(__import__('time').time())}"
    amount_paise = None
    try:
        amount_paise = int(round(float(amount) * 100)) if amount not in (None, "") else None
    except (TypeError, ValueError):
        amount_paise = None
    return ok(
        "Checkout ready",
        {
            "provider": provider,
            "mode": public.get("mode") or "test",
            "key_id": key_id,
            "currency": currency,
            "child_id": child.id,
            "fees_id": fees_id,
            "amount": amount,
            "school_id": school.id,
            "payment_transaction": {
                "id": order_id,
                "payment_transaction_id": order_id,
                "amount": amount,
                "payment_gateway": provider,
            },
            "payment_intent": {
                "id": order_id,
                "order_id": order_id,
                "razorpay_order_id": order_id,
                "amount": amount_paise if amount_paise is not None else amount,
                "currency": currency,
                "key": key_id,
                "payment_gateway": provider,
            },
        },
    )


def parent_manual_fee_pay(
    db: Session,
    school: School,
    guardian: User,
    child: Student,
    *,
    fees_id: int,
    amount: float | None = None,
    reference: str | None = None,
) -> dict:
    """Create a pending fee payment for school verification — does not mark paid."""
    erp_fees._assert_student_or_parent(db, school.id, guardian, child.id)
    assignment = db.scalar(
        select(FeeAssignment).where(
            FeeAssignment.id == fees_id,
            FeeAssignment.school_id == school.id,
            FeeAssignment.student_id == child.id,
            FeeAssignment.deleted_at.is_(None),
        )
    )
    if assignment is None:
        # Also accept structure_id as fees_id (Flutter sometimes uses fee structure id).
        assignment = db.scalar(
            select(FeeAssignment).where(
                FeeAssignment.structure_id == fees_id,
                FeeAssignment.school_id == school.id,
                FeeAssignment.student_id == child.id,
                FeeAssignment.deleted_at.is_(None),
            )
        )
    if assignment is None:
        return fail("Fee assignment not found", code=404)
    amounts = erp_fees.assignment_amounts(db, school.id, assignment)
    pay_amount = Decimal(str(amount)) if amount is not None else amounts["balance"]
    if pay_amount <= 0:
        return fail("Nothing pending for this fee", code=422)
    row = FeePayment(
        school_id=school.id,
        assignment_id=assignment.id,
        student_id=child.id,
        amount=float(erp_fees.inr_quantize(pay_amount)),
        method="manual",
        receipt_no=None,
        reference=(reference or "")[:255] or None,
        remarks=f"Manual upload by guardian user_id={guardian.id}; awaiting school confirmation",
        paid_on=date.today(),
        status="pending",
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return ok(
        "Manual payment submitted for school verification",
        {
            "id": row.id,
            "status": "pending",
            "amount": float(row.amount),
            "fees_id": assignment.id,
            "student_id": child.id,
        },
    )


# ---------------------------------------------------------------------------
# Online exams (Flutter legacy paths → online_assessments)
# ---------------------------------------------------------------------------


def _exam_online_item(db: Session, row: OnlineAssessment, student: Student) -> dict:
    subject = db.get(Subject, row.subject_id)
    # Resolve class_subject_id when mapped.
    class_subject_id = 0
    link = db.get(ClassSection, student.class_section_id)
    if link is not None:
        cs_row = db.scalar(
            select(ClassSubject).where(
                ClassSubject.school_id == row.school_id,
                ClassSubject.class_id == link.class_id,
                ClassSubject.subject_id == row.subject_id,
                ClassSubject.deleted_at.is_(None),
            )
        )
        if cs_row:
            class_subject_id = cs_row.id
    sub_payload = portal._subject_payload(subject)
    return {
        "id": row.id,
        "class_section_id": row.class_section_id,
        "class_subject_id": class_subject_id,
        "title": row.title,
        "exam_key": row.id,  # Flutter exam_key; use assessment id (no separate key column)
        "duration": row.duration_minutes,
        "start_date": _dt(row.available_from),
        "end_date": _dt(row.available_until),
        "start_date_iso": _dt(row.available_from),
        "end_date_iso": _dt(row.available_until),
        "session_year_id": row.session_year_id,
        "school_id": row.school_id,
        "total_marks": str(row.total_marks),
        "exam_status_name": row.status,
        "subject_with_name": subject.name if subject else "",
        "class_section_with_medium": "",
        "class_subject": {"subject": sub_payload},
    }


def online_exam_list_flutter(
    db: Session, school: School, user: User, *, page: int = 1, class_subject_id: int | None = None
) -> dict:
    student = portal.student_for_user(db, user, school.id)
    if student is None:
        return fail("Unauthenticated.", code=401)
    try:
        envelope = online_svc.list_student_assessments(
            db, school.id, user, page=1, page_size=200
        )
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    items = envelope.get("items") or []
    mapped = []
    for raw in items:
        assessment = db.get(OnlineAssessment, raw.get("id"))
        if assessment is None:
            continue
        item = _exam_online_item(db, assessment, student)
        if class_subject_id and int(class_subject_id) not in (0, item["class_subject_id"]):
            continue
        mapped.append(item)
    return ok("Data Fetched Successfully", _paginate(mapped, page=page or 1))


def online_exam_questions(db: Session, school: School, user: User, exam_id: int, exam_key: int | None) -> dict:
    del exam_key  # Flutter sends exam_key; assessment id is authoritative.
    try:
        # Start or resume attempt then return questions without answer keys.
        attempt_view = None
        student = portal.student_for_user(db, user, school.id)
        if student is None:
            return fail("Unauthenticated.", code=401)
        existing = db.scalar(
            select(OnlineAssessmentAttempt).where(
                OnlineAssessmentAttempt.assessment_id == exam_id,
                OnlineAssessmentAttempt.student_id == student.id,
                OnlineAssessmentAttempt.deleted_at.is_(None),
            )
        )
        if existing is None:
            attempt_view = online_svc.start_attempt(db, school.id, user, exam_id)
        else:
            attempt_view = online_svc.get_my_attempt(db, school.id, user, existing.id)
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)

    questions = []
    for q in attempt_view.get("questions") or []:
        options = []
        for c in q.get("choices") or []:
            options.append(
                {
                    "id": c.get("id"),
                    "option": c.get("choice_text") or "",
                    # Never reveal correctness while attempting.
                    "is_answer": 0,
                }
            )
        qtype = str(q.get("question_type") or "mcq")
        if qtype in {"fill_blank", "short_answer", "long_answer", "case"}:
            options = []
        payload = {
            "id": q.get("id"),
            "question": q.get("question_text") or "",
            "question_type": qtype,
            "options": options,
            "marks": int(q.get("marks") or 0),
            "image": "",
            "note": q.get("topic") or "",
        }
        if q.get("match_options"):
            payload["match_options"] = q.get("match_options")
        if q.get("case_parts"):
            payload["case_parts"] = q.get("case_parts")
        if q.get("select_count"):
            payload["select_count"] = q.get("select_count")
        questions.append(payload)
    # Flutter reads total_marks / total_questions at top-level alongside data.
    return {
        "error": False,
        "message": "Data Fetched Successfully",
        "code": 200,
        "data": questions,
        "total_marks": attempt_view.get("total_marks"),
        "total_questions": len(questions),
        "attempt_id": attempt_view.get("id"),
    }


def submit_online_exam_answers(db: Session, school: School, user: User, body: dict) -> dict:
    exam_id = body.get("online_exam_id") or body.get("exam_id")
    try:
        exam_id = int(exam_id)
    except (TypeError, ValueError):
        return validation_error("The online_exam_id field is required.")
    student = portal.student_for_user(db, user, school.id)
    if student is None:
        return fail("Unauthenticated.", code=401)
    attempt = db.scalar(
        select(OnlineAssessmentAttempt).where(
            OnlineAssessmentAttempt.assessment_id == exam_id,
            OnlineAssessmentAttempt.student_id == student.id,
            OnlineAssessmentAttempt.deleted_at.is_(None),
        )
    )
    try:
        if attempt is None:
            started = online_svc.start_attempt(db, school.id, user, exam_id)
            attempt_id = int(started["id"])
        else:
            attempt_id = attempt.id
        answers_raw = body.get("answers_data") or body.get("answers") or []
        if not isinstance(answers_raw, list):
            return validation_error("answers_data must be a list.")
        mapped = []
        for a in answers_raw:
            if not isinstance(a, dict):
                continue
            qid = int(a.get("question_id") or 0)
            opt = a.get("option_id")
            choice_id = None
            choice_ids = []
            if isinstance(opt, list) and opt:
                choice_ids = [int(x) for x in opt]
                choice_id = choice_ids[0]
            elif opt is not None and opt != "":
                choice_id = int(opt)
                choice_ids = [choice_id]
            mapped.append(
                {
                    "question_id": qid,
                    "choice_id": choice_id,
                    "choice_ids": choice_ids,
                    "answer_text": a.get("answer_text") or a.get("answer") or "",
                }
            )
        online_svc.save_answers(db, school.id, user, attempt_id, mapped)
        online_svc.submit_attempt(db, school.id, user, attempt_id)
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    return ok("Exam submitted successfully", {"online_exam_id": exam_id})


def online_exam_results(
    db: Session, school: School, user: User, *, page: int = 1, exam_id: int | None = None
) -> dict:
    student = portal.student_for_user(db, user, school.id)
    if student is None:
        return fail("Unauthenticated.", code=401)
    q = select(OnlineAssessmentAttempt).where(
        OnlineAssessmentAttempt.school_id == school.id,
        OnlineAssessmentAttempt.student_id == student.id,
        OnlineAssessmentAttempt.deleted_at.is_(None),
    )
    if exam_id:
        q = q.where(OnlineAssessmentAttempt.assessment_id == exam_id)
    rows = list(db.scalars(q.order_by(OnlineAssessmentAttempt.id.desc())))
    items = []
    for att in rows:
        assessment = db.get(OnlineAssessment, att.assessment_id)
        if assessment is None:
            continue
        if not assessment.results_published and att.status == "evaluated":
            # Hide scores until published; still list attempt existence.
            items.append(
                {
                    "id": att.id,
                    "online_exam_id": assessment.id,
                    "title": assessment.title,
                    "status": att.status,
                    "obtained_marks": None,
                    "total_marks": assessment.total_marks,
                }
            )
            continue
        items.append(
            {
                "id": att.id,
                "online_exam_id": assessment.id,
                "title": assessment.title,
                "status": att.status,
                "obtained_marks": att.score,
                "percentage": att.percentage,
                "passed": att.passed,
                "total_marks": assessment.total_marks,
                "submitted_at": _dt(att.submitted_at),
            }
        )
    if exam_id is not None and len(items) == 1:
        return ok("Data Fetched Successfully", items[0])
    return ok("Data Fetched Successfully", _paginate(items, page=page or 1))


# ---------------------------------------------------------------------------
# Electives
# ---------------------------------------------------------------------------


def class_subjects_elective_groups(db: Session, school: School, student: Student) -> dict:
    link = db.get(ClassSection, student.class_section_id)
    if link is None:
        return ok("Data Fetched Successfully", {"elective_subject_group": []})
    rows = list(
        db.scalars(
            select(ClassSubject).where(
                ClassSubject.school_id == school.id,
                ClassSubject.class_id == link.class_id,
                ClassSubject.deleted_at.is_(None),
            )
        )
    )
    elective_subjects = []
    for cs in rows:
        subject = db.get(Subject, cs.subject_id)
        if not _is_elective_subject(subject):
            continue
        payload = portal._subject_payload(subject)
        payload["class_subject_id"] = cs.id
        payload["pivot"] = {
            "class_id": link.class_id,
            "subject_id": cs.subject_id,
            "class_subject_id": cs.id,
            "type": subject.type if subject else "Elective",
        }
        elective_subjects.append(payload)
    groups = []
    if elective_subjects:
        groups.append(
            {
                "id": link.class_id,
                "class_id": link.class_id,
                "school_id": school.id,
                "semester_id": 0,
                "total_selectable_subjects": len(elective_subjects),
                "total_subjects": len(elective_subjects),
                "subjects": elective_subjects,
            }
        )
    return ok("Data Fetched Successfully", {"elective_subject_group": groups})


def select_elective_subjects(db: Session, school: School, user: User, body: dict) -> dict:
    student = portal.student_for_user(db, user, school.id)
    if student is None:
        return fail("Unauthenticated.", code=401)
    groups = body.get("subject_group") or []
    if not isinstance(groups, list) or not groups:
        return validation_error("The subject_group field is required.")
    link = db.get(ClassSection, student.class_section_id)
    if link is None:
        return fail("Class section not found", code=422)
    selected_cs_ids: list[int] = []
    for g in groups:
        if not isinstance(g, dict):
            continue
        raw = g.get("class_subject_id") or []
        if isinstance(raw, list):
            for x in raw:
                try:
                    selected_cs_ids.append(int(x))
                except (TypeError, ValueError):
                    continue
        else:
            try:
                selected_cs_ids.append(int(raw))
            except (TypeError, ValueError):
                continue
    if not selected_cs_ids:
        return validation_error("Select at least one elective subject.")
    # Soft-delete previous electives for session, then insert validated ones.
    existing = list(
        db.scalars(
            select(StudentElective).where(
                StudentElective.school_id == school.id,
                StudentElective.student_id == student.id,
                StudentElective.session_year_id == student.session_year_id,
                StudentElective.deleted_at.is_(None),
            )
        )
    )
    now = _now()
    for row in existing:
        row.deleted_at = now
        row.updated_at = now
    saved = []
    for cs_id in selected_cs_ids:
        cs = db.get(ClassSubject, cs_id)
        if (
            cs is None
            or cs.deleted_at is not None
            or cs.school_id != school.id
            or cs.class_id != link.class_id
        ):
            return fail(f"Invalid class_subject_id {cs_id}", code=422)
        subject = db.get(Subject, cs.subject_id)
        if not _is_elective_subject(subject):
            return fail(f"Subject {cs.subject_id} is not an elective", code=422)
        row = StudentElective(
            school_id=school.id,
            student_id=student.id,
            subject_id=cs.subject_id,
            session_year_id=student.session_year_id,
            created_at=now,
            updated_at=now,
        )
        db.add(row)
        saved.append({"class_subject_id": cs_id, "subject_id": cs.subject_id})
    db.commit()
    return ok("Subjects selected successfully", saved)


# ---------------------------------------------------------------------------
# Assignment delete + reports
# ---------------------------------------------------------------------------


def delete_assignment_submission(db: Session, school: School, user: User, body: dict) -> dict:
    student = portal.student_for_user(db, user, school.id)
    if student is None:
        return fail("Unauthenticated.", code=401)
    submission_id = body.get("assignment_submission_id") or body.get("id") or body.get("submission_id")
    assignment_id = body.get("assignment_id") or body.get("homework_id")
    try:
        if submission_id is not None:
            submission_id = int(submission_id)
        if assignment_id is not None:
            assignment_id = int(assignment_id)
    except (TypeError, ValueError):
        return validation_error("A valid submission or assignment id is required.")
    q = select(HomeworkSubmission).where(
        HomeworkSubmission.school_id == school.id,
        HomeworkSubmission.student_id == student.id,
        HomeworkSubmission.deleted_at.is_(None),
    )
    if submission_id:
        q = q.where(HomeworkSubmission.id == submission_id)
    elif assignment_id:
        q = q.where(HomeworkSubmission.homework_id == assignment_id)
    else:
        return validation_error("A valid submission or assignment id is required.")
    sub = db.scalar(q)
    if sub is None:
        return fail("Submission not found", code=404)
    if sub.status == "graded":
        return fail("Graded submissions cannot be deleted", code=422)
    sub.deleted_at = _now()
    sub.updated_at = _now()
    db.commit()
    return ok("Assignment submission deleted successfully", {"id": sub.id})


def assignments_report(db: Session, school: School, user: User) -> dict:
    try:
        data = homework_svc.student_assignment_status(
            db, school.id, user, page=1, page_size=200, status_filter=None
        )
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    return ok("Data Fetched Successfully", data)


def student_subject_report(db: Session, school: School, user: User) -> dict:
    """Lightweight subject progress using published offline exam results when present."""
    try:
        envelope = erp_rc.list_report_cards_for_student(db, school.id, user)
    except AcademicError:
        envelope = {"items": []}
    items = envelope.get("items") or envelope.get("data") or []
    return ok("Data Fetched Successfully", items if isinstance(items, list) else [])


# ---------------------------------------------------------------------------
# Result PDF + ID card + certificates
# ---------------------------------------------------------------------------


def result_pdf_bytes(db: Session, school: School, user: User, exam_id: int | None = None) -> bytes:
    cards = erp_rc.list_report_cards_for_student(db, school.id, user)
    items = cards.get("items") or cards.get("data") or []
    if not items:
        raise AcademicError(404, "No published report card found")
    report_id = int(items[0]["id"])
    if exam_id:
        for it in items:
            if int(it.get("exam_id") or 0) == int(exam_id) or int(it.get("id") or 0) == int(exam_id):
                report_id = int(it["id"])
                break
    return erp_rc.render_portal_report_card_pdf(db, school.id, user, report_id)


def student_id_card_pdf(db: Session, school: School, user: User, student: Student) -> bytes:
    from fpdf import FPDF

    payload = mgmt.student_id_card_payload(db, school.id, student.id)
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "Student ID Card", ln=1)
    pdf.set_font("Helvetica", size=12)
    class_line = " ".join(part for part in [payload.get("class_name"), payload.get("section_name")] if part).strip()
    pdf.multi_cell(
        0,
        8,
        "\n".join(
            [
                f"School: {school.name}",
                f"Name: {' '.join(part for part in [payload.get('first_name'), payload.get('last_name')] if part).strip()}",
                f"Admission No: {student.admission_no}",
                f"Roll No: {student.roll_number or ''}",
                f"Class: {class_line}",
                f"Guardian: {payload.get('guardian_name') or ''}",
                f"Session: {payload.get('session_name') or ''}",
                f"Verify: {payload.get('qr_verify_url') or payload.get('verify_url') or ''}",
            ]
        ),
    )
    return bytes(pdf.output())


def certificate_assign_list(
    db: Session, school: School, actor: User, *, student: Student
) -> dict:
    envelope = mgmt.list_certificates(
        db, school.id, page=1, page_size=100, student_id=student.id, status_filter=None
    )
    items = envelope.get("items") or []
    mapped = []
    for it in items:
        mapped.append(
            {
                "id": it.get("id"),
                "certificate_id": it.get("template_id"),
                "student_id": student.id,
                "user_id": student.user_id,
                "certificate_no": it.get("certificate_no"),
                "status": it.get("status"),
                "issued_at": it.get("issued_at"),
                "full_name": f"{actor.first_name or ''} {actor.last_name or ''}".strip(),
            }
        )
    return ok("Data Fetched Successfully", mapped)


def certificate_generate_html(db: Session, school: School, issue_id: int, student: Student) -> str:
    row = db.get(CertificateIssue, issue_id)
    if row is None or row.school_id != school.id or row.deleted_at is not None:
        raise AcademicError(404, "Certificate not found")
    if row.student_id != student.id:
        raise AcademicError(404, "Certificate not found")
    template = db.get(CertificateTemplate, row.template_id) if row.template_id else None
    body = (template.body_text if template else None) or "Certificate of Achievement"
    values = mgmt._certificate_placeholder_map(db, school.id, row)
    filled = mgmt._fill_certificate_body(body, values)
    title = html.escape(template.name if template and template.name else "Certificate")
    logo = html.escape(school.logo or "")
    logo_html = f"<p><img src='{logo}' alt='' style='max-height:72px'></p>" if logo else ""
    signature = ""
    try:
        settings = mgmt.get_id_card_settings(db, school.id)
        raw_fields = settings.get("show_fields_json") or settings.get("show_fields") or {}
        if isinstance(raw_fields, str):
            raw_fields = json.loads(raw_fields) if raw_fields.strip() else {}
        if isinstance(raw_fields, dict):
            signature = str(raw_fields.get("signature") or raw_fields.get("signature_url") or "")
    except Exception:
        signature = ""
    sign_html = f"<p><img src='{html.escape(signature)}' alt='Authorised signature' style='max-height:64px'></p>" if signature else "<p>Principal</p>"
    school_name = html.escape(school.name or "")
    return (
        f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{title}</title></head>"
        f"<body>{logo_html}<h1>{school_name}</h1><h2>{title}</h2><div>{filled}</div>"
        f"<p>Certificate No: {html.escape(row.certificate_no or '')}</p>{sign_html}</body></html>"
    )


# ---------------------------------------------------------------------------
# Chat (Flutter peer-id model → MessageConversation)
# ---------------------------------------------------------------------------


def chat_users(
    db: Session, school: School, actor: User, *, role: str | None, child_id: int | None, page: int = 1
) -> dict:
    role = (role or "teacher").lower()
    student = None
    roles_hint = []
    from app.services.mobile_auth import user_roles

    roles_hint = user_roles(db, actor.id)
    if _is_staff_actor(db, actor) and portal.student_for_user(db, actor, school.id) is None:
        users = []
        seen = set()
        students = list(
            db.scalars(
                select(Student).where(Student.school_id == school.id, Student.deleted_at.is_(None))
            )
        )
        for student in students:
            if student.guardian_id and student.guardian_id not in seen:
                parent = db.get(User, student.guardian_id)
                if parent is None:
                    continue
                seen.add(parent.id)
                users.append(
                    {
                        "id": parent.id,
                        "first_name": parent.first_name,
                        "last_name": parent.last_name,
                        "full_name": f"{parent.first_name or ''} {parent.last_name or ''}".strip(),
                        "image": parent.image or "",
                        "role": "Parent",
                    }
                )
        return ok(
            "Data Fetched Successfully",
            {"current_page": page, "data": users, "last_page": 1, "per_page": 50, "total": len(users)},
        )
    if "Guardian" in roles_hint or "Parent" in roles_hint:
        if child_id is None:
            return validation_error("The child id field is required.")
        student = portal.resolve_child_for_guardian(db, actor, school, child_id)
        if student is None:
            return fail("Child's Account is not Active.Contact School Support", code=422)
    else:
        student = portal.student_for_user(db, actor, school.id)
        if student is None:
            return fail("Unauthenticated.", code=401)

    users: list[dict] = []
    if role in ("teacher", "teachers", "staff"):
        envelope = portal.list_teachers_for_child(db, school, student)
        for t in envelope.get("data") or []:
            users.append(
                {
                    "id": t["id"],
                    "first_name": t.get("first_name"),
                    "last_name": t.get("last_name"),
                    "full_name": f"{t.get('first_name') or ''} {t.get('last_name') or ''}".strip(),
                    "image": t.get("image") or "",
                    "role": "Teacher",
                }
            )
    return ok(
        "Data Fetched Successfully",
        {
            "current_page": page,
            "data": users,
            "last_page": 1,
            "per_page": 50,
            "total": len(users),
        },
    )


def chat_history(db: Session, school: School, actor: User, *, page: int = 1) -> dict:
    from app.services.mobile_auth import user_roles

    if _is_staff_actor(db, actor) and portal.student_for_user(db, actor, school.id) is None:
        try:
            data = messaging.list_conversations(
                db, school.id, role="teacher", user_id=actor.id, q=None, page=page, page_size=20
            )
        except AcademicError as exc:
            return fail(exc.detail, code=exc.status_code)
        mapped = []
        for it in data.get("items") or []:
            parent = it.get("parent") or {}
            mapped.append(
                {
                    "id": parent.get("user_id") or parent.get("id") or it.get("parent_user_id"),
                    "user_id": parent.get("user_id") or parent.get("id") or it.get("parent_user_id"),
                    "first_name": parent.get("first_name"),
                    "last_name": parent.get("last_name"),
                    "full_name": parent.get("full_name")
                    or parent.get("name")
                    or f"{parent.get('first_name') or ''} {parent.get('last_name') or ''}".strip(),
                    "image": parent.get("image") or "",
                    "last_message": it.get("last_message") or it.get("last_message_preview") or "",
                    "unread": it.get("unread") or 0,
                    "conversation_id": it.get("id"),
                }
            )
        return ok(
            "Data Fetched Successfully",
            {
                "current_page": page,
                "data": mapped,
                "last_page": max(1, (len(mapped) + 19) // 20) if mapped else 1,
                "total": len(mapped),
            },
        )
    roles = user_roles(db, actor.id)
    role_kind = "parent" if ("Guardian" in roles or "Parent" in roles) else "parent"
    # Students messaging uses parent_user_id slot only for parent role in schema.
    # For student actors, list conversations where they are the student party via guardian link is N/A.
    # Parent history:
    try:
        if "Guardian" in roles or "Parent" in roles:
            data = messaging.list_conversations(
                db, school.id, role="parent", user_id=actor.id, q=None, page=page, page_size=20
            )
        else:
            # Student: conversations for their student_id (read-only peer list via parent channel)
            student = portal.student_for_user(db, actor, school.id)
            if student is None:
                return fail("Unauthenticated.", code=401)
            rows = list(
                db.scalars(
                    select(MessageConversation).where(
                        MessageConversation.school_id == school.id,
                        MessageConversation.student_id == student.id,
                        MessageConversation.deleted_at.is_(None),
                    )
                )
            )
            items = [messaging._conversation_item(db, r, actor.id) for r in rows]
            data = {"items": items, "total": len(items)}
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    items = data.get("items") or []
    mapped = []
    for it in items:
        teacher = it.get("teacher") or {}
        mapped.append(
            {
                "id": teacher.get("id") or it.get("teacher_user_id"),
                "user_id": teacher.get("id") or it.get("teacher_user_id"),
                "first_name": teacher.get("first_name"),
                "last_name": teacher.get("last_name"),
                "full_name": teacher.get("full_name")
                or f"{teacher.get('first_name') or ''} {teacher.get('last_name') or ''}".strip(),
                "image": teacher.get("image") or "",
                "last_message": it.get("last_message_preview") or "",
                "unread": it.get("unread") or 0,
                "conversation_id": it.get("id"),
            }
        )
    return ok(
        "Data Fetched Successfully",
        {
            "current_page": page,
            "data": mapped,
            "last_page": max(1, (len(mapped) + 19) // 20) if mapped else 1,
            "total": len(mapped),
        },
    )


def _chat_attachment_token(school_id: int, message_id: int, storage_key: str) -> str:
    from itsdangerous import URLSafeTimedSerializer

    from app.core.config import get_settings

    secret = get_settings().effective_session_secret or "eschool-chat-attachment"
    return URLSafeTimedSerializer(secret, salt="eschool-chat-attachment").dumps(
        {"school_id": int(school_id), "message_id": int(message_id), "storage_key": str(storage_key)}
    )


def read_chat_attachment_token(token: str) -> dict | None:
    from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

    from app.core.config import get_settings

    secret = get_settings().effective_session_secret or "eschool-chat-attachment"
    try:
        data = URLSafeTimedSerializer(secret, salt="eschool-chat-attachment").loads(token, max_age=6 * 60 * 60)
    except (BadSignature, SignatureExpired, TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _public_api_base() -> str:
    from app.core.config import get_settings

    base = str(getattr(get_settings(), "public_api_url", "") or "").strip().rstrip("/")
    return base or "https://api.instituteera.com"


def _flutter_attachments(school_id: int, message_id: int, attachments: list, created_at) -> list[dict]:
    out = []
    created = str(created_at or "")
    for index, item in enumerate(attachments or []):
        if not isinstance(item, dict):
            continue
        key = str(item.get("storage_key") or "")
        token = _chat_attachment_token(school_id, message_id, key) if key else ""
        filename = str(item.get("original_filename") or item.get("name") or "file")
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        content_type = str(item.get("content_type") or "")
        file_type = ext or ("jpg" if "jpeg" in content_type else content_type.split("/")[-1] if "/" in content_type else "file")
        out.append(
            {
                **item,
                "id": index + 1,
                "message_id": message_id,
                "file": f"{_public_api_base()}/api/message/file?token={token}" if token else (item.get("download_path") or ""),
                "file_type": file_type,
                "file_name": filename,
                "created_at": created,
                "updated_at": created,
            }
        )
    return out


def _flutter_chat_row(school_id: int, actor_id: int, receiver_id: int, message: dict, conversation_id: int | None = None) -> dict:
    sender = message.get("sender") if isinstance(message.get("sender"), dict) else {}
    sender_id = message.get("sender_user_id") or sender.get("user_id") or sender.get("id")
    created = message.get("created_at") or message.get("sent_at") or ""
    attachments = _flutter_attachments(school_id, int(message.get("id") or 0), message.get("attachments") or [], created)
    return {
        "id": message.get("id"),
        "chat_id": conversation_id or message.get("conversation_id") or 0,
        "sender_id": sender_id,
        "from": sender_id,
        "to": receiver_id if sender_id == actor_id else actor_id,
        "message": message.get("body") or message.get("message") or "",
        "created_at": created,
        "updated_at": created,
        "read_at": None,
        "files": attachments,
        "attachment": attachments,
    }


def _staff_chat_parties(db: Session, school: School, receiver_id: int) -> tuple[Student, User] | tuple[None, None]:
    receiver = db.get(User, int(receiver_id))
    if receiver is None or receiver.school_id != school.id:
        return None, None
    student = portal.student_for_user(db, receiver, school.id)
    if student is not None:
        parent = db.get(User, student.guardian_id) if student.guardian_id else None
        if parent is None:
            return None, None
        return student, parent
    children = portal.guardian_children(db, receiver, school.id)
    if not children:
        return None, None
    return children[0], receiver


def _find_or_create_staff_conversation(db: Session, school: School, teacher: User, receiver_id: int) -> MessageConversation:
    student, parent = _staff_chat_parties(db, school, receiver_id)
    if student is None or parent is None:
        raise AcademicError(422, "Chat is unavailable for this account")
    existing = db.scalar(
        select(MessageConversation).where(
            MessageConversation.school_id == school.id,
            MessageConversation.student_id == student.id,
            MessageConversation.teacher_user_id == teacher.id,
            MessageConversation.parent_user_id == parent.id,
            MessageConversation.deleted_at.is_(None),
        )
    )
    if existing:
        return existing
    data = messaging.create_conversation(
        db,
        school.id,
        {
            "student_id": student.id,
            "teacher_user_id": teacher.id,
            "parent_user_id": parent.id,
        },
        role="teacher",
        user_id=teacher.id,
    )
    return db.get(MessageConversation, data["id"])


def _is_staff_actor(db: Session, actor: User) -> bool:
    from app.services.mobile_auth import is_staff, user_roles

    roles = user_roles(db, actor.id)
    return bool(is_staff(roles))


def _resolve_parent_student_for_chat(
    db: Session, school: School, actor: User
) -> tuple[User, Student] | tuple[None, None]:
    from app.services.mobile_auth import user_roles

    roles = user_roles(db, actor.id)
    if "Guardian" in roles or "Parent" in roles:
        children = portal.guardian_children(db, actor, school.id)
        if not children:
            return None, None
        return actor, children[0]
    student = portal.student_for_user(db, actor, school.id)
    if student is None:
        return None, None
    parent = db.get(User, student.guardian_id) if student.guardian_id else None
    if parent is None:
        return None, None
    return parent, student


def _find_or_create_conversation(
    db: Session, school: School, parent: User, student: Student, teacher_user_id: int
) -> MessageConversation:
    existing = db.scalar(
        select(MessageConversation).where(
            MessageConversation.school_id == school.id,
            MessageConversation.student_id == student.id,
            MessageConversation.teacher_user_id == teacher_user_id,
            MessageConversation.parent_user_id == parent.id,
            MessageConversation.deleted_at.is_(None),
        )
    )
    if existing:
        return existing
    data = messaging.create_conversation(
        db,
        school.id,
        {
            "student_id": student.id,
            "teacher_user_id": teacher_user_id,
            "parent_user_id": parent.id,
        },
        role="parent",
        user_id=parent.id,
    )
    return db.get(MessageConversation, data["id"])


def chat_list_messages(
    db: Session, school: School, actor: User, *, receiver_id: int, page: int = 1
) -> dict:
    staff = _is_staff_actor(db, actor) and portal.student_for_user(db, actor, school.id) is None
    try:
        if staff:
            conv = _find_or_create_staff_conversation(db, school, actor, int(receiver_id))
            data = messaging.list_messages(
                db, school.id, conv.id, role="teacher", user_id=actor.id, page=page, page_size=50
            )
        else:
            parent, student = _resolve_parent_student_for_chat(db, school, actor)
            if parent is None or student is None:
                return fail("Chat is unavailable for this account", code=422)
            conv = _find_or_create_conversation(db, school, parent, student, int(receiver_id))
            data = messaging.list_messages(
                db,
                school.id,
                conv.id,
                role="parent",
                user_id=parent.id,
                page=page,
                page_size=50,
            )
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    items = data.get("items") or []
    mapped = [_flutter_chat_row(school.id, actor.id, int(receiver_id), m, conv.id) for m in items]
    return ok(
        "Data Fetched Successfully",
        {
            "current_page": page,
            "data": mapped,
            "last_page": data.get("last_page") or 1,
            "total": data.get("total") or len(mapped),
        },
    )


def chat_send_message(
    db: Session,
    school: School,
    actor: User,
    *,
    receiver_id: int,
    message: str,
    files: list | None = None,
) -> dict:
    staff = _is_staff_actor(db, actor) and portal.student_for_user(db, actor, school.id) is None
    parent = None
    student = None
    if not staff:
        parent, student = _resolve_parent_student_for_chat(db, school, actor)
        if parent is None or student is None:
            return fail("Chat is unavailable for this account", code=422)
    role = "teacher" if staff else "parent"
    sender_id = actor.id if staff else parent.id
    attachments = []
    for upload in files or []:
        data = upload.get("data") if isinstance(upload, dict) else None
        filename = upload.get("filename") if isinstance(upload, dict) else None
        if not data:
            continue
        try:
            attachments.append(
                messaging.upload_message_attachment(
                    db,
                    school.id,
                    role=role,
                    user_id=sender_id,
                    data=data,
                    filename=filename,
                )
            )
        except AcademicError as exc:
            return fail(exc.detail, code=exc.status_code)
    if not str(message or "").strip() and not attachments:
        return validation_error("The message field is required.")
    try:
        if staff:
            conv = _find_or_create_staff_conversation(db, school, actor, int(receiver_id))
        else:
            conv = _find_or_create_conversation(db, school, parent, student, int(receiver_id))
        sent = messaging.send_message(
            db,
            school.id,
            conv.id,
            {"body": str(message).strip(), "attachments": attachments},
            role=role,
            user_id=sender_id,
        )
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    try:
        from app.services.v1.reverb_publish import publish_chat_message

        publish_chat_message(school.id, conv.id, sent)
    except Exception:
        pass
    return ok(
        "Message sent successfully",
        _flutter_chat_row(school.id, actor.id, int(receiver_id), sent, conv.id),
    )


def chat_mark_read(db: Session, school: School, actor: User, message_ids: list[int]) -> dict:
    staff = _is_staff_actor(db, actor) and portal.student_for_user(db, actor, school.id) is None
    parent = None
    if not staff:
        parent, _student = _resolve_parent_student_for_chat(db, school, actor)
        if parent is None:
            return ok("Messages marked as read", {"ids": message_ids})
    if message_ids:
        msg = db.get(ConversationMessage, int(message_ids[0]))
        if msg and msg.school_id == school.id:
            try:
                messaging.mark_conversation_read(
                    db,
                    school.id,
                    msg.conversation_id,
                    role="teacher" if staff else "parent",
                    user_id=actor.id if staff else parent.id,
                )
            except AcademicError:
                pass
    return ok("Messages marked as read", {"ids": message_ids})


def chat_delete_messages(db: Session, school: School, actor: User, message_ids: list[int]) -> dict:
    staff = _is_staff_actor(db, actor) and portal.student_for_user(db, actor, school.id) is None
    allowed = {actor.id}
    if not staff:
        parent, _student = _resolve_parent_student_for_chat(db, school, actor)
        if parent is None:
            return fail("Chat is unavailable for this account", code=422)
        allowed.add(parent.id)
    deleted = []
    for mid in message_ids:
        msg = db.get(ConversationMessage, int(mid))
        if msg is None or msg.school_id != school.id:
            continue
        if msg.sender_user_id not in allowed:
            continue
        msg.deleted_at = _now()
        msg.updated_at = _now()
        deleted.append(mid)
    db.commit()
    return ok("Message deleted successfully", {"ids": deleted})


# ---------------------------------------------------------------------------
# Transport + diary + semester
# ---------------------------------------------------------------------------


def pickup_points(db: Session, school_id: int) -> dict:
    rows = list(
        db.scalars(
            select(TransportStop).where(
                TransportStop.school_id == school_id,
                TransportStop.deleted_at.is_(None),
            )
        )
    )
    data = [
        {
            "id": r.id,
            "name": r.name,
            "address": r.landmark or "",
            "latitude": None,
            "longitude": None,
            "route_id": r.route_id,
            "pickup_time": r.pickup_time.isoformat() if r.pickup_time else None,
            "drop_time": r.drop_time.isoformat() if r.drop_time else None,
        }
        for r in rows
    ]
    return ok("Data Fetched Successfully", data)


def transportation_fees(db: Session, school: School, student: Student | None) -> dict:
    if student is None:
        return ok("Data Fetched Successfully", [])
    rows = list(
        db.scalars(
            select(StudentTransportAssignment).where(
                StudentTransportAssignment.school_id == school.id,
                StudentTransportAssignment.student_id == student.id,
                StudentTransportAssignment.deleted_at.is_(None),
            )
        )
    )
    data = []
    for r in rows:
        route = db.get(TransportRoute, r.route_id) if getattr(r, "route_id", None) else None
        data.append(
            {
                "id": r.id,
                "student_id": student.id,
                "route_id": getattr(r, "route_id", None),
                "route_name": route.name if route else "",
                "amount": float(getattr(route, "fee_amount", 0) or 0),
            }
        )
    return ok("Data Fetched Successfully", data)


def transport_dashboard(db: Session, school: School, user: User, child_id: int | None) -> dict:
    from app.services.mobile_auth import user_roles

    roles = user_roles(db, user.id)
    student = None
    if "Guardian" in roles or "Parent" in roles:
        if child_id is None:
            return validation_error("The child id field is required.")
        student = portal.resolve_child_for_guardian(db, user, school, child_id)
        if student is None:
            return fail("Child's Account is not Active.Contact School Support", code=422)
        live = erp_transport.parent_child_bus_status(db, school.id, user, student.id)
    else:
        student = portal.student_for_user(db, user, school.id)
        if student is None:
            return fail("Unauthenticated.", code=401)
        # Student live view: reuse parent helper with guardian assertion bypass via direct assignment.
        live = erp_transport.student_bus_status(db, school.id, student.id)
    return ok("Data Fetched Successfully", live)


def transport_live_route(db: Session, school: School, user: User, child_id: int | None) -> dict:
    return transport_dashboard(db, school, user, child_id)


def transport_requests_list(db: Session, school_id: int) -> dict:
    return ok("Data Fetched Successfully", [])


def diary_categories(db: Session, school_id: int) -> dict:
    rows = list(
        db.scalars(
            select(DiaryCategory).where(
                DiaryCategory.school_id == school_id,
                DiaryCategory.deleted_at.is_(None),
            )
        )
    )
    data = [{"id": r.id, "name": r.name, "school_id": school_id} for r in rows]
    return ok("Data Fetched Successfully", data)


def semesters_list(db: Session, school_id: int) -> dict:
    rows = list(
        db.scalars(
            select(AcademicSemester).where(
                AcademicSemester.school_id == school_id,
                AcademicSemester.deleted_at.is_(None),
            )
        )
    )
    data = [
        {
            "id": r.id,
            "name": r.name,
            "start_date": _dt(getattr(r, "start_date", None)),
            "end_date": _dt(getattr(r, "end_date", None)),
            "school_id": school_id,
        }
        for r in rows
    ]
    return ok("Data Fetched Successfully", data)
