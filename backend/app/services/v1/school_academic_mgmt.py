"""School-admin academic management wave (grading, fees, transport, reports, etc.)."""

from __future__ import annotations

import json
import re
import secrets
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Callable

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.tables import (
    AcademicSemester,
    AcademicShift,
    AcademicStream,
    Addon,
    AdmissionInquiry,
    Announcement,
    CertificateIssue,
    CertificateTemplate,
    ClassSection,
    DiaryCategory,
    Exam,
    Expense,
    ExpenseCategory,
    FeeAssignment,
    FeeConcession,
    FeePayment,
    FeeStructure,
    FeeStructureAmount,
    FeeType,
    GradingScale,
    GradingScaleBand,
    Holiday,
    IdCardSetting,
    IncomeCategory,
    IncomeRecord,
    Notification,
    OfflineExamResult,
    OnlineAssessment,
    OnlineAssessmentAttempt,
    OnlineAssessmentChoice,
    OnlineAssessmentQuestion,
    OnlineClass,
    Package,
    PayrollItem,
    PayrollRun,
    PayrollSetting,
    SalaryComponent,
    QuestionBankChoice,
    QuestionBankQuestion,
    ReportCard,
    School,
    SchoolGalleryItem,
    SchoolSlider,
    SessionYear,
    Staff,
    StaffAttendanceRecord,
    StaffQrAttendanceSetting,
    StaffTask,
    Student,
    StudentDiaryEntry,
    StudentElective,
    StudentPromotion,
    StudentTransfer,
    StudentTransportAssignment,
    Subject,
    Syllabus,
    TransportRoute,
    TransportStop,
    TransportVehicle,
    User,
)
from app.services.v1.school_academics import (
    AcademicError,
    _commit,
    _envelope,
    _now,
    _owned,
    _page,
    _same_school,
    _user_name,
)

_WRITE_BLOCKLIST = frozenset(
    {"school_id", "id", "deleted_at", "created_at", "updated_at"}
)


def sanitize_body(body: dict) -> dict:
    return {k: v for k, v in body.items() if k not in _WRITE_BLOCKLIST}


def _row_dict(row, extra: dict | None = None) -> dict:
    data: dict[str, Any] = {}
    for col in row.__table__.columns:
        val = getattr(row, col.name)
        if isinstance(val, datetime):
            data[col.name] = val.isoformat()
        elif isinstance(val, date):
            data[col.name] = val.isoformat()
        elif isinstance(val, time):
            data[col.name] = val.strftime("%H:%M:%S")
        elif isinstance(val, Decimal):
            data[col.name] = float(val)
        else:
            data[col.name] = val
    if extra:
        data.update(extra)
    return data


def _parse_date(value, field: str) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError) as exc:
        raise AcademicError(422, f"{field} must be YYYY-MM-DD") from exc


def _parse_time(value, field: str) -> time | None:
    if value is None or value == "":
        return None
    if isinstance(value, time):
        return value
    text = str(value).strip()
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            continue
    raise AcademicError(422, f"{field} must be HH:MM or HH:MM:SS")


def _parse_datetime(value, field: str) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo else value
    text = str(value).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
        return dt.replace(tzinfo=None) if dt.tzinfo else dt
    except ValueError as exc:
        raise AcademicError(422, f"{field} must be an ISO datetime") from exc


def _soft_delete(db: Session, row) -> dict:
    row.deleted_at = _now()
    if hasattr(row, "updated_at"):
        row.updated_at = _now()
    _commit(db)
    return {"id": row.id, "deleted": True}


def _list_active(
    db: Session,
    model,
    school_id: int,
    *,
    page: int = 1,
    page_size: int = 20,
    filters: Callable | None = None,
    order_by=None,
    serialize: Callable | None = None,
) -> dict:
    page, page_size = _page(page, page_size)
    query = db.query(model).filter(model.school_id == school_id)
    if hasattr(model, "deleted_at"):
        query = query.filter(model.deleted_at.is_(None))
    if filters:
        query = filters(query)
    total = query.count()
    order = order_by if order_by is not None else model.id.desc()
    rows = query.order_by(order).offset((page - 1) * page_size).limit(page_size).all()
    ser = serialize or _row_dict
    return _envelope([ser(r) for r in rows], total, page, page_size)


# ---------------------------------------------------------------------------
# Grading scales + bands
# ---------------------------------------------------------------------------


def letter_for_percentage(bands: list[dict], pct: float) -> str | None:
    """Pure band lookup. Inclusive min/max; first matching band wins (highest sort)."""
    rounded = round(float(pct), 2)
    for band in bands:
        lo = float(band["min_percent"])
        hi = float(band["max_percent"])
        if lo <= rounded <= hi:
            return str(band["letter"])
    return None


def _bands_for_scale(db: Session, school_id: int, scale_id: int) -> list[GradingScaleBand]:
    return (
        db.query(GradingScaleBand)
        .filter(
            GradingScaleBand.school_id == school_id,
            GradingScaleBand.grading_scale_id == scale_id,
            GradingScaleBand.deleted_at.is_(None),
        )
        .order_by(GradingScaleBand.sort_order.asc(), GradingScaleBand.min_percent.desc())
        .all()
    )


def _scale_item(db: Session, row: GradingScale) -> dict:
    bands = _bands_for_scale(db, row.school_id, row.id)
    return _row_dict(
        row,
        {
            "bands": [
                {
                    "id": b.id,
                    "letter": b.letter,
                    "min_percent": b.min_percent,
                    "max_percent": b.max_percent,
                    "grade_point": b.grade_point,
                    "remark": b.remark,
                    "is_pass": b.is_pass,
                    "sort_order": b.sort_order,
                }
                for b in bands
            ]
        },
    )


def _replace_bands(db: Session, school_id: int, scale_id: int, bands: list) -> None:
    if not isinstance(bands, list) or not bands:
        raise AcademicError(422, "bands must be a non-empty list")
    parsed: list[tuple[float, float, dict, int]] = []
    for i, raw in enumerate(bands):
        if not isinstance(raw, dict):
            raise AcademicError(422, "each band must be an object")
        letter = str(raw.get("letter") or raw.get("grade") or "").strip()
        if not letter:
            raise AcademicError(422, "band letter is required")
        try:
            lo = round(float(raw["min_percent"]), 2)
            hi = round(float(raw["max_percent"]), 2)
        except (KeyError, TypeError, ValueError) as exc:
            raise AcademicError(422, "band min_percent and max_percent are required") from exc
        if not (0 <= lo <= hi <= 100):
            raise AcademicError(422, "band percent range must satisfy 0 <= min <= max <= 100")
        parsed.append((lo, hi, raw, i))
    # Inclusive ranges must not overlap (contract); gaps of 0.01 allowed.
    ordered = sorted(parsed, key=lambda t: (t[0], t[1]))
    for idx in range(1, len(ordered)):
        prev_hi = ordered[idx - 1][1]
        cur_lo = ordered[idx][0]
        if cur_lo <= prev_hi:
            raise AcademicError(422, "grading bands must not overlap")
    now = _now()
    for old in _bands_for_scale(db, school_id, scale_id):
        old.deleted_at = now
        old.updated_at = now
    for lo, hi, raw, i in parsed:
        letter = str(raw.get("letter") or raw.get("grade") or "").strip()
        db.add(
            GradingScaleBand(
                school_id=school_id,
                grading_scale_id=scale_id,
                letter=letter,
                min_percent=lo,
                max_percent=hi,
                grade_point=float(raw["grade_point"]) if raw.get("grade_point") is not None else None,
                remark=(str(raw["remark"]).strip()[:255] if raw.get("remark") else None),
                is_pass=1 if raw.get("is_pass", True) in (True, 1, "1", "true") else 0,
                sort_order=int(raw.get("sort_order", i)),
                created_at=now,
                updated_at=now,
            )
        )


def list_grading_scales(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(
        db,
        GradingScale,
        school_id,
        page=page,
        page_size=page_size,
        serialize=lambda r: _scale_item(db, r),
    )


def get_grading_scale(db: Session, school_id: int, scale_id: int) -> dict:
    return _scale_item(db, _owned(db, GradingScale, scale_id, school_id))


def create_grading_scale(db: Session, school_id: int, body: dict) -> dict:
    name = str(body.get("name") or "").strip()
    if not name:
        raise AcademicError(422, "name is required")
    is_default = 1 if body.get("is_default") in (True, 1, "1", "true") else 0
    if is_default:
        db.query(GradingScale).filter(
            GradingScale.school_id == school_id, GradingScale.deleted_at.is_(None)
        ).update({GradingScale.is_default: 0}, synchronize_session=False)
    row = GradingScale(
        school_id=school_id,
        name=name,
        description=body.get("description"),
        is_default=is_default,
        status=int(body.get("status", 1)),
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    db.flush()
    bands = body.get("bands") or body.get("ranges") or []
    _replace_bands(db, school_id, row.id, bands)
    _commit(db)
    db.refresh(row)
    return _scale_item(db, row)


def update_grading_scale(db: Session, school_id: int, scale_id: int, body: dict) -> dict:
    row = _owned(db, GradingScale, scale_id, school_id)
    if "name" in body:
        name = str(body["name"] or "").strip()
        if not name:
            raise AcademicError(422, "name is required")
        row.name = name
    if "description" in body:
        row.description = body["description"]
    if "status" in body:
        row.status = int(body["status"])
    if "is_default" in body:
        is_default = 1 if body["is_default"] in (True, 1, "1", "true") else 0
        if is_default:
            db.query(GradingScale).filter(
                GradingScale.school_id == school_id, GradingScale.deleted_at.is_(None)
            ).update({GradingScale.is_default: 0}, synchronize_session=False)
        row.is_default = is_default
    if "bands" in body or "ranges" in body:
        _replace_bands(db, school_id, row.id, body.get("bands") or body.get("ranges") or [])
    row.updated_at = _now()
    _commit(db)
    db.refresh(row)
    return _scale_item(db, row)


def soft_delete_grading_scale(db: Session, school_id: int, scale_id: int) -> dict:
    row = _owned(db, GradingScale, scale_id, school_id)
    if row.is_default:
        raise AcademicError(409, "Choose another default scale before deleting this one")
    now = _now()
    for b in _bands_for_scale(db, school_id, scale_id):
        b.deleted_at = now
        b.updated_at = now
    return _soft_delete(db, row)


def letter_for_scale(db: Session, school_id: int, scale_id: int, pct: float) -> str | None:
    bands = [
        {"letter": b.letter, "min_percent": b.min_percent, "max_percent": b.max_percent}
        for b in _bands_for_scale(db, school_id, scale_id)
    ]
    return letter_for_percentage(bands, pct)


# ---------------------------------------------------------------------------
# Report cards
# ---------------------------------------------------------------------------


def _default_scale_id(db: Session, school_id: int) -> int | None:
    row = (
        db.query(GradingScale)
        .filter(
            GradingScale.school_id == school_id,
            GradingScale.deleted_at.is_(None),
            GradingScale.is_default == 1,
        )
        .first()
    )
    return row.id if row else None


def generate_report_cards(
    db: Session,
    school_id: int,
    exam_id: int,
    grading_scale_id: int | None = None,
) -> dict:
    exam = _owned(db, Exam, exam_id, school_id)
    scale_id = grading_scale_id or _default_scale_id(db, school_id)
    if scale_id is not None:
        _owned(db, GradingScale, scale_id, school_id)
    results = (
        db.query(OfflineExamResult)
        .filter(
            OfflineExamResult.school_id == school_id,
            OfflineExamResult.exam_id == exam.id,
            OfflineExamResult.deleted_at.is_(None),
        )
        .all()
    )
    if not results:
        raise AcademicError(422, "No processed offline exam results for this exam")
    now = _now()
    created = 0
    items = []
    for res in results:
        letter = letter_for_scale(db, school_id, scale_id, res.percentage) if scale_id else None
        existing = (
            db.query(ReportCard)
            .filter(
                ReportCard.school_id == school_id,
                ReportCard.exam_id == exam.id,
                ReportCard.student_id == res.student_id,
                ReportCard.deleted_at.is_(None),
            )
            .first()
        )
        if existing:
            existing.grading_scale_id = scale_id
            existing.percentage = res.percentage
            existing.letter_grade = letter
            existing.passed = res.passed
            existing.subjects_json = res.subjects_json
            existing.generated_at = now
            existing.updated_at = now
            row = existing
        else:
            row = ReportCard(
                school_id=school_id,
                exam_id=exam.id,
                student_id=res.student_id,
                grading_scale_id=scale_id,
                percentage=res.percentage,
                letter_grade=letter,
                passed=res.passed,
                subjects_json=res.subjects_json,
                generated_at=now,
                created_at=now,
                updated_at=now,
            )
            db.add(row)
            created += 1
        db.flush()
        items.append(_row_dict(row))
    _commit(db)
    return {"exam_id": exam.id, "created": created, "items": items, "total": len(items)}


def list_report_cards(
    db: Session,
    school_id: int,
    *,
    page: int = 1,
    page_size: int = 20,
    exam_id: int | None = None,
    student_id: int | None = None,
) -> dict:
    def filt(q):
        if exam_id is not None:
            q = q.filter(ReportCard.exam_id == exam_id)
        if student_id is not None:
            q = q.filter(ReportCard.student_id == student_id)
        return q

    return _list_active(db, ReportCard, school_id, page=page, page_size=page_size, filters=filt)


def get_report_card(db: Session, school_id: int, report_id: int) -> dict:
    return _row_dict(_owned(db, ReportCard, report_id, school_id))


# ---------------------------------------------------------------------------
# Question bank
# ---------------------------------------------------------------------------


def _qb_choices(db: Session, school_id: int, question_id: int) -> list[QuestionBankChoice]:
    return (
        db.query(QuestionBankChoice)
        .filter(
            QuestionBankChoice.school_id == school_id,
            QuestionBankChoice.question_id == question_id,
            QuestionBankChoice.deleted_at.is_(None),
        )
        .order_by(QuestionBankChoice.sort_order.asc(), QuestionBankChoice.id.asc())
        .all()
    )


def _qb_item(db: Session, row: QuestionBankQuestion) -> dict:
    choices = _qb_choices(db, row.school_id, row.id)
    return _row_dict(
        row,
        {
            "choices": [
                {
                    "id": c.id,
                    "choice_text": c.choice_text,
                    "is_correct": c.is_correct,
                    "sort_order": c.sort_order,
                }
                for c in choices
            ]
        },
    )


def _validate_qb_choices(choices: list, question_type: str = "mcq") -> list[dict]:
    from app.services.v1.question_types import validate_choices

    return validate_choices(choices, question_type=question_type)


def list_question_bank(
    db: Session,
    school_id: int,
    *,
    page: int = 1,
    page_size: int = 20,
    subject_id: int | None = None,
    q: str = "",
) -> dict:
    def filt(query):
        if subject_id is not None:
            query = query.filter(QuestionBankQuestion.subject_id == subject_id)
        if q.strip():
            like = f"%{q.strip()}%"
            query = query.filter(QuestionBankQuestion.question_text.ilike(like))
        return query

    return _list_active(
        db,
        QuestionBankQuestion,
        school_id,
        page=page,
        page_size=page_size,
        filters=filt,
        serialize=lambda r: _qb_item(db, r),
    )


def get_question_bank(db: Session, school_id: int, question_id: int) -> dict:
    return _qb_item(db, _owned(db, QuestionBankQuestion, question_id, school_id))


def create_question_bank(db: Session, school_id: int, body: dict) -> dict:
    text_v = str(body.get("question_text") or "").strip()
    if not text_v:
        raise AcademicError(422, "question_text is required")
    try:
        marks = float(body.get("marks"))
    except (TypeError, ValueError) as exc:
        raise AcademicError(422, "marks is required") from exc
    if marks <= 0:
        raise AcademicError(422, "marks must be > 0")
    subject_id = body.get("subject_id")
    if subject_id is not None:
        _same_school(db, Subject, int(subject_id), school_id, "Subject")
    from app.services.v1.question_types import normalize_question_type

    question_type = normalize_question_type(body.get("question_type"))
    choices = _validate_qb_choices(body.get("choices") or [], question_type=question_type)
    class_section_id = body.get("class_section_id")
    if class_section_id not in (None, ""):
        _same_school(db, ClassSection, int(class_section_id), school_id, "Class section")
        class_section_id = int(class_section_id)
    else:
        class_section_id = None
    difficulty = str(body.get("difficulty") or "").strip()[:32] or None
    row = QuestionBankQuestion(
        school_id=school_id,
        subject_id=int(subject_id) if subject_id is not None else None,
        question_text=text_v,
        topic=(str(body["topic"]).strip()[:255] if body.get("topic") else None),
        question_type=question_type,
        marks=marks,
        difficulty=difficulty,
        class_section_id=class_section_id,
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    db.flush()
    for c in choices:
        db.add(
            QuestionBankChoice(
                school_id=school_id,
                question_id=row.id,
                choice_text=c["choice_text"],
                is_correct=c["is_correct"],
                sort_order=c["sort_order"],
                created_at=_now(),
                updated_at=_now(),
            )
        )
    _commit(db)
    db.refresh(row)
    return _qb_item(db, row)


def update_question_bank(db: Session, school_id: int, question_id: int, body: dict) -> dict:
    row = _owned(db, QuestionBankQuestion, question_id, school_id)
    if "question_text" in body:
        text_v = str(body["question_text"] or "").strip()
        if not text_v:
            raise AcademicError(422, "question_text is required")
        row.question_text = text_v
    if "marks" in body:
        marks = float(body["marks"])
        if marks <= 0:
            raise AcademicError(422, "marks must be > 0")
        row.marks = marks
    if "topic" in body:
        row.topic = str(body["topic"]).strip()[:255] if body["topic"] is not None else None
    if "subject_id" in body:
        sid = body["subject_id"]
        if sid is not None:
            _same_school(db, Subject, int(sid), school_id, "Subject")
            row.subject_id = int(sid)
        else:
            row.subject_id = None
    if "question_type" in body:
        from app.services.v1.question_types import normalize_question_type

        row.question_type = normalize_question_type(body.get("question_type"))
    if "difficulty" in body:
        row.difficulty = str(body.get("difficulty") or "").strip()[:32] or None
    if "class_section_id" in body:
        class_section_id = body.get("class_section_id")
        if class_section_id not in (None, ""):
            _same_school(db, ClassSection, int(class_section_id), school_id, "Class section")
            row.class_section_id = int(class_section_id)
        else:
            row.class_section_id = None
    if "choices" in body:
        choices = _validate_qb_choices(body["choices"], question_type=row.question_type or "mcq")
        now = _now()
        for old in _qb_choices(db, school_id, row.id):
            old.deleted_at = now
            old.updated_at = now
        for c in choices:
            db.add(
                QuestionBankChoice(
                    school_id=school_id,
                    question_id=row.id,
                    choice_text=c["choice_text"],
                    is_correct=c["is_correct"],
                    sort_order=c["sort_order"],
                    created_at=now,
                    updated_at=now,
                )
            )
    row.updated_at = _now()
    _commit(db)
    db.refresh(row)
    return _qb_item(db, row)


def soft_delete_question_bank(db: Session, school_id: int, question_id: int) -> dict:
    row = _owned(db, QuestionBankQuestion, question_id, school_id)
    now = _now()
    for c in _qb_choices(db, school_id, row.id):
        c.deleted_at = now
        c.updated_at = now
    return _soft_delete(db, row)


def copy_questions_to_assessment(
    db: Session, school_id: int, assessment_id: int, question_ids: list[int]
) -> dict:
    assessment = _owned(db, OnlineAssessment, assessment_id, school_id)
    if not question_ids:
        raise AcademicError(422, "question_ids is required")
    attempts = (
        db.query(func.count(OnlineAssessmentAttempt.id))
        .filter(
            OnlineAssessmentAttempt.school_id == school_id,
            OnlineAssessmentAttempt.assessment_id == assessment.id,
            OnlineAssessmentAttempt.deleted_at.is_(None),
        )
        .scalar()
        or 0
    )
    if assessment.status != "draft" and int(attempts) > 0:
        raise AcademicError(422, "Cannot add questions after attempts exist on a non-draft exam")

    max_sort = (
        db.query(func.max(OnlineAssessmentQuestion.sort_order))
        .filter(
            OnlineAssessmentQuestion.school_id == school_id,
            OnlineAssessmentQuestion.assessment_id == assessment.id,
            OnlineAssessmentQuestion.deleted_at.is_(None),
        )
        .scalar()
        or 0
    )
    copied = []
    for qid in question_ids:
        src = _owned(db, QuestionBankQuestion, int(qid), school_id)
        max_sort += 1
        q = OnlineAssessmentQuestion(
            school_id=school_id,
            branch_id=int(getattr(assessment, "branch_id", 0) or 0),
            assessment_id=assessment.id,
            question_text=src.question_text,
            topic=src.topic,
            question_type=src.question_type or "mcq",
            marks=src.marks,
            sort_order=max_sort,
            version=1,
            created_at=_now(),
            updated_at=_now(),
        )
        db.add(q)
        db.flush()
        for c in _qb_choices(db, school_id, src.id):
            db.add(
                OnlineAssessmentChoice(
                    school_id=school_id,
                    branch_id=int(getattr(assessment, "branch_id", 0) or 0),
                    question_id=q.id,
                    choice_text=c.choice_text,
                    is_correct=c.is_correct,
                    sort_order=c.sort_order,
                    created_at=_now(),
                    updated_at=_now(),
                )
            )
        copied.append(q.id)
    _commit(db)
    return {"assessment_id": assessment.id, "copied_question_ids": copied, "count": len(copied)}


# ---------------------------------------------------------------------------
# Admission inquiries + holidays
# ---------------------------------------------------------------------------


def list_admission_inquiries(db: Session, school_id: int, page: int = 1, page_size: int = 20, status: str | None = None) -> dict:
    def filt(q):
        if status:
            q = q.filter(AdmissionInquiry.status == status)
        return q

    return _list_active(db, AdmissionInquiry, school_id, page=page, page_size=page_size, filters=filt)


def create_admission_inquiry(db: Session, school_id: int, body: dict) -> dict:
    name = str(body.get("student_name") or "").strip()
    if not name:
        raise AcademicError(422, "student_name is required")
    row = AdmissionInquiry(
        school_id=school_id,
        student_name=name,
        parent_name=(str(body["parent_name"]).strip() if body.get("parent_name") else None),
        email=(str(body["email"]).strip().lower() if body.get("email") else None),
        mobile=(str(body["mobile"]).strip() if body.get("mobile") else None),
        class_interested=(str(body["class_interested"]).strip() if body.get("class_interested") else None),
        message=body.get("message"),
        status=str(body.get("status") or "open"),
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def update_admission_inquiry(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    row = _owned(db, AdmissionInquiry, row_id, school_id)
    for key in ("student_name", "parent_name", "email", "mobile", "class_interested", "message", "status"):
        if key in body:
            val = body[key]
            if key == "student_name":
                val = str(val or "").strip()
                if not val:
                    raise AcademicError(422, "student_name is required")
            setattr(row, key, val)
    row.updated_at = _now()
    _commit(db)
    return _row_dict(row)


def soft_delete_admission_inquiry(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, AdmissionInquiry, row_id, school_id))


def list_holidays(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(
        db, Holiday, school_id, page=page, page_size=page_size, order_by=Holiday.holiday_date.asc()
    )


def create_holiday(db: Session, school_id: int, body: dict) -> dict:
    title = str(body.get("title") or "").strip()
    if not title:
        raise AcademicError(422, "title is required")
    if not body.get("holiday_date") and not body.get("date"):
        raise AcademicError(422, "holiday_date is required")
    row = Holiday(
        school_id=school_id,
        title=title,
        holiday_date=_parse_date(body.get("holiday_date") or body.get("date"), "holiday_date"),
        end_date=_parse_date(body["end_date"], "end_date") if body.get("end_date") else None,
        description=body.get("description"),
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def update_holiday(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    row = _owned(db, Holiday, row_id, school_id)
    if "title" in body:
        title = str(body["title"] or "").strip()
        if not title:
            raise AcademicError(422, "title is required")
        row.title = title
    if "holiday_date" in body or "date" in body:
        row.holiday_date = _parse_date(body.get("holiday_date") or body.get("date"), "holiday_date")
    if "end_date" in body:
        row.end_date = _parse_date(body["end_date"], "end_date") if body["end_date"] else None
    if "description" in body:
        row.description = body["description"]
    row.updated_at = _now()
    _commit(db)
    return _row_dict(row)


def soft_delete_holiday(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, Holiday, row_id, school_id))


# ---------------------------------------------------------------------------
# Students: electives, transfer, promote, reset password, bulk import
# ---------------------------------------------------------------------------


def list_student_electives(db: Session, school_id: int, student_id: int) -> dict:
    _owned(db, Student, student_id, school_id)
    rows = (
        db.query(StudentElective)
        .filter(
            StudentElective.school_id == school_id,
            StudentElective.student_id == student_id,
            StudentElective.deleted_at.is_(None),
        )
        .order_by(StudentElective.id.desc())
        .all()
    )
    return {"items": [_row_dict(r) for r in rows], "total": len(rows)}


def assign_student_elective(db: Session, school_id: int, student_id: int, body: dict) -> dict:
    _owned(db, Student, student_id, school_id)
    subject_id = int(body.get("subject_id") or 0)
    session_year_id = int(body.get("session_year_id") or 0)
    if not subject_id or not session_year_id:
        raise AcademicError(422, "subject_id and session_year_id are required")
    _same_school(db, Subject, subject_id, school_id, "Subject")
    _same_school(db, SessionYear, session_year_id, school_id, "Session year")
    row = StudentElective(
        school_id=school_id,
        student_id=student_id,
        subject_id=subject_id,
        session_year_id=session_year_id,
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def remove_student_elective(db: Session, school_id: int, student_id: int, elective_id: int) -> dict:
    _owned(db, Student, student_id, school_id)
    row = _owned(db, StudentElective, elective_id, school_id)
    if row.student_id != student_id:
        raise AcademicError(404, "Record not found")
    return _soft_delete(db, row)


def transfer_student(db: Session, school_id: int, student_id: int, body: dict) -> dict:
    student = _owned(db, Student, student_id, school_id)
    transfer_date = _parse_date(body.get("transfer_date") or date.today().isoformat(), "transfer_date")
    hist = StudentTransfer(
        school_id=school_id,
        student_id=student.id,
        from_class_section_id=student.class_section_id,
        to_school_name=(str(body["to_school_name"]).strip() if body.get("to_school_name") else None),
        reason=body.get("reason"),
        transfer_date=transfer_date,
        created_at=_now(),
        updated_at=_now(),
    )
    student.enrollment_status = "transferred"
    student.updated_at = _now()
    db.add(hist)
    _commit(db)
    db.refresh(hist)
    return _row_dict(hist, {"enrollment_status": student.enrollment_status})


def promote_students(db: Session, school_id: int, body: dict) -> dict:
    student_ids = body.get("student_ids") or []
    to_cs = int(body.get("to_class_section_id") or 0)
    if not student_ids or not to_cs:
        raise AcademicError(422, "student_ids and to_class_section_id are required")
    _same_school(db, ClassSection, to_cs, school_id, "Class section")
    to_session = body.get("to_session_year_id")
    if to_session is not None:
        _same_school(db, SessionYear, int(to_session), school_id, "Session year")
    now = _now()
    promoted = []
    for sid in student_ids:
        student = _owned(db, Student, int(sid), school_id)
        hist = StudentPromotion(
            school_id=school_id,
            student_id=student.id,
            from_class_section_id=student.class_section_id,
            to_class_section_id=to_cs,
            from_session_year_id=student.session_year_id,
            to_session_year_id=int(to_session) if to_session is not None else student.session_year_id,
            promoted_at=now,
            created_at=now,
            updated_at=now,
        )
        student.class_section_id = to_cs
        if to_session is not None:
            student.session_year_id = int(to_session)
        student.updated_at = now
        db.add(hist)
        promoted.append(student.id)
    _commit(db)
    return {"promoted": promoted, "count": len(promoted)}


def reset_student_password(db: Session, school_id: int, student_id: int, body: dict) -> dict:
    student = _owned(db, Student, student_id, school_id)
    password = str(body.get("password") or "").strip()
    if len(password) < 8:
        raise AcademicError(422, "password must be at least 8 characters")
    user = db.get(User, student.user_id)
    if user is None or user.school_id != school_id or user.deleted_at is not None:
        raise AcademicError(404, "Student user not found")
    user.password = hash_password(password)
    user.updated_at = _now()
    _commit(db)
    return {"student_id": student.id, "user_id": user.id, "reset": True}


def bulk_import_students(
    db: Session, school_id: int, rows: list[dict], *, branch_id: int | None = None
) -> dict:
    if not isinstance(rows, list) or not rows:
        raise AcademicError(422, "rows must be a non-empty list")
    if len(rows) > 500:
        raise AcademicError(422, "at most 500 students per import")
    errors: list[dict] = []
    prepared: list[dict] = []
    for idx, raw in enumerate(rows):
        try:
            if not isinstance(raw, dict):
                raise AcademicError(422, "row must be an object")
            for req in ("first_name", "last_name", "email", "admission_no", "class_section_id", "session_year_id", "guardian_id", "admission_date"):
                if raw.get(req) in (None, ""):
                    raise AcademicError(422, f"{req} is required")
            _same_school(db, ClassSection, int(raw["class_section_id"]), school_id, "Class section")
            _same_school(db, SessionYear, int(raw["session_year_id"]), school_id, "Session year")
            _same_school(db, User, int(raw["guardian_id"]), school_id, "Guardian")
            prepared.append(
                {
                    "first_name": str(raw["first_name"]).strip(),
                    "last_name": str(raw["last_name"]).strip(),
                    "email": str(raw["email"]).strip().lower(),
                    "admission_no": str(raw["admission_no"]).strip(),
                    "roll_number": raw.get("roll_number"),
                    "admission_date": _parse_date(raw["admission_date"], "admission_date"),
                    "class_section_id": int(raw["class_section_id"]),
                    "session_year_id": int(raw["session_year_id"]),
                    "guardian_id": int(raw["guardian_id"]),
                    "password": str(raw["password"]).strip() if raw.get("password") else secrets.token_urlsafe(18),
                }
            )
        except AcademicError as exc:
            errors.append({"row": idx, "detail": exc.detail})
    if errors:
        raise AcademicError(422, json.dumps({"errors": errors}))
    from app.services.v1.school_people import _link_guardian_row

    created = 0
    items: list[dict] = []
    try:
        for item in prepared:
            user = User(
                first_name=item["first_name"],
                last_name=item["last_name"],
                email=item["email"],
                password=hash_password(item["password"]),
                status=1,
                school_id=school_id,
                created_at=_now(),
                updated_at=_now(),
            )
            db.add(user)
            db.flush()
            from app.services.v1.school_branches import resolve_required_branch_id

            db.add(
                Student(
                    user_id=user.id,
                    class_section_id=item["class_section_id"],
                    admission_no=item["admission_no"],
                    roll_number=item["roll_number"],
                    admission_date=item["admission_date"],
                    school_id=school_id,
                    branch_id=resolve_required_branch_id(db, school_id, branch_id),
                    guardian_id=item["guardian_id"],
                    session_year_id=item["session_year_id"],
                    enrollment_status="admitted",
                    created_at=_now(),
                    updated_at=_now(),
                )
            )
            db.flush()
            student = (
                db.query(Student)
                .filter(Student.school_id == school_id, Student.user_id == user.id)
                .one()
            )
            # Same link normal admission makes. Without it a parent who has another linked
            # child never sees this one in the app.
            _link_guardian_row(
                db,
                school_id,
                student,
                db.get(User, item["guardian_id"]),
                "Guardian",
                make_primary=True,
            )
            items.append(
                {
                    "id": student.id,
                    "user_id": user.id,
                    "admission_no": student.admission_no,
                    "name": f"{item['first_name']} {item['last_name']}".strip(),
                    "class_section_id": student.class_section_id,
                }
            )
            created += 1
        _commit(db)
    except AcademicError:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        from app.services.v1.db_integrity import raise_mapped_integrity_error

        raise_mapped_integrity_error(
            exc, error_factory=lambda status, detail: AcademicError(status, detail)
        )
    return {"created": created, "items": items}


# ---------------------------------------------------------------------------
# Fees
# ---------------------------------------------------------------------------


def list_fee_types(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(db, FeeType, school_id, page=page, page_size=page_size)


def create_fee_type(db: Session, school_id: int, body: dict) -> dict:
    name = str(body.get("name") or "").strip()
    if not name:
        raise AcademicError(422, "name is required")
    row = FeeType(
        school_id=school_id,
        name=name,
        category=str(body.get("category") or "other"),
        description=body.get("description"),
        status=int(body.get("status", 1)),
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def update_fee_type(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    row = _owned(db, FeeType, row_id, school_id)
    if "name" in body:
        name = str(body["name"] or "").strip()
        if not name:
            raise AcademicError(422, "name is required")
        row.name = name
    if "category" in body:
        row.category = str(body["category"])
    if "description" in body:
        row.description = body["description"]
    if "status" in body:
        row.status = int(body["status"])
    row.updated_at = _now()
    _commit(db)
    return _row_dict(row)


def soft_delete_fee_type(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, FeeType, row_id, school_id))


def _structure_amounts(db: Session, school_id: int, structure_id: int) -> list[FeeStructureAmount]:
    return (
        db.query(FeeStructureAmount)
        .filter(
            FeeStructureAmount.school_id == school_id,
            FeeStructureAmount.structure_id == structure_id,
            FeeStructureAmount.deleted_at.is_(None),
        )
        .all()
    )


def _structure_item(db: Session, row: FeeStructure) -> dict:
    from app.services.v1 import school_erp_fees as erp_fees

    amounts = _structure_amounts(db, row.school_id, row.id)
    total = erp_fees.inr_quantize(sum((erp_fees.inr_quantize(a.amount) for a in amounts), Decimal("0")))
    installment_payload = erp_fees.list_installments(db, row.school_id, row.id)
    installment_items = installment_payload.get("items") or []
    scheduled = erp_fees.inr_quantize(
        sum((erp_fees.inr_quantize(i["amount"]) for i in installment_items), Decimal("0"))
    )
    return _row_dict(
        row,
        {
            "amounts": [_row_dict(a) for a in amounts],
            "total": float(total),
            "installments": installment_items,
            # Additive: the schedule must add up to the total. False after the amounts changed
            # without a matching installment update (send both in the same PATCH).
            "installments_total": float(scheduled),
            "installments_match_total": (not installment_items) or scheduled == total,
        },
    )


def _amount_rows(amounts: list) -> list[tuple[int, Decimal]]:
    from app.services.v1 import school_erp_fees as erp_fees

    rows: list[tuple[int, Decimal]] = []
    for raw in amounts:
        fee_type_id = int(raw.get("fee_type_id") or 0)
        try:
            amount = erp_fees.inr_quantize(raw.get("amount") or 0)
        except (ArithmeticError, ValueError) as exc:
            raise AcademicError(422, "each amount needs fee_type_id and amount > 0") from exc
        if not fee_type_id or amount <= 0:
            raise AcademicError(422, "each amount needs fee_type_id and amount > 0")
        rows.append((fee_type_id, amount))
    return rows


def list_fee_structures(
    db: Session,
    school_id: int,
    page: int = 1,
    page_size: int = 20,
    *,
    branch_id: int | None = None,
) -> dict:
    def filt(q):
        if branch_id is not None and hasattr(FeeStructure, "branch_id"):
            q = q.filter(FeeStructure.branch_id == branch_id)
        return q

    return _list_active(
        db,
        FeeStructure,
        school_id,
        page=page,
        page_size=page_size,
        filters=filt,
        serialize=lambda r: _structure_item(db, r),
    )


def get_fee_structure(
    db: Session, school_id: int, row_id: int, *, branch_id: int | None = None
) -> dict:
    row = _owned(db, FeeStructure, row_id, school_id)
    if branch_id is not None and getattr(row, "branch_id", None) not in (None, branch_id):
        raise AcademicError(404, "Record not found")
    return _structure_item(db, row)


def create_fee_structure(
    db: Session, school_id: int, body: dict, *, branch_id: int | None = None
) -> dict:
    name = str(body.get("name") or "").strip()
    session_year_id = int(body.get("session_year_id") or 0)
    if not name or not session_year_id:
        raise AcademicError(422, "name and session_year_id are required")
    _same_school(db, SessionYear, session_year_id, school_id, "Session year")
    class_id = body.get("class_id")
    if class_id is not None:
        from app.models.tables import SchoolClass

        _same_school(db, SchoolClass, int(class_id), school_id, "Class")
    amounts = body.get("amounts") or body.get("items") or []
    if not isinstance(amounts, list) or not amounts:
        raise AcademicError(422, "amounts must be a non-empty list")
    resolved_branch = branch_id if branch_id is not None else body.get("branch_id")
    if resolved_branch is not None:
        resolved_branch = int(resolved_branch)
    row = FeeStructure(
        school_id=school_id,
        branch_id=resolved_branch,
        name=name,
        session_year_id=session_year_id,
        class_id=int(class_id) if class_id is not None else None,
        status=int(body.get("status", 1)),
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    db.flush()
    for fee_type_id, amount in _amount_rows(amounts):
        _owned(db, FeeType, fee_type_id, school_id)
        db.add(
            FeeStructureAmount(
                school_id=school_id,
                branch_id=resolved_branch,
                structure_id=row.id,
                fee_type_id=fee_type_id,
                amount=amount,
                created_at=_now(),
                updated_at=_now(),
            )
        )
    # Contract: a class structure applies to every enrolled student of that class in its
    # session. Assignments are created in the same transaction as the structure.
    assigned = None
    if row.class_id is not None and row.status == 1:
        db.flush()
        assigned = _assign_structure_to_class(db, school_id, row, branch_id=branch_id)
    installments = body.get("installments")
    if installments is not None:
        from app.services.v1 import school_erp_fees as erp_fees

        if not isinstance(installments, list):
            raise AcademicError(422, "installments must be a list")
        # Flush amounts so structure total is queryable; set_structure_installments commits.
        db.flush()
        erp_fees.set_structure_installments(db, school_id, row.id, installments)
        db.refresh(row)
    else:
        _commit(db)
        db.refresh(row)
    item = _structure_item(db, row)
    if assigned is not None:
        item["class_assignment"] = assigned
    return item


def update_fee_structure(
    db: Session,
    school_id: int,
    row_id: int,
    body: dict,
    *,
    branch_id: int | None = None,
) -> dict:
    row = _owned(db, FeeStructure, row_id, school_id)
    if branch_id is not None and getattr(row, "branch_id", None) not in (None, branch_id):
        raise AcademicError(404, "Record not found")
    if "name" in body:
        name = str(body["name"] or "").strip()
        if not name:
            raise AcademicError(422, "name is required")
        row.name = name
    if "status" in body:
        row.status = int(body["status"])
    if "amounts" in body or "items" in body:
        amounts = body.get("amounts") or body.get("items") or []
        if not isinstance(amounts, list) or not amounts:
            raise AcademicError(422, "amounts must be a non-empty list")
        now = _now()
        parsed = _amount_rows(amounts)
        for old in _structure_amounts(db, school_id, row.id):
            old.deleted_at = now
            old.updated_at = now
        for fee_type_id, amount in parsed:
            _owned(db, FeeType, fee_type_id, school_id)
            db.add(
                FeeStructureAmount(
                    school_id=school_id,
                    branch_id=getattr(row, "branch_id", None),
                    structure_id=row.id,
                    fee_type_id=fee_type_id,
                    amount=amount,
                    created_at=now,
                    updated_at=now,
                )
            )
    installments = body.get("installments")
    if installments is not None:
        from app.services.v1 import school_erp_fees as erp_fees

        if not isinstance(installments, list):
            raise AcademicError(422, "installments must be a list")
        row.updated_at = _now()
        db.flush()
        erp_fees.set_structure_installments(db, school_id, row.id, installments)
        db.refresh(row)
        return _structure_item(db, row)
    row.updated_at = _now()
    _commit(db)
    db.refresh(row)
    return _structure_item(db, row)


def soft_delete_fee_structure(
    db: Session, school_id: int, row_id: int, *, branch_id: int | None = None
) -> dict:
    row = _owned(db, FeeStructure, row_id, school_id)
    if branch_id is not None and getattr(row, "branch_id", None) not in (None, branch_id):
        raise AcademicError(404, "Record not found")
    now = _now()
    for a in _structure_amounts(db, school_id, row.id):
        a.deleted_at = now
        a.updated_at = now
    return _soft_delete(db, row)


def list_fee_assignments(
    db: Session,
    school_id: int,
    page: int = 1,
    page_size: int = 20,
    student_id: int | None = None,
    structure_id: int | None = None,
    *,
    branch_id: int | None = None,
) -> dict:
    def filt(q):
        if branch_id is not None and hasattr(FeeAssignment, "branch_id"):
            q = q.filter(FeeAssignment.branch_id == branch_id)
        if student_id is not None:
            q = q.filter(FeeAssignment.student_id == student_id)
        if structure_id is not None:
            q = q.filter(FeeAssignment.structure_id == structure_id)
        return q

    return _list_active(db, FeeAssignment, school_id, page=page, page_size=page_size, filters=filt)


def create_fee_assignment(
    db: Session, school_id: int, body: dict, *, branch_id: int | None = None
) -> dict:
    structure_id = int(body.get("structure_id") or 0)
    student_id = int(body.get("student_id") or 0)
    if not structure_id or not student_id:
        raise AcademicError(422, "structure_id and student_id are required")
    structure = _owned(db, FeeStructure, structure_id, school_id)
    student = _owned(db, Student, student_id, school_id)
    if branch_id is not None:
        if getattr(structure, "branch_id", None) not in (None, branch_id):
            raise AcademicError(422, "structure_id must belong to the active branch")
        if getattr(student, "branch_id", None) not in (None, branch_id):
            raise AcademicError(422, "student_id must belong to the active branch")
    if student.enrollment_status not in FEE_ENROLLED_STATUSES:
        raise AcademicError(422, "student is not currently enrolled")
    if _active_assignment(db, school_id, structure_id, student_id) is not None:
        # Includes a student who already pays this structure through their class.
        raise AcademicError(409, ASSIGNMENT_EXISTS_DETAIL)
    from app.services.v1.school_branches import resolve_required_branch_id

    resolved_branch = resolve_required_branch_id(
        db,
        school_id,
        branch_id
        if branch_id is not None
        else getattr(student, "branch_id", None) or getattr(structure, "branch_id", None),
    )
    row = FeeAssignment(
        school_id=school_id,
        branch_id=resolved_branch,
        structure_id=structure_id,
        student_id=student_id,
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        # A concurrent request assigned it first (unique index uq_fee_assignments_active).
        db.rollback()
        raise AcademicError(409, ASSIGNMENT_EXISTS_DETAIL) from None
    db.refresh(row)
    return _row_dict(row)


# Same enrolment rule as exams / homework / study materials.
FEE_ENROLLED_STATUSES = frozenset({"admitted", "active"})
ASSIGNMENT_EXISTS_DETAIL = "This student already has these fees"


def _active_assignment(
    db: Session, school_id: int, structure_id: int, student_id: int
) -> FeeAssignment | None:
    return (
        db.query(FeeAssignment)
        .filter(
            FeeAssignment.school_id == school_id,
            FeeAssignment.structure_id == structure_id,
            FeeAssignment.student_id == student_id,
            FeeAssignment.deleted_at.is_(None),
        )
        .first()
    )


def _class_students(
    db: Session, school_id: int, structure: FeeStructure, *, branch_id: int | None
) -> list[Student]:
    """Enrolled students of the structure's class in the structure's session."""
    q = (
        db.query(Student)
        .join(ClassSection, ClassSection.id == Student.class_section_id)
        .filter(
            Student.school_id == school_id,
            Student.session_year_id == structure.session_year_id,
            Student.deleted_at.is_(None),
            Student.enrollment_status.in_(tuple(FEE_ENROLLED_STATUSES)),
            ClassSection.school_id == school_id,
            ClassSection.class_id == structure.class_id,
            ClassSection.deleted_at.is_(None),
        )
    )
    scope = branch_id if branch_id is not None else getattr(structure, "branch_id", None)
    if scope is not None:
        q = q.filter((Student.branch_id == scope) | (Student.branch_id.is_(None)))
    return q.order_by(Student.id.asc()).all()


def _assign_structure_to_class(
    db: Session, school_id: int, structure: FeeStructure, *, branch_id: int | None
) -> dict:
    """Add the missing assignments for the class (does not commit). Idempotent."""
    students = _class_students(db, school_id, structure, branch_id=branch_id)
    existing = {
        sid
        for (sid,) in db.query(FeeAssignment.student_id).filter(
            FeeAssignment.school_id == school_id,
            FeeAssignment.structure_id == structure.id,
            FeeAssignment.deleted_at.is_(None),
        )
    }
    now = _now()
    created = 0
    for student in students:
        if student.id in existing:
            continue
        db.add(
            FeeAssignment(
                school_id=school_id,
                branch_id=getattr(student, "branch_id", None) or getattr(structure, "branch_id", None),
                structure_id=structure.id,
                student_id=student.id,
                created_at=now,
                updated_at=now,
            )
        )
        created += 1
    return {
        "eligible_students": len(students),
        "created": created,
        "already_assigned": len(students) - created,
    }


def assign_structure_to_class(
    db: Session, school_id: int, structure_id: int, *, branch_id: int | None = None
) -> dict:
    """POST /fee-structures/{id}/assign-class: assign a class structure to its enrolled students.

    Safe to repeat (e.g. after new admissions): students who already have it are skipped.
    Two runs at once cannot create duplicates: the unique index refuses the second insert,
    and the run is retried once against the fresh state.
    """
    structure = _owned(db, FeeStructure, structure_id, school_id)
    if branch_id is not None and getattr(structure, "branch_id", None) not in (None, branch_id):
        raise AcademicError(404, "Record not found")
    if structure.class_id is None:
        raise AcademicError(422, "This fee structure is not linked to a class")
    if structure.status != 1:
        raise AcademicError(422, "This fee structure is inactive")
    for attempt in range(2):
        result = _assign_structure_to_class(db, school_id, structure, branch_id=branch_id)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            if attempt == 1:
                raise AcademicError(409, "Fees are being assigned to this class; try again") from None
            structure = _owned(db, FeeStructure, structure_id, school_id)
            continue
        return {"structure_id": structure.id, "class_id": structure.class_id, **result}
    raise AcademicError(409, "Fees are being assigned to this class; try again")


def soft_delete_fee_assignment(
    db: Session, school_id: int, row_id: int, *, branch_id: int | None = None
) -> dict:
    row = _owned(db, FeeAssignment, row_id, school_id)
    if branch_id is not None and getattr(row, "branch_id", None) not in (None, branch_id):
        raise AcademicError(404, "Record not found")
    return _soft_delete(db, row)


def list_fee_concessions(
    db: Session,
    school_id: int,
    page: int = 1,
    page_size: int = 20,
    *,
    branch_id: int | None = None,
) -> dict:
    def filt(q):
        if branch_id is not None and hasattr(FeeConcession, "branch_id"):
            q = q.filter(FeeConcession.branch_id == branch_id)
        return q

    return _list_active(
        db, FeeConcession, school_id, page=page, page_size=page_size, filters=filt
    )


def create_fee_concession(
    db: Session, school_id: int, body: dict, *, branch_id: int | None = None
) -> dict:
    student_id = int(body.get("student_id") or 0)
    structure_id = int(body.get("structure_id") or 0)
    kind = str(body.get("kind") or "").strip()
    reason = str(body.get("reason") or "").strip()
    from app.services.v1 import school_erp_fees as erp_fees

    try:
        value = erp_fees.inr_quantize(body.get("value"))
    except (TypeError, ValueError, ArithmeticError) as exc:
        raise AcademicError(422, "value is required") from exc
    if not student_id or not structure_id or kind not in ("percent", "amount") or not reason or value <= 0:
        raise AcademicError(422, "student_id, structure_id, kind (percent|amount), value > 0, reason required")
    if kind == "percent" and value > 100:
        raise AcademicError(422, "percent concession cannot exceed 100")
    student = _owned(db, Student, student_id, school_id)
    structure = _owned(db, FeeStructure, structure_id, school_id)
    if branch_id is not None:
        if getattr(student, "branch_id", None) not in (None, branch_id):
            raise AcademicError(404, "Record not found")
        if getattr(structure, "branch_id", None) not in (None, branch_id):
            raise AcademicError(404, "Record not found")
        if (
            getattr(student, "branch_id", None) is not None
            and getattr(structure, "branch_id", None) is not None
            and student.branch_id != structure.branch_id
        ):
            raise AcademicError(404, "Record not found")
    existing = (
        db.query(FeeConcession.id)
        .filter(
            FeeConcession.school_id == school_id,
            FeeConcession.student_id == student_id,
            FeeConcession.structure_id == structure_id,
            FeeConcession.deleted_at.is_(None),
        )
        .first()
    )
    if existing is not None:
        raise AcademicError(409, "This student already has a concession on these fees")
    total = erp_fees._structure_total_dec(db, school_id, structure_id)
    if kind == "amount" and value > total:
        raise AcademicError(
            422, f"concession amount cannot exceed the fee structure total ({total})"
        )
    assignment = _active_assignment(db, school_id, structure_id, student_id)
    if assignment is not None:
        paid = erp_fees._paid_success(db, school_id, assignment.id)
        payable_after = total - erp_fees.concession_value(kind, value, total)
        if payable_after < paid:
            raise AcademicError(
                422,
                f"concession would make the payable amount ({payable_after}) less than "
                f"what has already been paid ({paid})",
            )
    resolved_branch = (
        branch_id
        if branch_id is not None
        else getattr(student, "branch_id", None) or getattr(structure, "branch_id", None)
    )
    row = FeeConcession(
        school_id=school_id,
        branch_id=resolved_branch,
        student_id=student_id,
        structure_id=structure_id,
        kind=kind,
        value=value,
        reason=reason,
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def soft_delete_fee_concession(
    db: Session, school_id: int, row_id: int, *, branch_id: int | None = None
) -> dict:
    row = _owned(db, FeeConcession, row_id, school_id)
    if branch_id is not None and getattr(row, "branch_id", None) not in (None, branch_id):
        raise AcademicError(404, "Record not found")
    return _soft_delete(db, row)


def update_fee_concession(
    db: Session,
    school_id: int,
    row_id: int,
    body: dict,
    *,
    branch_id: int | None = None,
) -> dict:
    """Patch kind/value/reason for an existing concession (student/structure stay fixed)."""
    from app.services.v1 import school_erp_fees as erp_fees

    row = _owned(db, FeeConcession, row_id, school_id)
    if branch_id is not None and getattr(row, "branch_id", None) not in (None, branch_id):
        raise AcademicError(404, "Record not found")
    kind = str(body["kind"]).strip() if "kind" in body and body["kind"] is not None else row.kind
    if kind not in ("percent", "amount"):
        raise AcademicError(422, "kind must be percent or amount")
    if "value" in body and body["value"] is not None:
        try:
            value = erp_fees.inr_quantize(body.get("value"))
        except (TypeError, ValueError, ArithmeticError) as exc:
            raise AcademicError(422, "value is required") from exc
    else:
        value = erp_fees.inr_quantize(row.value)
    if value <= 0:
        raise AcademicError(422, "value must be greater than 0")
    if kind == "percent" and value > 100:
        raise AcademicError(422, "percent concession cannot exceed 100")
    reason = (
        str(body["reason"]).strip()
        if "reason" in body and body["reason"] is not None
        else str(row.reason or "")
    )
    if not reason:
        raise AcademicError(422, "reason is required")
    total = erp_fees._structure_total_dec(db, school_id, int(row.structure_id))
    if kind == "amount" and value > total:
        raise AcademicError(
            422, f"concession amount cannot exceed the fee structure total ({total})"
        )
    assignment = _active_assignment(db, school_id, int(row.structure_id), int(row.student_id))
    if assignment is not None:
        paid = erp_fees._paid_success(db, school_id, assignment.id)
        payable_after = total - erp_fees.concession_value(kind, value, total)
        if payable_after < paid:
            raise AcademicError(
                422,
                f"concession would make the payable amount ({payable_after}) less than "
                f"what has already been paid ({paid})",
            )
    row.kind = kind
    row.value = value
    row.reason = reason
    row.updated_at = _now()
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def list_fee_payments(
    db: Session,
    school_id: int,
    page: int = 1,
    page_size: int = 20,
    student_id: int | None = None,
    *,
    branch_id: int | None = None,
) -> dict:
    def filt(q):
        if student_id is not None:
            q = q.filter(FeePayment.student_id == student_id)
        if branch_id is not None and hasattr(FeePayment, "branch_id"):
            q = q.filter(FeePayment.branch_id == branch_id)
        return q

    return _list_active(db, FeePayment, school_id, page=page, page_size=page_size, filters=filt)


def _assignment_amounts(db: Session, school_id: int, assignment: FeeAssignment) -> dict:
    """Decimal fee figures for one assignment (single implementation in school_erp_fees)."""
    from app.services.v1 import school_erp_fees as erp_fees

    return erp_fees.assignment_amounts(db, school_id, assignment)


def collect_fee(
    db: Session, school_id: int, body: dict, *, branch_id: int | None = None
) -> dict:
    from app.services.v1 import school_erp_fees as erp_fees

    assignment_id = int(body.get("assignment_id") or 0)
    if not assignment_id:
        raise AcademicError(422, "assignment_id is required")
    try:
        amount = erp_fees.inr_quantize(body.get("amount"))
    except (TypeError, ValueError, ArithmeticError) as exc:
        raise AcademicError(422, "amount is required") from exc
    if amount <= 0:
        raise AcademicError(422, "amount must be > 0")
    assignment = _owned(db, FeeAssignment, assignment_id, school_id)
    if branch_id is not None and getattr(assignment, "branch_id", None) not in (None, branch_id):
        raise AcademicError(404, "Record not found")
    resolved_branch = branch_id if branch_id is not None else getattr(assignment, "branch_id", None)
    idem = body.get("idempotency_key")
    if idem:
        existing = (
            db.query(FeePayment)
            .filter(
                FeePayment.school_id == school_id,
                FeePayment.idempotency_key == str(idem),
                FeePayment.deleted_at.is_(None),
            )
            .first()
        )
        if existing:
            return _row_dict(existing)
    # Lock the assignment so two collections at once cannot both pass the balance check
    # (PostgreSQL row lock; released at commit/rollback).
    db.query(FeeAssignment).filter(FeeAssignment.id == assignment.id).with_for_update().one()
    balance = _assignment_amounts(db, school_id, assignment)["balance"]
    if amount > balance:
        raise AcademicError(422, "amount exceeds outstanding balance")
    # The random suffix keeps two collections in the same second for one student from
    # colliding on uq_fee_payments_assignment_receipt_active (that used to be a 409).
    receipt = body.get("receipt_no") or (
        f"RCPT-{_now().strftime('%Y%m%d%H%M%S')}-{assignment.id}-{secrets.token_hex(2).upper()}"
    )
    row = FeePayment(
        school_id=school_id,
        branch_id=resolved_branch,
        assignment_id=assignment.id,
        student_id=assignment.student_id,
        amount=amount,
        method=str(body.get("method") or "cash"),
        receipt_no=str(receipt),
        reference=body.get("reference"),
        remarks=body.get("remarks"),
        paid_on=_parse_date(body.get("paid_on") or date.today().isoformat(), "paid_on"),
        status="success",
        idempotency_key=str(idem) if idem else None,
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    db.flush()
    erp_fees.allocate_payment(db, school_id, row, assignment.structure_id)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def fees_outstanding(
    db: Session,
    school_id: int,
    page: int = 1,
    page_size: int = 20,
    *,
    branch_id: int | None = None,
) -> dict:
    page, page_size = _page(page, page_size)
    items, summary = _outstanding_assignments(db, school_id, branch_id)
    slice_items = items[(page - 1) * page_size : page * page_size]
    return {**_envelope(slice_items, len(items), page, page_size), "summary": summary}


def _outstanding_assignments(
    db: Session, school_id: int, branch_id: int | None
) -> tuple[list[dict], dict]:
    """Every fee assignment that still has a balance, newest first, and their totals."""
    aq = db.query(FeeAssignment).filter(
        FeeAssignment.school_id == school_id, FeeAssignment.deleted_at.is_(None)
    )
    if branch_id is not None and hasattr(FeeAssignment, "branch_id"):
        aq = aq.filter(FeeAssignment.branch_id == branch_id)
    assignments = aq.order_by(FeeAssignment.id.desc()).all()
    items = []
    payable_sum = collected_sum = outstanding_sum = Decimal("0.00")
    for a in assignments:
        figures = _assignment_amounts(db, school_id, a)
        balance = figures["balance"]
        if balance <= 0:
            continue
        items.append(
            {
                "assignment_id": a.id,
                "student_id": a.student_id,
                "structure_id": a.structure_id,
                "payable": float(figures["payable"]),
                "concession": float(figures["concession"]),
                "paid": float(figures["paid"]),
                "balance": float(balance),
            }
        )
        payable_sum += figures["payable"]
        collected_sum += figures["paid"]
        outstanding_sum += balance
    summary = {
        "payable": float(payable_sum),
        "collected": float(collected_sum),
        "outstanding": float(outstanding_sum),
    }
    return items, summary


def send_fee_reminders(
    db: Session,
    school_id: int,
    *,
    limit: int = 100,
    branch_id: int | None = None,
    student_id: int | None = None,
) -> dict:
    """Enqueue fee-reminder notifications for outstanding assignments (deduped)."""
    from app.services.v1 import notification_delivery as notif

    limit = max(1, min(limit, 200))
    queued = skipped = considered = 0
    items, _summary = _outstanding_assignments(db, school_id, branch_id)
    if student_id:
        items = [item for item in items if int(item.get("student_id") or 0) == int(student_id)]
    for item in items:
        # Assignments already reminded don't use up the limit, so later ones are still reached.
        if queued >= limit:
            break
        considered += 1
        result = notif.enqueue_fee_reminder(
            db,
            school_id,
            assignment_id=int(item["assignment_id"]),
            student_id=int(item["student_id"]),
            amount=float(item.get("balance") or 0),
        )
        if result.get("idempotent_replay"):
            skipped += 1
        else:
            queued += 1
            if result.get("id"):
                try:
                    notif.attempt_deliver_notification(db, int(result["id"]))
                except Exception:
                    pass
    return {"queued": queued, "skipped_duplicate": skipped, "considered": considered}


# ---------------------------------------------------------------------------
# Semesters / streams / shifts / syllabus / online classes
# ---------------------------------------------------------------------------


def list_semesters(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(db, AcademicSemester, school_id, page=page, page_size=page_size)


def create_semester(db: Session, school_id: int, body: dict) -> dict:
    name = str(body.get("name") or "").strip()
    session_year_id = int(body.get("session_year_id") or 0)
    if not name or not session_year_id:
        raise AcademicError(422, "name and session_year_id are required")
    _same_school(db, SessionYear, session_year_id, school_id, "Session year")
    row = AcademicSemester(
        school_id=school_id,
        name=name,
        session_year_id=session_year_id,
        start_date=_parse_date(body["start_date"], "start_date") if body.get("start_date") else None,
        end_date=_parse_date(body["end_date"], "end_date") if body.get("end_date") else None,
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def update_semester(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    row = _owned(db, AcademicSemester, row_id, school_id)
    if "name" in body:
        row.name = str(body["name"] or "").strip()
    if "start_date" in body:
        row.start_date = _parse_date(body["start_date"], "start_date") if body["start_date"] else None
    if "end_date" in body:
        row.end_date = _parse_date(body["end_date"], "end_date") if body["end_date"] else None
    row.updated_at = _now()
    _commit(db)
    return _row_dict(row)


def soft_delete_semester(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, AcademicSemester, row_id, school_id))


def list_streams(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(db, AcademicStream, school_id, page=page, page_size=page_size)


def create_stream(db: Session, school_id: int, body: dict) -> dict:
    name = str(body.get("name") or "").strip()
    if not name:
        raise AcademicError(422, "name is required")
    row = AcademicStream(
        school_id=school_id,
        name=name,
        description=body.get("description"),
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def update_stream(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    row = _owned(db, AcademicStream, row_id, school_id)
    if "name" in body:
        row.name = str(body["name"] or "").strip()
    if "description" in body:
        row.description = body["description"]
    row.updated_at = _now()
    _commit(db)
    return _row_dict(row)


def soft_delete_stream(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, AcademicStream, row_id, school_id))


def list_shifts(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(db, AcademicShift, school_id, page=page, page_size=page_size)


def create_shift(db: Session, school_id: int, body: dict) -> dict:
    name = str(body.get("name") or "").strip()
    if not name:
        raise AcademicError(422, "name is required")
    row = AcademicShift(
        school_id=school_id,
        name=name,
        start_time=_parse_time(body.get("start_time"), "start_time"),
        end_time=_parse_time(body.get("end_time"), "end_time"),
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def update_shift(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    row = _owned(db, AcademicShift, row_id, school_id)
    if "name" in body:
        row.name = str(body["name"] or "").strip()
    if "start_time" in body:
        row.start_time = _parse_time(body.get("start_time"), "start_time")
    if "end_time" in body:
        row.end_time = _parse_time(body.get("end_time"), "end_time")
    row.updated_at = _now()
    _commit(db)
    return _row_dict(row)


def soft_delete_shift(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, AcademicShift, row_id, school_id))


def list_syllabi(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(db, Syllabus, school_id, page=page, page_size=page_size)


def create_syllabus(db: Session, school_id: int, body: dict) -> dict:
    title = str(body.get("title") or "").strip()
    if not title:
        raise AcademicError(422, "title is required")
    row = Syllabus(
        school_id=school_id,
        title=title,
        class_id=int(body["class_id"]) if body.get("class_id") else None,
        subject_id=int(body["subject_id"]) if body.get("subject_id") else None,
        session_year_id=int(body["session_year_id"]) if body.get("session_year_id") else None,
        content=body.get("content"),
        created_at=_now(),
        updated_at=_now(),
    )
    if row.class_id:
        from app.models.tables import SchoolClass

        _same_school(db, SchoolClass, row.class_id, school_id, "Class")
    if row.subject_id:
        _same_school(db, Subject, row.subject_id, school_id, "Subject")
    if row.session_year_id:
        _same_school(db, SessionYear, row.session_year_id, school_id, "Session year")
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def update_syllabus(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    row = _owned(db, Syllabus, row_id, school_id)
    if "title" in body:
        row.title = str(body["title"] or "").strip()
    if "content" in body:
        row.content = body["content"]
    row.updated_at = _now()
    _commit(db)
    return _row_dict(row)


def soft_delete_syllabus(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, Syllabus, row_id, school_id))


def list_online_classes(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(db, OnlineClass, school_id, page=page, page_size=page_size)


def create_online_class(db: Session, school_id: int, body: dict) -> dict:
    title = str(body.get("title") or "").strip()
    if not title:
        raise AcademicError(422, "title is required")
    row = OnlineClass(
        school_id=school_id,
        title=title,
        class_section_id=int(body["class_section_id"]) if body.get("class_section_id") else None,
        subject_id=int(body["subject_id"]) if body.get("subject_id") else None,
        teacher_user_id=int(body["teacher_user_id"]) if body.get("teacher_user_id") else None,
        meeting_url=body.get("meeting_url"),
        scheduled_at=_parse_datetime(body.get("scheduled_at"), "scheduled_at"),
        duration_minutes=int(body["duration_minutes"]) if body.get("duration_minutes") is not None else None,
        created_at=_now(),
        updated_at=_now(),
    )
    if row.class_section_id:
        _same_school(db, ClassSection, row.class_section_id, school_id, "Class section")
    if row.subject_id:
        _same_school(db, Subject, row.subject_id, school_id, "Subject")
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def update_online_class(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    row = _owned(db, OnlineClass, row_id, school_id)
    if "title" in body:
        row.title = str(body["title"] or "").strip()
    if "meeting_url" in body:
        row.meeting_url = body["meeting_url"]
    if "scheduled_at" in body:
        row.scheduled_at = _parse_datetime(body.get("scheduled_at"), "scheduled_at")
    if "duration_minutes" in body:
        row.duration_minutes = int(body["duration_minutes"]) if body["duration_minutes"] is not None else None
    row.updated_at = _now()
    _commit(db)
    return _row_dict(row)


def soft_delete_online_class(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, OnlineClass, row_id, school_id))


# ---------------------------------------------------------------------------
# Staff attendance / QR / tasks
# ---------------------------------------------------------------------------

_STAFF_ATTENDANCE_STATUSES = frozenset({"present", "absent", "late", "half_day", "leave"})
_STAFF_ATTENDANCE_ALIASES = {
    "present": "present",
    "absent": "absent",
    "late": "late",
    "half_day": "half_day",
    "half-day": "half_day",
    "halfday": "half_day",
    "leave": "leave",
}


def normalize_staff_attendance_status(raw: str | None) -> str:
    key = str(raw or "present").strip().lower().replace(" ", "_")
    key = _STAFF_ATTENDANCE_ALIASES.get(key, key)
    if key not in _STAFF_ATTENDANCE_STATUSES:
        raise AcademicError(
            422,
            "status must be one of: present, absent, late, half_day, leave",
        )
    return key


def _attendance_summary(rows: list) -> dict[str, int]:
    summary = {s: 0 for s in sorted(_STAFF_ATTENDANCE_STATUSES)}
    summary["working_days"] = len(rows)
    for r in rows:
        st = normalize_staff_attendance_status(getattr(r, "status", None) or "present")
        summary[st] = summary.get(st, 0) + 1
    # Payroll-compatible aliases
    summary["present_days"] = summary["present"] + summary["late"]
    summary["absent_days"] = summary["absent"]
    summary["leave_days"] = summary["leave"] + summary["half_day"]
    return summary


def mark_staff_attendance(db: Session, school_id: int, body: dict) -> dict:
    staff_id = int(body.get("staff_id") or 0)
    if not staff_id:
        raise AcademicError(422, "staff_id is required")
    _same_school(db, Staff, staff_id, school_id, "Staff")
    att_date = _parse_date(body.get("attendance_date") or body.get("date") or date.today().isoformat(), "attendance_date")
    status_v = normalize_staff_attendance_status(body.get("status"))
    existing = (
        db.query(StaffAttendanceRecord)
        .filter(
            StaffAttendanceRecord.school_id == school_id,
            StaffAttendanceRecord.staff_id == staff_id,
            StaffAttendanceRecord.attendance_date == att_date,
            StaffAttendanceRecord.deleted_at.is_(None),
        )
        .first()
    )
    if existing:
        existing.status = status_v
        existing.check_in = _parse_time(body.get("check_in"), "check_in") if "check_in" in body else existing.check_in
        existing.check_out = _parse_time(body.get("check_out"), "check_out") if "check_out" in body else existing.check_out
        existing.remark = body.get("remark", existing.remark)
        existing.updated_at = _now()
        row = existing
    else:
        row = StaffAttendanceRecord(
            school_id=school_id,
            staff_id=staff_id,
            attendance_date=att_date,
            status=status_v,
            check_in=_parse_time(body.get("check_in"), "check_in"),
            check_out=_parse_time(body.get("check_out"), "check_out"),
            remark=body.get("remark"),
            created_at=_now(),
            updated_at=_now(),
        )
        db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def staff_attendance_today(db: Session, school_id: int) -> dict:
    today = date.today()
    rows = (
        db.query(StaffAttendanceRecord)
        .filter(
            StaffAttendanceRecord.school_id == school_id,
            StaffAttendanceRecord.attendance_date == today,
            StaffAttendanceRecord.deleted_at.is_(None),
        )
        .all()
    )
    return {
        "date": today.isoformat(),
        "items": [_row_dict(r) for r in rows],
        "total": len(rows),
        "summary": _attendance_summary(rows),
    }


def staff_attendance_register(db: Session, school_id: int, attendance_date: date | None = None) -> dict:
    day = attendance_date or date.today()
    staff = db.query(Staff).filter(Staff.school_id == school_id).all()
    marked = {
        r.staff_id: r
        for r in db.query(StaffAttendanceRecord)
        .filter(
            StaffAttendanceRecord.school_id == school_id,
            StaffAttendanceRecord.attendance_date == day,
            StaffAttendanceRecord.deleted_at.is_(None),
        )
        .all()
    }
    items = []
    for s in staff:
        att = marked.get(s.id)
        items.append(
            {
                "staff_id": s.id,
                "attendance": _row_dict(att) if att else None,
            }
        )
    return {"date": day.isoformat(), "items": items, "total": len(items)}


def staff_attendance_report(
    db: Session,
    school_id: int,
    *,
    from_date: date | None = None,
    to_date: date | None = None,
    staff_id: int | None = None,
    department: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict:
    page, page_size = _page(page, page_size)
    query = db.query(StaffAttendanceRecord).filter(
        StaffAttendanceRecord.school_id == school_id,
        StaffAttendanceRecord.deleted_at.is_(None),
    )
    if from_date:
        query = query.filter(StaffAttendanceRecord.attendance_date >= from_date)
    if to_date:
        query = query.filter(StaffAttendanceRecord.attendance_date <= to_date)
    if staff_id is not None:
        _same_school(db, Staff, int(staff_id), school_id, "Staff")
        query = query.filter(StaffAttendanceRecord.staff_id == int(staff_id))
    if department and department.strip():
        staff_ids = [
            s.id
            for s in db.query(Staff)
            .filter(Staff.school_id == school_id, Staff.department.ilike(department.strip()))
            .all()
        ]
        if not staff_ids:
            return {
                "items": [],
                "total": 0,
                "page": page,
                "page_size": page_size,
                "summary": _attendance_summary([]),
                "by_month": [],
            }
        query = query.filter(StaffAttendanceRecord.staff_id.in_(staff_ids))
    total = query.count()
    # Full summary over filtered set (capped for safety)
    all_rows = query.order_by(StaffAttendanceRecord.attendance_date.desc()).limit(5000).all()
    summary = _attendance_summary(all_rows)
    by_month: dict[str, dict] = {}
    for r in all_rows:
        key = r.attendance_date.strftime("%Y-%m")
        if key not in by_month:
            by_month[key] = {
                "month": key,
                "working_days": 0,
                "present": 0,
                "absent": 0,
                "late": 0,
                "half_day": 0,
                "leave": 0,
            }
        bucket = by_month[key]
        st = normalize_staff_attendance_status(r.status)
        bucket[st] = int(bucket.get(st, 0)) + 1
        bucket["working_days"] = int(bucket["working_days"]) + 1
    rows = all_rows[(page - 1) * page_size : (page - 1) * page_size + page_size]
    return {
        "items": [_row_dict(r) for r in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "summary": summary,
        "by_month": [by_month[k] for k in sorted(by_month.keys())],
    }


def get_staff_qr_settings(db: Session, school_id: int) -> dict:
    row = (
        db.query(StaffQrAttendanceSetting)
        .filter(StaffQrAttendanceSetting.school_id == school_id, StaffQrAttendanceSetting.deleted_at.is_(None))
        .first()
    )
    data = {"school_id": school_id, "enabled": 0, "token": None} if row is None else _row_dict(row)
    data.update(_staff_qr_geo(db, school_id))
    return data


def _staff_qr_geo(db: Session, school_id: int) -> dict:
    from app.models.tables import SchoolIntegrationSecret

    row = (
        db.query(SchoolIntegrationSecret)
        .filter(
            SchoolIntegrationSecret.school_id == school_id,
            SchoolIntegrationSecret.provider == "staff_qr_geo",
            SchoolIntegrationSecret.deleted_at.is_(None),
        )
        .first()
    )
    empty = {"latitude": None, "longitude": None, "radius": None}
    if row is None or not row.public_config_json:
        return empty
    try:
        parsed = json.loads(row.public_config_json) or {}
    except (TypeError, ValueError):
        return empty
    if not isinstance(parsed, dict):
        return empty
    return {
        "latitude": parsed.get("latitude"),
        "longitude": parsed.get("longitude"),
        "radius": parsed.get("radius"),
    }


def put_staff_qr_settings(db: Session, school_id: int, body: dict) -> dict:
    row = (
        db.query(StaffQrAttendanceSetting)
        .filter(StaffQrAttendanceSetting.school_id == school_id, StaffQrAttendanceSetting.deleted_at.is_(None))
        .first()
    )
    enabled = 1 if body.get("enabled") in (True, 1, "1", "true") else 0
    token = body.get("token")
    if enabled and not token:
        token = secrets.token_urlsafe(24)
    if row is None:
        row = StaffQrAttendanceSetting(
            school_id=school_id,
            enabled=enabled,
            token=str(token) if token else None,
            created_at=_now(),
            updated_at=_now(),
        )
        db.add(row)
    else:
        row.enabled = enabled
        if token is not None:
            row.token = str(token)
        row.updated_at = _now()
    _commit(db)
    db.refresh(row)
    geo = {
        "latitude": body.get("latitude"),
        "longitude": body.get("longitude"),
        "radius": body.get("radius"),
    }
    if any(value is not None and str(value) != "" for value in geo.values()):
        from app.services.v1.school_settings_cms import _put_integration

        _put_integration(db, school_id, "staff_qr_geo", {"public_config": geo})
    data = _row_dict(row)
    data.update(_staff_qr_geo(db, school_id))
    return data


def list_staff_tasks(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(db, StaffTask, school_id, page=page, page_size=page_size)


def create_staff_task(db: Session, school_id: int, body: dict) -> dict:
    title = str(body.get("title") or "").strip()
    if not title:
        raise AcademicError(422, "title is required")
    staff_id = body.get("assigned_to_staff_id")
    if staff_id is not None:
        _same_school(db, Staff, int(staff_id), school_id, "Staff")
    row = StaffTask(
        school_id=school_id,
        title=title,
        description=body.get("description"),
        assigned_to_staff_id=int(staff_id) if staff_id is not None else None,
        due_date=_parse_date(body["due_date"], "due_date") if body.get("due_date") else None,
        status=str(body.get("status") or "open"),
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def update_staff_task(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    row = _owned(db, StaffTask, row_id, school_id)
    if "title" in body:
        row.title = str(body["title"] or "").strip()
    if "description" in body:
        row.description = body["description"]
    if "status" in body:
        row.status = str(body["status"])
    if "due_date" in body:
        row.due_date = _parse_date(body["due_date"], "due_date") if body["due_date"] else None
    if "assigned_to_staff_id" in body:
        sid = body["assigned_to_staff_id"]
        if sid is not None:
            _same_school(db, Staff, int(sid), school_id, "Staff")
            row.assigned_to_staff_id = int(sid)
        else:
            row.assigned_to_staff_id = None
    row.updated_at = _now()
    _commit(db)
    return _row_dict(row)


def soft_delete_staff_task(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, StaffTask, row_id, school_id))


# ---------------------------------------------------------------------------
# Expense / income / payroll
# ---------------------------------------------------------------------------


def list_expense_categories(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(db, ExpenseCategory, school_id, page=page, page_size=page_size)


def create_expense_category(db: Session, school_id: int, body: dict) -> dict:
    name = str(body.get("name") or "").strip()
    if not name:
        raise AcademicError(422, "name is required")
    row = ExpenseCategory(
        school_id=school_id, name=name, description=body.get("description"), created_at=_now(), updated_at=_now()
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def update_expense_category(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    row = _owned(db, ExpenseCategory, row_id, school_id)
    if "name" in body:
        row.name = str(body["name"] or "").strip()
    if "description" in body:
        row.description = body["description"]
    row.updated_at = _now()
    _commit(db)
    return _row_dict(row)


def soft_delete_expense_category(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, ExpenseCategory, row_id, school_id))


def list_income_categories(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(db, IncomeCategory, school_id, page=page, page_size=page_size)


def create_income_category(db: Session, school_id: int, body: dict) -> dict:
    name = str(body.get("name") or "").strip()
    if not name:
        raise AcademicError(422, "name is required")
    row = IncomeCategory(
        school_id=school_id, name=name, description=body.get("description"), created_at=_now(), updated_at=_now()
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def soft_delete_income_category(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, IncomeCategory, row_id, school_id))


def list_incomes(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(db, IncomeRecord, school_id, page=page, page_size=page_size)


def create_income(db: Session, school_id: int, body: dict) -> dict:
    title = str(body.get("title") or "").strip()
    try:
        amount = float(body.get("amount"))
    except (TypeError, ValueError) as exc:
        raise AcademicError(422, "amount is required") from exc
    if not title or amount <= 0:
        raise AcademicError(422, "title and amount > 0 are required")
    cat = body.get("category_id")
    if cat is not None:
        _owned(db, IncomeCategory, int(cat), school_id)
    row = IncomeRecord(
        school_id=school_id,
        category_id=int(cat) if cat is not None else None,
        title=title,
        amount=amount,
        income_date=_parse_date(body.get("income_date") or body.get("date") or date.today().isoformat(), "income_date"),
        session_year_id=int(body["session_year_id"]) if body.get("session_year_id") else None,
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def update_income(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    row = _owned(db, IncomeRecord, row_id, school_id)
    if "title" in body:
        row.title = str(body["title"] or "").strip()
    if "amount" in body:
        row.amount = float(body["amount"])
    if "income_date" in body or "date" in body:
        row.income_date = _parse_date(body.get("income_date") or body.get("date"), "income_date")
    row.updated_at = _now()
    _commit(db)
    return _row_dict(row)


def soft_delete_income(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, IncomeRecord, row_id, school_id))


def incomes_dashboard(
    db: Session,
    school_id: int,
    *,
    branch_id: int | None = None,
    allowed_branch_ids: list[int] | None = None,
) -> dict:
    income_q = db.query(func.coalesce(func.sum(IncomeRecord.amount), 0)).filter(
        IncomeRecord.school_id == school_id, IncomeRecord.deleted_at.is_(None)
    )
    expense_q = db.query(func.coalesce(func.sum(Expense.amount), 0)).filter(
        Expense.school_id == school_id
    )
    bids = _branch_ids_filter(branch_id, allowed_branch_ids)
    if bids is not None:
        if hasattr(IncomeRecord, "branch_id"):
            income_q = income_q.filter(IncomeRecord.branch_id.in_(bids))
        if hasattr(Expense, "branch_id"):
            expense_q = expense_q.filter(Expense.branch_id.in_(bids))
    income_total = income_q.scalar()
    expense_total = expense_q.scalar()
    return {
        "income_total": float(income_total or 0),
        "expense_total": float(expense_total or 0),
        "net": float(income_total or 0) - float(expense_total or 0),
        "branch_id": branch_id,
        "consolidated": branch_id in (None, 0) and allowed_branch_ids is not None,
    }


def get_payroll_settings(db: Session, school_id: int) -> dict:
    row = (
        db.query(PayrollSetting)
        .filter(PayrollSetting.school_id == school_id, PayrollSetting.deleted_at.is_(None))
        .first()
    )
    if row is None:
        return {
            "school_id": school_id,
            "pay_day": None,
            "currency": "INR",
            "notes": None,
            "apply_unpaid_leave_adjustment": 0,
            "working_days_per_month": 30,
        }
    return _row_dict(row)


def put_payroll_settings(db: Session, school_id: int, body: dict) -> dict:
    row = (
        db.query(PayrollSetting)
        .filter(PayrollSetting.school_id == school_id, PayrollSetting.deleted_at.is_(None))
        .first()
    )
    apply_adj = 1 if body.get("apply_unpaid_leave_adjustment") in (True, 1, "1", "true") else 0
    working_days = body.get("working_days_per_month")
    if row is None:
        row = PayrollSetting(
            school_id=school_id,
            pay_day=int(body["pay_day"]) if body.get("pay_day") is not None else None,
            currency=str(body.get("currency") or "INR"),
            notes=body.get("notes"),
            apply_unpaid_leave_adjustment=apply_adj if "apply_unpaid_leave_adjustment" in body else 0,
            working_days_per_month=int(working_days) if working_days is not None else 30,
            created_at=_now(),
            updated_at=_now(),
        )
        db.add(row)
    else:
        if "pay_day" in body:
            row.pay_day = int(body["pay_day"]) if body["pay_day"] is not None else None
        if "currency" in body:
            row.currency = str(body["currency"] or "INR")
        if "notes" in body:
            row.notes = body["notes"]
        if "apply_unpaid_leave_adjustment" in body:
            row.apply_unpaid_leave_adjustment = apply_adj
        if "working_days_per_month" in body:
            row.working_days_per_month = int(working_days) if working_days is not None else None
        row.updated_at = _now()
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def list_payroll_runs(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(db, PayrollRun, school_id, page=page, page_size=page_size)


_SALARY_KINDS = frozenset({"earning", "deduction"})
_SALARY_CALC_TYPES = frozenset({"fixed", "percent"})


def _salary_component_item(row: SalaryComponent) -> dict:
    return _row_dict(row)


def list_salary_components(
    db: Session,
    school_id: int,
    page: int = 1,
    page_size: int = 20,
    *,
    kind: str | None = None,
    active_only: bool = False,
) -> dict:
    def filt(q):
        if kind is not None:
            key = str(kind).strip().lower()
            if key not in _SALARY_KINDS:
                raise AcademicError(422, "kind must be earning or deduction")
            q = q.filter(SalaryComponent.kind == key)
        if active_only:
            q = q.filter(SalaryComponent.is_active == 1)
        return q

    return _list_active(
        db,
        SalaryComponent,
        school_id,
        page=page,
        page_size=page_size,
        serialize=_salary_component_item,
        filters=filt,
        order_by=SalaryComponent.sort_order.asc(),
    )


def get_salary_component(db: Session, school_id: int, row_id: int) -> dict:
    return _salary_component_item(_owned(db, SalaryComponent, row_id, school_id))


def create_salary_component(db: Session, school_id: int, body: dict) -> dict:
    name = str(body.get("name") or "").strip()
    if not name:
        raise AcademicError(422, "name is required")
    kind = str(body.get("kind") or "earning").strip().lower()
    if kind not in _SALARY_KINDS:
        raise AcademicError(422, "kind must be earning or deduction")
    calc_type = str(body.get("calc_type") or "fixed").strip().lower()
    if calc_type not in _SALARY_CALC_TYPES:
        raise AcademicError(422, "calc_type must be fixed or percent")
    default_value = float(body.get("default_value") if body.get("default_value") is not None else 0)
    if default_value < 0:
        raise AcademicError(422, "default_value must be >= 0")
    if calc_type == "percent" and default_value > 100:
        raise AcademicError(422, "percent default_value must be <= 100")
    code_raw = body.get("code")
    code = None if code_raw is None else (str(code_raw).strip() or None)
    if code is not None and len(code) > 64:
        raise AcademicError(422, "code must be at most 64 characters")
    row = SalaryComponent(
        school_id=school_id,
        name=name,
        code=code,
        kind=kind,
        calc_type=calc_type,
        default_value=default_value,
        is_active=int(body.get("is_active") if body.get("is_active") is not None else 1),
        sort_order=int(body.get("sort_order") if body.get("sort_order") is not None else 0),
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _salary_component_item(row)


def update_salary_component(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    row = _owned(db, SalaryComponent, row_id, school_id)
    if "name" in body:
        name = str(body.get("name") or "").strip()
        if not name:
            raise AcademicError(422, "name is required")
        row.name = name
    if "code" in body:
        code_raw = body.get("code")
        code = None if code_raw is None else (str(code_raw).strip() or None)
        if code is not None and len(code) > 64:
            raise AcademicError(422, "code must be at most 64 characters")
        row.code = code
    if "kind" in body and body["kind"] is not None:
        kind = str(body["kind"]).strip().lower()
        if kind not in _SALARY_KINDS:
            raise AcademicError(422, "kind must be earning or deduction")
        row.kind = kind
    if "calc_type" in body and body["calc_type"] is not None:
        calc_type = str(body["calc_type"]).strip().lower()
        if calc_type not in _SALARY_CALC_TYPES:
            raise AcademicError(422, "calc_type must be fixed or percent")
        row.calc_type = calc_type
    if "default_value" in body and body["default_value"] is not None:
        default_value = float(body["default_value"])
        if default_value < 0:
            raise AcademicError(422, "default_value must be >= 0")
        effective_calc = row.calc_type
        if effective_calc == "percent" and default_value > 100:
            raise AcademicError(422, "percent default_value must be <= 100")
        row.default_value = default_value
    if "is_active" in body and body["is_active"] is not None:
        row.is_active = int(body["is_active"])
    if "sort_order" in body and body["sort_order"] is not None:
        row.sort_order = int(body["sort_order"])
    row.updated_at = _now()
    _commit(db)
    db.refresh(row)
    return _salary_component_item(row)


def soft_delete_salary_component(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, SalaryComponent, row_id, school_id))


def create_payroll_run(db: Session, school_id: int, body: dict) -> dict:
    """Legacy draft shell only — client payroll amounts are never trusted.

    Authoritative calculation: ``POST /payroll/process``.
    """
    period = str(body.get("period_label") or body.get("month") or "").strip()
    if not period:
        raise AcademicError(422, "period_label is required")
    if body.get("items"):
        raise AcademicError(
            422,
            "Client-supplied payroll amounts are not accepted. "
            "Create a draft without items, then use POST /payroll/process.",
        )
    # Reject processed/paid period duplicates early.
    from app.services.v1 import school_erp_payroll as erp_payroll

    if erp_payroll._processed_or_paid_run(db, school_id, period) is not None:
        raise AcademicError(409, "Payroll period already processed")
    run = PayrollRun(
        school_id=school_id,
        period_label=period,
        run_date=_parse_date(body.get("run_date") or date.today().isoformat(), "run_date"),
        status="draft",
        total_amount=0,
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(run)
    _commit(db)
    db.refresh(run)
    return _row_dict(
        run,
        {
            "items_count": 0,
            "deprecated": True,
            "hint": "Use POST /payroll/process for authoritative structure-driven payroll",
        },
    )


# ---------------------------------------------------------------------------
# Transport
# ---------------------------------------------------------------------------


def list_vehicles(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    from app.services.v1 import school_erp_transport as erp_transport

    return _list_active(
        db,
        TransportVehicle,
        school_id,
        page=page,
        page_size=page_size,
        serialize=erp_transport._vehicle_item,
    )


_VEHICLE_REG = re.compile(r"^[A-Za-z0-9 -]{4,20}$")


def _norm_registration(value: str) -> str:
    return re.sub(r"[\s-]", "", value).upper()


def _vehicle_capacity(value: object, *, required: bool) -> int | None:
    if value is None or value == "":
        if required:
            raise AcademicError(422, "capacity is required")
        return None
    try:
        if isinstance(value, bool):
            raise ValueError
        capacity = int(value)
        if isinstance(value, float) and value != capacity:
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        raise AcademicError(422, "Capacity must be a whole number from 1 to 100") from None
    if capacity < 1 or capacity > 100:
        raise AcademicError(422, "Capacity must be a whole number from 1 to 100")
    return capacity


def _vehicle_riders(db: Session, school_id: int, vehicle_id: int, exclude_route_id: int | None = None) -> int:
    route_ids = [
        row.id
        for row in db.query(TransportRoute)
        .filter(
            TransportRoute.school_id == school_id,
            TransportRoute.vehicle_id == vehicle_id,
            TransportRoute.deleted_at.is_(None),
        )
        .all()
        if exclude_route_id is None or row.id != exclude_route_id
    ]
    if not route_ids:
        return 0
    return (
        db.query(func.count(StudentTransportAssignment.id))
        .filter(
            StudentTransportAssignment.school_id == school_id,
            StudentTransportAssignment.route_id.in_(route_ids),
            StudentTransportAssignment.deleted_at.is_(None),
        )
        .scalar()
        or 0
    )


def _assert_unique_registration(db: Session, school_id: int, registration: str, exclude_id: int | None = None) -> None:
    wanted = _norm_registration(registration)
    rows = (
        db.query(TransportVehicle)
        .filter(TransportVehicle.school_id == school_id, TransportVehicle.deleted_at.is_(None))
        .all()
    )
    for row in rows:
        if exclude_id is not None and row.id == exclude_id:
            continue
        if _norm_registration(str(row.registration_no or "")) == wanted:
            raise AcademicError(409, "Another vehicle has this registration number")


def _assert_vehicle_staff(db: Session, school_id: int, row: TransportVehicle) -> None:
    driver = getattr(row, "driver_staff_id", None)
    helper = getattr(row, "helper_staff_id", None)
    if driver and helper and int(driver) == int(helper):
        raise AcademicError(422, "The helper can't be the driver")
    for staff_id, label in ((driver, "driver"), (helper, "helper")):
        if not staff_id:
            continue
        other = (
            db.query(TransportVehicle)
            .filter(
                TransportVehicle.school_id == school_id,
                TransportVehicle.deleted_at.is_(None),
                TransportVehicle.status == 1,
                TransportVehicle.id != (row.id or 0),
            )
            .filter(
                (TransportVehicle.driver_staff_id == int(staff_id))
                | (TransportVehicle.helper_staff_id == int(staff_id))
            )
            .first()
        )
        if other is not None:
            raise AcademicError(409, f"This person is already assigned to {other.registration_no} as {label}")


def create_vehicle(
    db: Session, school_id: int, body: dict, *, branch_id: int | None = None
) -> dict:
    from app.services.v1 import school_erp_transport as erp_transport
    from app.services.v1.school_branches import BranchError, resolve_required_branch_id

    reg = str(body.get("registration_no") or "").strip()
    name = str(body.get("name") or "").strip() or reg
    if not reg:
        raise AcademicError(422, "registration_no is required")
    if not _VEHICLE_REG.match(reg) or not _norm_registration(reg):
        raise AcademicError(422, "Use 4–20 letters, digits, spaces or hyphens for the registration number")
    capacity = _vehicle_capacity(body.get("capacity"), required=True)
    _assert_unique_registration(db, school_id, reg)
    try:
        resolved_branch = resolve_required_branch_id(db, school_id, branch_id)
    except BranchError as exc:
        raise AcademicError(exc.status_code, exc.detail) from None
    row = TransportVehicle(
        school_id=school_id,
        branch_id=resolved_branch,
        name=name,
        registration_no=reg,
        capacity=capacity,
        status=int(body.get("status", 1)),
        created_at=_now(),
        updated_at=_now(),
    )
    erp_transport.update_vehicle_staff_fields(db, school_id, row, body)
    _assert_vehicle_staff(db, school_id, row)
    db.add(row)
    _commit(db)
    db.refresh(row)
    return erp_transport._vehicle_item(row)


def update_vehicle(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    from app.services.v1 import school_erp_transport as erp_transport

    row = _owned(db, TransportVehicle, row_id, school_id)
    if "registration_no" in body:
        reg = str(body["registration_no"] or "").strip()
        if not reg:
            raise AcademicError(422, "registration_no is required")
        if not _VEHICLE_REG.match(reg) or not _norm_registration(reg):
            raise AcademicError(422, "Use 4–20 letters, digits, spaces or hyphens for the registration number")
        _assert_unique_registration(db, school_id, reg, exclude_id=row.id)
        row.registration_no = reg
    if "name" in body:
        row.name = str(body["name"] or "").strip() or row.registration_no
    if "capacity" in body:
        capacity = _vehicle_capacity(body["capacity"], required=True)
        riders = _vehicle_riders(db, school_id, row.id)
        if capacity is not None and capacity < riders:
            raise AcademicError(409, f"{riders} students already ride this vehicle; capacity can't be lower than that")
        row.capacity = capacity
    if "status" in body:
        row.status = int(body["status"])
    erp_transport.update_vehicle_staff_fields(db, school_id, row, body)
    _assert_vehicle_staff(db, school_id, row)
    row.updated_at = _now()
    _commit(db)
    return erp_transport._vehicle_item(row)


def soft_delete_vehicle(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, TransportVehicle, row_id, school_id))


def _route_stops(db: Session, school_id: int, route_id: int) -> list[TransportStop]:
    return (
        db.query(TransportStop)
        .filter(
            TransportStop.school_id == school_id,
            TransportStop.route_id == route_id,
            TransportStop.deleted_at.is_(None),
        )
        .order_by(TransportStop.stop_order.asc())
        .all()
    )


def _route_item(db: Session, row: TransportRoute) -> dict:
    return _row_dict(row, {"stops": [_row_dict(s) for s in _route_stops(db, row.school_id, row.id)]})


def list_transport_routes(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(
        db, TransportRoute, school_id, page=page, page_size=page_size, serialize=lambda r: _route_item(db, r)
    )


def create_transport_route(
    db: Session, school_id: int, body: dict, *, branch_id: int | None = None
) -> dict:
    from app.services.v1.school_branches import BranchError, resolve_required_branch_id

    name = str(body.get("name") or "").strip()
    if not name:
        raise AcademicError(422, "name is required")
    vehicle_id = body.get("vehicle_id")
    if vehicle_id is not None:
        _owned(db, TransportVehicle, int(vehicle_id), school_id)
    try:
        resolved_branch = resolve_required_branch_id(db, school_id, branch_id)
    except BranchError as exc:
        raise AcademicError(exc.status_code, exc.detail) from None
    row = TransportRoute(
        school_id=school_id,
        branch_id=resolved_branch,
        name=name,
        vehicle_id=int(vehicle_id) if vehicle_id is not None else None,
        description=body.get("description"),
        status=int(body.get("status", 1)),
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _route_item(db, row)


def update_transport_route(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    row = _owned(db, TransportRoute, row_id, school_id)
    if "name" in body:
        row.name = str(body["name"] or "").strip()
    if "description" in body:
        row.description = body["description"]
    if "status" in body:
        row.status = int(body["status"])
    if "vehicle_id" in body:
        vid = body["vehicle_id"]
        if vid is not None:
            vehicle = _owned(db, TransportVehicle, int(vid), school_id)
            if int(getattr(vehicle, "status", 1) or 1) == 0:
                raise AcademicError(422, "This vehicle is inactive")
            if row.vehicle_id != int(vid) and vehicle.capacity is not None:
                moving = (
                    db.query(func.count(StudentTransportAssignment.id))
                    .filter(
                        StudentTransportAssignment.school_id == school_id,
                        StudentTransportAssignment.route_id == row.id,
                        StudentTransportAssignment.deleted_at.is_(None),
                    )
                    .scalar()
                    or 0
                )
                taken = _vehicle_riders(db, school_id, vehicle.id, exclude_route_id=row.id)
                if int(taken) + int(moving) > int(vehicle.capacity):
                    raise AcademicError(409, "Moving this route would overfill the vehicle")
            row.vehicle_id = int(vid)
        else:
            row.vehicle_id = None
    row.updated_at = _now()
    _commit(db)
    return _route_item(db, row)


def soft_delete_transport_route(db: Session, school_id: int, row_id: int) -> dict:
    row = _owned(db, TransportRoute, row_id, school_id)
    now = _now()
    for s in _route_stops(db, school_id, row.id):
        s.deleted_at = now
        s.updated_at = now
    return _soft_delete(db, row)


def list_transport_stops(db: Session, school_id: int, page: int = 1, page_size: int = 20, route_id: int | None = None) -> dict:
    def filt(q):
        if route_id is not None:
            q = q.filter(TransportStop.route_id == route_id)
        return q

    return _list_active(db, TransportStop, school_id, page=page, page_size=page_size, filters=filt)


def create_transport_stop(
    db: Session, school_id: int, body: dict, *, branch_id: int | None = None
) -> dict:
    from app.services.v1.school_branches import BranchError, resolve_required_branch_id

    route_id = int(body.get("route_id") or 0)
    name = str(body.get("name") or "").strip()
    if not route_id or not name:
        raise AcademicError(422, "route_id and name are required")
    route = _owned(db, TransportRoute, route_id, school_id)
    others = _route_stops(db, school_id, route_id)
    if any(stop.name.strip().lower() == name.lower() for stop in others):
        raise AcademicError(409, "This route already has a stop with that name")
    raw_order = body.get("stop_order")
    stop_order = int(raw_order) if raw_order not in (None, "") else (max((stop.stop_order or 0) for stop in others) + 1 if others else 1)
    if stop_order < 1:
        raise AcademicError(422, "Order must be 1 or more")
    if any(int(stop.stop_order or 0) == stop_order for stop in others):
        raise AcademicError(409, f"Stop {stop_order} is already used on this route")
    try:
        resolved_branch = resolve_required_branch_id(
            db,
            school_id,
            branch_id if branch_id is not None else getattr(route, "branch_id", None),
        )
    except BranchError as exc:
        raise AcademicError(exc.status_code, exc.detail) from None
    row = TransportStop(
        school_id=school_id,
        branch_id=resolved_branch,
        route_id=route_id,
        name=name,
        stop_order=stop_order,
        pickup_time=_parse_time(body.get("pickup_time"), "pickup_time"),
        drop_time=_parse_time(body.get("drop_time"), "drop_time"),
        landmark=body.get("landmark"),
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def soft_delete_transport_stop(db: Session, school_id: int, row_id: int) -> dict:
    row = _owned(db, TransportStop, row_id, school_id)
    riders = (
        db.query(StudentTransportAssignment)
        .filter(
            StudentTransportAssignment.school_id == school_id,
            StudentTransportAssignment.stop_id == row.id,
            StudentTransportAssignment.deleted_at.is_(None),
        )
        .first()
    )
    if riders is not None:
        raise AcademicError(409, "Students board at this stop. Move them to another stop first.")
    return _soft_delete(db, row)


def update_transport_stop(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    row = _owned(db, TransportStop, row_id, school_id)
    others = [stop for stop in _route_stops(db, school_id, row.route_id) if stop.id != row.id]
    if "name" in body and body["name"] is not None:
        name = str(body["name"]).strip()
        if not name:
            raise AcademicError(422, "name is required")
        if any(stop.name.strip().lower() == name.lower() for stop in others):
            raise AcademicError(409, "This route already has a stop with that name")
        row.name = name
    if "stop_order" in body and body["stop_order"] is not None:
        stop_order = int(body["stop_order"])
        if stop_order < 1:
            raise AcademicError(422, "Order must be 1 or more")
        if any(int(stop.stop_order or 0) == stop_order for stop in others):
            raise AcademicError(409, f"Stop {stop_order} is already used on this route")
        row.stop_order = stop_order
    if "pickup_time" in body:
        row.pickup_time = _parse_time(body.get("pickup_time"), "pickup_time")
    if "drop_time" in body:
        row.drop_time = _parse_time(body.get("drop_time"), "drop_time")
    if "landmark" in body:
        row.landmark = body.get("landmark")
    row.updated_at = _now()
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def list_student_transport_assignments(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(db, StudentTransportAssignment, school_id, page=page, page_size=page_size)


def create_student_transport_assignment(db: Session, school_id: int, body: dict) -> dict:
    from app.services.v1 import school_erp_transport as erp_transport

    student_id = int(body.get("student_id") or 0)
    route_id = int(body.get("route_id") or 0)
    if not student_id or not route_id:
        raise AcademicError(422, "student_id and route_id are required")
    _owned(db, Student, student_id, school_id)
    route = _owned(db, TransportRoute, route_id, school_id)
    if int(route.status or 0) != 1:
        raise AcademicError(422, "This route is inactive. Choose an active route.")
    existing = (
        db.query(StudentTransportAssignment)
        .filter(
            StudentTransportAssignment.school_id == school_id,
            StudentTransportAssignment.student_id == student_id,
            StudentTransportAssignment.deleted_at.is_(None),
        )
        .first()
    )
    if existing is not None:
        raise AcademicError(409, "This student already has transport. Change or remove the current assignment first.")
    erp_transport.assert_route_vehicle_capacity(db, school_id, route_id)
    stop_id = body.get("stop_id")
    if stop_id in (None, ""):
        raise AcademicError(422, "stop_id is required")
    stop = _owned(db, TransportStop, int(stop_id), school_id)
    if stop.route_id != route_id:
        raise AcademicError(422, "stop does not belong to route")
    row = StudentTransportAssignment(
        school_id=school_id,
        student_id=student_id,
        route_id=route_id,
        stop_id=int(stop_id),
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def soft_delete_student_transport_assignment(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, StudentTransportAssignment, row_id, school_id))


def update_student_transport_assignment(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    from app.services.v1 import school_erp_transport as erp_transport

    row = _owned(db, StudentTransportAssignment, row_id, school_id)
    route_id = int(body["route_id"]) if body.get("route_id") is not None else int(row.route_id)
    route = _owned(db, TransportRoute, route_id, school_id)
    if route_id != int(row.route_id):
        if int(route.status or 0) != 1:
            raise AcademicError(422, "This route is inactive. Choose an active route.")
        erp_transport.assert_route_vehicle_capacity(db, school_id, route_id)
    stop_id = body.get("stop_id") if "stop_id" in body else row.stop_id
    if stop_id in (None, ""):
        raise AcademicError(422, "stop_id is required")
    stop = _owned(db, TransportStop, int(stop_id), school_id)
    if stop.route_id != route_id:
        raise AcademicError(422, "stop does not belong to route")
    row.stop_id = int(stop_id)
    row.route_id = route_id
    row.updated_at = _now()
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


# ---------------------------------------------------------------------------
# Certificates / ID cards
# ---------------------------------------------------------------------------


def list_certificate_templates(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(db, CertificateTemplate, school_id, page=page, page_size=page_size)


def create_certificate_template(db: Session, school_id: int, body: dict) -> dict:
    name = str(body.get("name") or "").strip()
    if not name:
        raise AcademicError(422, "name is required")
    row = CertificateTemplate(
        school_id=school_id,
        name=name,
        template_type=str(body.get("template_type") or "general"),
        body_text=body.get("body_text"),
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def get_certificate_template(db: Session, school_id: int, row_id: int) -> dict:
    return _row_dict(_owned(db, CertificateTemplate, row_id, school_id))


def update_certificate_template(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    row = _owned(db, CertificateTemplate, row_id, school_id)
    if "name" in body:
        row.name = str(body["name"] or "").strip()
    if "body_text" in body:
        row.body_text = body["body_text"]
    if "template_type" in body:
        row.template_type = str(body["template_type"])
    row.updated_at = _now()
    _commit(db)
    return _row_dict(row)


def soft_delete_certificate_template(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, CertificateTemplate, row_id, school_id))


def _new_verification_token() -> str:
    return secrets.token_urlsafe(32)


def _certificate_verify_path(token: str) -> str:
    return f"/verify/certificate/{token}"


def _ensure_certificate_verify_token(db: Session, row: CertificateIssue) -> str | None:
    """Give older issued certificates a public check token the first time they are opened."""
    token = getattr(row, "verification_token", None)
    if token:
        return str(token)
    token = _new_verification_token()
    row.verification_token = token
    row.updated_at = _now()
    try:
        _commit(db)
        db.refresh(row)
    except Exception:
        db.rollback()
        return getattr(row, "verification_token", None)
    return token


def _certificate_item(row: CertificateIssue) -> dict:
    data = _row_dict(row)
    token = getattr(row, "verification_token", None)
    data["status"] = getattr(row, "status", None) or "issued"
    data["staff_id"] = getattr(row, "staff_id", None)
    data["student_id"] = getattr(row, "student_id", None)
    data["verification_token"] = token
    data["qr_verify_url"] = _certificate_verify_path(token) if token else None
    data["verify_url"] = data["qr_verify_url"]
    return data


def issue_certificate(db: Session, school_id: int, body: dict) -> dict:
    """Issue a certificate to a student or staff (mutually exclusive subject)."""
    template_id = int(body.get("template_id") or 0)
    raw_student = body.get("student_id")
    raw_staff = body.get("staff_id")
    student_id = int(raw_student) if raw_student is not None else None
    staff_id = int(raw_staff) if raw_staff is not None else None
    if not template_id:
        raise AcademicError(422, "template_id is required")
    if (student_id is None and staff_id is None) or (student_id is not None and staff_id is not None):
        raise AcademicError(422, "Provide exactly one of student_id or staff_id")
    _owned(db, CertificateTemplate, template_id, school_id)
    student = _owned(db, Student, student_id, school_id) if student_id is not None else None
    staff = _same_school(db, Staff, staff_id, school_id, "Staff") if staff_id is not None else None
    subject_key = student.id if student else staff.id  # type: ignore[union-attr]
    prefix = "SCERT" if staff else "CERT"
    def certificate_exists(number: str) -> bool:
        return (
            db.query(CertificateIssue.id)
            .filter(
                CertificateIssue.school_id == school_id,
                CertificateIssue.certificate_no == number,
                CertificateIssue.deleted_at.is_(None),
            )
            .first()
            is not None
        )

    cert_no = str(body.get("certificate_no") or "").strip()
    if cert_no:
        if len(cert_no) > 64:
            raise AcademicError(422, "Certificate number must be 64 characters or fewer.")
        if any(ord(char) < 32 or ord(char) == 127 for char in cert_no):
            raise AcademicError(422, "Certificate number contains invalid characters.")
        if cert_no.startswith("IDCARD-"):
            raise AcademicError(422, "Certificate numbers starting with IDCARD- are reserved for ID cards.")
        if certificate_exists(cert_no):
            raise AcademicError(409, "This certificate number is already in use. Choose another number.")
    else:
        base = f"{prefix}-{school_id}-{subject_key}-{int(_now().timestamp())}"
        cert_no = base
        while certificate_exists(cert_no):
            import secrets

            cert_no = f"{base}-{secrets.token_hex(4).upper()}"
    token = _new_verification_token()
    now = _now()
    row = CertificateIssue(
        school_id=school_id,
        template_id=template_id,
        student_id=student.id if student else None,
        staff_id=staff.id if staff else None,
        certificate_no=cert_no,
        issued_at=now,
        data_json=json.dumps(body.get("data") or {}) if body.get("data") is not None else None,
        verification_token=token,
        status="issued",
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _certificate_item(row)


def issue_staff_certificate(db: Session, school_id: int, body: dict) -> dict:
    data = dict(body)
    if not data.get("staff_id"):
        raise AcademicError(422, "staff_id is required")
    data.pop("student_id", None)
    return issue_certificate(db, school_id, data)


def list_certificates(
    db: Session,
    school_id: int,
    *,
    page: int = 1,
    page_size: int = 20,
    student_id: int | None = None,
    staff_id: int | None = None,
    status_filter: str | None = None,
) -> dict:
    page, page_size = _page(page, page_size)
    query = db.query(CertificateIssue).filter(
        CertificateIssue.school_id == school_id,
        CertificateIssue.deleted_at.is_(None),
    )
    if student_id is not None:
        query = query.filter(CertificateIssue.student_id == int(student_id))
    if staff_id is not None:
        query = query.filter(CertificateIssue.staff_id == int(staff_id))
    if status_filter:
        query = query.filter(CertificateIssue.status == status_filter)
    query = query.filter(~CertificateIssue.certificate_no.startswith("IDCARD-"))
    total = query.count()
    rows = (
        query.order_by(CertificateIssue.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    for row in rows:
        _ensure_certificate_verify_token(db, row)
    return _envelope([_certificate_item(r) for r in rows], total, page, page_size)


def get_certificate(db: Session, school_id: int, row_id: int) -> dict:
    row = _owned(db, CertificateIssue, row_id, school_id)
    _ensure_certificate_verify_token(db, row)
    return _certificate_item(row)


def revoke_certificate(db: Session, school_id: int, row_id: int) -> dict:
    row = _owned(db, CertificateIssue, row_id, school_id)
    if getattr(row, "status", None) == "revoked":
        return _certificate_item(row)
    row.status = "revoked"
    row.revoked_at = _now()
    row.updated_at = row.revoked_at
    _commit(db)
    db.refresh(row)
    return _certificate_item(row)


def _certificate_placeholder_map(db: Session, school_id: int, row: CertificateIssue) -> dict[str, str]:
    """Build {placeholder: value} for certificate body_text substitution."""
    school = db.get(School, school_id)
    values: dict[str, str] = {
        "school_name": (school.name if school else "") or "",
        "school_address": (school.address if school else "") or "",
        "certificate_no": row.certificate_no or "",
        "issued_at": row.issued_at.strftime("%Y-%m-%d") if row.issued_at else "",
        "status": str(getattr(row, "status", "issued") or "issued"),
    }
    if row.student_id:
        student = db.get(Student, row.student_id)
        user = db.get(User, student.user_id) if student else None
        first = (getattr(user, "first_name", None) or "") if user else ""
        last = (getattr(user, "last_name", None) or "") if user else ""
        full = _user_name(user) if user else str(row.student_id)
        class_name = ""
        section_name = ""
        session_name = ""
        guardian_name = ""
        if student:
            cs = db.get(ClassSection, student.class_section_id) if student.class_section_id else None
            if cs is not None:
                from app.models.tables import SchoolClass, Section

                klass = db.get(SchoolClass, cs.class_id)
                section = db.get(Section, cs.section_id)
                class_name = str(getattr(klass, "name", "") or "")
                section_name = str(getattr(section, "name", "") or "")
            session = db.get(SessionYear, student.session_year_id) if student.session_year_id else None
            session_name = str(getattr(session, "name", "") or "")
            guardian = db.get(User, student.guardian_id) if student.guardian_id else None
            guardian_name = _user_name(guardian) if guardian else ""
        values.update(
            {
                "name": full,
                "student_name": full,
                "first_name": first,
                "last_name": last,
                "admission_no": str(getattr(student, "admission_no", "") or ""),
                "roll_number": str(getattr(student, "roll_number", "") or ""),
                "class": class_name,
                "section": section_name,
                "guardian": guardian_name,
                "session": session_name,
                "date": values.get("issued_at") or "",
                "staff_name": "",
                "employee_id": "",
            }
        )
    elif row.staff_id:
        staff = db.get(Staff, row.staff_id)
        user = db.get(User, staff.user_id) if staff else None
        full = _user_name(user) if user else str(row.staff_id)
        values.update(
            {
                "name": full,
                "staff_name": full,
                "employee_id": str(getattr(staff, "employee_id", "") or ""),
                "department": str(getattr(staff, "department", "") or ""),
                "designation": str(getattr(staff, "designation", "") or ""),
                "student_name": "",
                "first_name": (getattr(user, "first_name", None) or "") if user else "",
                "last_name": (getattr(user, "last_name", None) or "") if user else "",
                "admission_no": "",
                "roll_number": "",
                "class": "",
                "section": "",
                "guardian": "",
                "session": "",
                "date": values.get("issued_at") or "",
            }
        )
    raw = getattr(row, "data_json", None)
    if raw:
        try:
            extra = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError, json.JSONDecodeError):
            extra = None
        if isinstance(extra, dict):
            for key, val in extra.items():
                if val is None:
                    continue
                values[str(key)] = str(val)
    return values


def _fill_certificate_body(template_text: str | None, values: dict[str, str]) -> str:
    import re

    text = str(template_text or "")
    if not text:
        return ""

    def repl(match: re.Match[str]) -> str:
        key = match.group(1).strip()
        return values.get(key, match.group(0))

    # Support {student_name} and {{student_name}}.
    text = re.sub(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}", repl, text)
    text = re.sub(r"\{\s*([a-zA-Z0-9_]+)\s*\}", repl, text)
    return text


def _pdf_text(value: object, limit: int = 4000) -> str:
    return str(value or "").encode("latin-1", "replace").decode("latin-1")[:limit]


def _pdf_bytes(output: object) -> bytes:
    if isinstance(output, (bytes, bytearray)):
        return bytes(output)
    return str(output or "").encode("latin-1", "replace")


def _fallback_certificate_pdf(lines: list[str]) -> bytes:
    """A simple PDF when fpdf2 is unavailable, so a download still returns a file."""
    escaped = [str(line or "").encode("latin-1", "replace").decode("latin-1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for line in lines]
    commands = ["BT", "/F1 12 Tf", "50 780 Td"]
    for index, line in enumerate(escaped):
        if index:
            commands.append("0 -18 Td")
        commands.append(f"({line[:90]}) Tj")
    commands.append("ET")
    stream = "\n".join(commands).encode("latin-1")
    objects = [
        b"1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n",
        b"2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj\n",
        b"3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>endobj\n",
        b"4 0 obj<< /Length %d >>stream\n" % len(stream) + stream + b"\nendstream\nendobj\n",
        b"5 0 obj<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets[1:]:
        out.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
    return bytes(out)


def _pdf_write(pdf: object, text: str, height: float = 8, align: str = "C") -> None:
    """Write a full-width line and keep the cursor on the left margin for the next line."""
    pdf.set_x(pdf.l_margin)  # type: ignore[attr-defined]
    pdf.multi_cell(pdf.epw, height, _pdf_text(text), align=align)  # type: ignore[attr-defined]


def render_certificate_pdf(db: Session, school_id: int, row_id: int) -> bytes:
    row = _owned(db, CertificateIssue, row_id, school_id)
    _ensure_certificate_verify_token(db, row)
    template = _owned(db, CertificateTemplate, row.template_id, school_id)
    placeholders = _certificate_placeholder_map(db, school_id, row)
    subject_line = ""
    if row.student_id:
        subject_line = f"Student: {placeholders.get('name') or placeholders.get('student_name') or row.student_id}"
    elif row.staff_id:
        subject_line = f"Staff: {placeholders.get('name') or placeholders.get('staff_name') or row.staff_id}"
    body = _fill_certificate_body(template.body_text, placeholders)
    school_name = placeholders.get("school_name") or "Certificate"
    date_line = f"Date: {placeholders.get('date') or placeholders.get('issued_at') or ''}"
    token = getattr(row, "verification_token", None)
    lines = [school_name, template.name, f"Certificate No: {row.certificate_no}"]
    if subject_line:
        lines.append(subject_line)
    lines.append(date_line)
    if str(getattr(row, "status", "issued") or "issued") != "issued":
        lines.append(f"Status: {getattr(row, 'status', 'issued')}")
    if body:
        lines.extend(str(body).splitlines() or [body])
    if token:
        lines.append(f"Verify: {_certificate_verify_path(token)}")
    try:
        from fpdf import FPDF

        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 18)
        _pdf_write(pdf, school_name, 12)
        pdf.set_font("Helvetica", "B", 14)
        _pdf_write(pdf, str(template.name or "Certificate"), 10)
        pdf.set_font("Helvetica", size=11)
        pdf.ln(2)
        _pdf_write(pdf, f"Certificate No: {row.certificate_no}")
        if subject_line:
            _pdf_write(pdf, subject_line)
        _pdf_write(pdf, date_line)
        if str(getattr(row, "status", "issued") or "issued") != "issued":
            _pdf_write(pdf, f"Status: {getattr(row, 'status', 'issued')}")
        if body:
            pdf.ln(6)
            pdf.set_font("Helvetica", size=11)
            _pdf_write(pdf, body, 8, align="L")
        if token:
            pdf.ln(6)
            pdf.set_font("Helvetica", size=9)
            _pdf_write(pdf, f"Verify: {_certificate_verify_path(token)}", 6, align="L")
        from app.services.v1.school_logo_storage import resolve_stored_image

        school = db.get(School, school_id)
        logo_file = resolve_stored_image(school.logo if school else None)
        if logo_file is not None:
            try:
                pdf.image(str(logo_file), x=90, y=12, w=28)
            except Exception:
                pass
        settings = get_id_card_settings(db, school_id)
        signature_url = None
        raw_fields = settings.get("show_fields_json") or settings.get("show_fields")
        if isinstance(raw_fields, str) and raw_fields.strip():
            try:
                parsed_fields = json.loads(raw_fields)
            except (TypeError, ValueError):
                parsed_fields = {}
        elif isinstance(raw_fields, dict):
            parsed_fields = raw_fields
        else:
            parsed_fields = {}
        if isinstance(parsed_fields, dict):
            signature_url = parsed_fields.get("signature")
        signature_file = resolve_stored_image(str(signature_url) if signature_url else None)
        if signature_file is not None:
            try:
                pdf.ln(10)
                pdf.image(str(signature_file), x=140, w=40)
                pdf.set_font("Helvetica", size=9)
                _pdf_write(pdf, "Authorised signature", 6, align="R")
            except Exception:
                pass
        payload = _pdf_bytes(pdf.output())
        if payload.startswith(b"%PDF"):
            return payload
    except Exception:
        pass
    return _fallback_certificate_pdf([_pdf_text(line, 90) for line in lines])


def verify_certificate_public(db: Session, token: str) -> dict:
    """Minimal public validity check — no PII beyond certificate number and status."""
    key = (token or "").strip()
    if not key:
        raise AcademicError(404, "Certificate not found")
    row = (
        db.query(CertificateIssue)
        .filter(
            CertificateIssue.verification_token == key,
            CertificateIssue.deleted_at.is_(None),
        )
        .first()
    )
    if row is None:
        raise AcademicError(404, "Certificate not found")
    status_val = getattr(row, "status", None) or "issued"
    return {
        "valid": status_val == "issued",
        "status": status_val,
        "certificate_no": row.certificate_no,
        "issued_at": row.issued_at.isoformat() if row.issued_at else None,
        "revoked_at": row.revoked_at.isoformat() if getattr(row, "revoked_at", None) else None,
        "subject_type": "staff" if row.staff_id else "student",
    }


def _ensure_student_id_card_token(db: Session, school_id: int, student_id: int) -> str | None:
    """Return an issued student certificate token, minting one on an older certificate or ID-card record."""
    existing = (
        db.query(CertificateIssue)
        .filter(
            CertificateIssue.school_id == school_id,
            CertificateIssue.student_id == student_id,
            CertificateIssue.deleted_at.is_(None),
            CertificateIssue.status == "issued",
        )
        .order_by(CertificateIssue.id.desc())
        .first()
    )
    if existing is not None:
        return _ensure_certificate_verify_token(db, existing)
    template = (
        db.query(CertificateTemplate)
        .filter(CertificateTemplate.school_id == school_id, CertificateTemplate.deleted_at.is_(None))
        .order_by(CertificateTemplate.id.asc())
        .first()
    )
    if template is None:
        now = _now()
        template = CertificateTemplate(
            school_id=school_id,
            name="Student ID card",
            template_type="id_card",
            body_text="Student ID card",
            created_at=now,
            updated_at=now,
        )
        db.add(template)
        db.flush()
    token = _new_verification_token()
    now = _now()
    student = _owned(db, Student, student_id, school_id)
    row = CertificateIssue(
        school_id=school_id,
        branch_id=int(getattr(student, "branch_id", 0) or 0),
        template_id=template.id,
        student_id=student_id,
        staff_id=None,
        certificate_no=f"IDCARD-{school_id}-S{student_id}-{int(now.timestamp())}",
        issued_at=now,
        data_json=json.dumps({"purpose": "id_card"}),
        verification_token=token,
        status="issued",
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    _commit(db)
    return token


def _ensure_staff_id_card_token(db: Session, school_id: int, staff_id: int) -> str | None:
    """Return an existing issued staff certificate token, or mint a lightweight ID-card token cert."""
    existing = (
        db.query(CertificateIssue)
        .filter(
            CertificateIssue.school_id == school_id,
            CertificateIssue.staff_id == staff_id,
            CertificateIssue.deleted_at.is_(None),
            CertificateIssue.status == "issued",
            CertificateIssue.verification_token.isnot(None),
        )
        .order_by(CertificateIssue.id.desc())
        .first()
    )
    if existing and existing.verification_token:
        return existing.verification_token
    # Mint a dedicated ID-card verification record using first template if any.
    template = (
        db.query(CertificateTemplate)
        .filter(CertificateTemplate.school_id == school_id, CertificateTemplate.deleted_at.is_(None))
        .order_by(CertificateTemplate.id.asc())
        .first()
    )
    if template is None:
        now = _now()
        template = CertificateTemplate(
            school_id=school_id,
            name="Staff ID card",
            template_type="id_card",
            body_text="Staff ID card",
            created_at=now,
            updated_at=now,
        )
        db.add(template)
        db.flush()
    token = _new_verification_token()
    now = _now()
    staff = _same_school(db, Staff, staff_id, school_id, "Staff")
    row = CertificateIssue(
        school_id=school_id,
        branch_id=int(getattr(staff, "branch_id", 0) or 0),
        template_id=template.id,
        student_id=None,
        staff_id=staff_id,
        certificate_no=f"IDCARD-{school_id}-{staff_id}-{int(now.timestamp())}",
        issued_at=now,
        data_json=json.dumps({"purpose": "id_card"}),
        verification_token=token,
        status="issued",
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    _commit(db)
    return token


def get_id_card_settings(db: Session, school_id: int) -> dict:
    row = (
        db.query(IdCardSetting)
        .filter(IdCardSetting.school_id == school_id, IdCardSetting.deleted_at.is_(None))
        .first()
    )
    if row is None:
        return {"school_id": school_id, "front_template": None, "back_template": None, "show_fields_json": None}
    return _row_dict(row)


def put_id_card_settings(db: Session, school_id: int, body: dict) -> dict:
    row = (
        db.query(IdCardSetting)
        .filter(IdCardSetting.school_id == school_id, IdCardSetting.deleted_at.is_(None))
        .first()
    )
    if row is None:
        row = IdCardSetting(
            school_id=school_id,
            front_template=body.get("front_template"),
            back_template=body.get("back_template"),
            show_fields_json=json.dumps(body["show_fields"]) if isinstance(body.get("show_fields"), (dict, list)) else body.get("show_fields_json"),
            created_at=_now(),
            updated_at=_now(),
        )
        db.add(row)
    else:
        if "front_template" in body:
            row.front_template = body["front_template"]
        if "back_template" in body:
            row.back_template = body["back_template"]
        if "show_fields" in body:
            row.show_fields_json = json.dumps(body["show_fields"])
        if "show_fields_json" in body:
            row.show_fields_json = body["show_fields_json"]
        row.updated_at = _now()
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def student_id_card_payload(db: Session, school_id: int, student_id: int) -> dict:
    student = _owned(db, Student, student_id, school_id)
    user = db.get(User, student.user_id)
    settings = get_id_card_settings(db, school_id)
    token = _ensure_student_id_card_token(db, school_id, student_id)
    qr_url = _certificate_verify_path(token) if token else None
    class_name = ""
    section_name = ""
    session_name = ""
    guardian_name = ""
    cs = db.get(ClassSection, student.class_section_id) if student.class_section_id else None
    if cs is not None:
        from app.models.tables import SchoolClass, Section

        klass = db.get(SchoolClass, cs.class_id)
        section = db.get(Section, cs.section_id)
        class_name = str(getattr(klass, "name", "") or "")
        section_name = str(getattr(section, "name", "") or "")
    session = db.get(SessionYear, student.session_year_id) if student.session_year_id else None
    session_name = str(getattr(session, "name", "") or "")
    guardian = db.get(User, student.guardian_id) if student.guardian_id else None
    if guardian is not None:
        guardian_name = " ".join(part for part in [guardian.first_name, guardian.last_name] if part).strip()
    return {
        "type": "student",
        "student_id": student.id,
        "admission_no": student.admission_no,
        "roll_number": student.roll_number,
        "class_section_id": student.class_section_id,
        "session_year_id": student.session_year_id,
        "class_name": class_name,
        "section_name": section_name,
        "session_name": session_name,
        "guardian_name": guardian_name,
        "first_name": user.first_name if user else "",
        "last_name": user.last_name if user else "",
        "image": user.image if user else None,
        "settings": settings,
        "qr_verify_url": qr_url,
        "qr_code_url": qr_url,
    }


def staff_id_card_payload(db: Session, school_id: int, staff_id: int) -> dict:
    staff = _same_school(db, Staff, staff_id, school_id, "Staff")
    user = db.get(User, staff.user_id)
    settings = get_id_card_settings(db, school_id)
    token = _ensure_staff_id_card_token(db, school_id, staff_id)
    qr_url = _certificate_verify_path(token) if token else None
    return {
        "type": "staff",
        "staff_id": staff.id,
        "employee_id": staff.employee_id,
        "department": staff.department,
        "designation": staff.designation,
        "first_name": user.first_name if user else "",
        "last_name": user.last_name if user else "",
        "image": user.image if user else None,
        "settings": settings,
        "qr_verify_url": qr_url,
        "qr_code_url": qr_url,
    }


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------


def _branch_ids_filter(branch_id: int | None, allowed_branch_ids: list[int] | None) -> list[int] | None:
    if branch_id is not None and branch_id != 0:
        return [branch_id]
    if allowed_branch_ids is not None:
        return list(allowed_branch_ids)
    return None


def report_students(
    db: Session,
    school_id: int,
    *,
    branch_id: int | None = None,
    allowed_branch_ids: list[int] | None = None,
) -> dict:
    q = db.query(func.count(Student.id)).filter(Student.school_id == school_id, Student.deleted_at.is_(None))
    status_q = db.query(Student.enrollment_status, func.count(Student.id)).filter(
        Student.school_id == school_id, Student.deleted_at.is_(None)
    )
    bids = _branch_ids_filter(branch_id, allowed_branch_ids)
    if bids is not None and hasattr(Student, "branch_id"):
        q = q.filter(Student.branch_id.in_(bids))
        status_q = status_q.filter(Student.branch_id.in_(bids))
    total = q.scalar() or 0
    by_status = status_q.group_by(Student.enrollment_status).all()
    return {
        "total": int(total),
        "by_enrollment_status": {s or "unknown": int(c) for s, c in by_status},
        "branch_id": branch_id,
        "consolidated": branch_id in (None, 0) and allowed_branch_ids is not None,
    }


def report_teachers(
    db: Session,
    school_id: int,
    *,
    branch_id: int | None = None,
    allowed_branch_ids: list[int] | None = None,
) -> dict:
    q = db.query(func.count(Staff.id)).filter(Staff.school_id == school_id)
    bids = _branch_ids_filter(branch_id, allowed_branch_ids)
    if bids is not None and hasattr(Staff, "branch_id"):
        q = q.filter(Staff.branch_id.in_(bids))
    total = q.scalar() or 0
    from app.models.tables import USER_MODEL, ModelHasRole, Role

    # total_staff counts everybody; teachers are the staff who hold the Teacher role.
    teacher_users = (
        select(ModelHasRole.model_id)
        .join(Role, Role.id == ModelHasRole.role_id)
        .where(
            ModelHasRole.model_type == USER_MODEL,
            Role.school_id == school_id,
            Role.name == "Teacher",
        )
    )
    teachers = q.filter(Staff.user_id.in_(teacher_users)).scalar() or 0
    return {
        "total_staff": int(total),
        "total_teachers": int(teachers),
        "branch_id": branch_id,
        "consolidated": branch_id in (None, 0) and allowed_branch_ids is not None,
    }


def report_staff(
    db: Session,
    school_id: int,
    *,
    branch_id: int | None = None,
    allowed_branch_ids: list[int] | None = None,
) -> dict:
    q = db.query(func.count(Staff.id)).filter(Staff.school_id == school_id)
    status_q = db.query(Staff.employment_status, func.count(Staff.id)).filter(
        Staff.school_id == school_id
    )
    bids = _branch_ids_filter(branch_id, allowed_branch_ids)
    if bids is not None and hasattr(Staff, "branch_id"):
        q = q.filter(Staff.branch_id.in_(bids))
        status_q = status_q.filter(Staff.branch_id.in_(bids))
    total = q.scalar() or 0
    by_status = status_q.group_by(Staff.employment_status).all()
    return {
        "total": int(total),
        "by_employment_status": {s or "unknown": int(c) for s, c in by_status},
        "branch_id": branch_id,
        "consolidated": branch_id in (None, 0) and allowed_branch_ids is not None,
    }


def report_exams(
    db: Session,
    school_id: int,
    *,
    branch_id: int | None = None,
    allowed_branch_ids: list[int] | None = None,
) -> dict:
    exams_q = db.query(func.count(Exam.id)).filter(
        Exam.school_id == school_id, Exam.deleted_at.is_(None)
    )
    results_q = db.query(func.count(OfflineExamResult.id)).filter(
        OfflineExamResult.school_id == school_id, OfflineExamResult.deleted_at.is_(None)
    )
    bids = _branch_ids_filter(branch_id, allowed_branch_ids)
    if bids is not None:
        if hasattr(Exam, "branch_id"):
            exams_q = exams_q.filter(Exam.branch_id.in_(bids))
        if hasattr(OfflineExamResult, "branch_id"):
            results_q = results_q.filter(OfflineExamResult.branch_id.in_(bids))
    exams = exams_q.scalar() or 0
    results = results_q.scalar() or 0
    return {
        "exams": int(exams),
        "processed_results": int(results),
        "branch_id": branch_id,
        "consolidated": branch_id in (None, 0) and allowed_branch_ids is not None,
    }


def report_expenses(
    db: Session,
    school_id: int,
    *,
    branch_id: int | None = None,
    allowed_branch_ids: list[int] | None = None,
) -> dict:
    total_q = db.query(func.coalesce(func.sum(Expense.amount), 0)).filter(
        Expense.school_id == school_id
    )
    count_q = db.query(func.count(Expense.id)).filter(Expense.school_id == school_id)
    bids = _branch_ids_filter(branch_id, allowed_branch_ids)
    if bids is not None and hasattr(Expense, "branch_id"):
        total_q = total_q.filter(Expense.branch_id.in_(bids))
        count_q = count_q.filter(Expense.branch_id.in_(bids))
    total = total_q.scalar()
    count = count_q.scalar() or 0
    return {
        "total_amount": float(total or 0),
        "count": int(count),
        "branch_id": branch_id,
        "consolidated": branch_id in (None, 0) and allowed_branch_ids is not None,
    }


def report_income(
    db: Session,
    school_id: int,
    *,
    branch_id: int | None = None,
    allowed_branch_ids: list[int] | None = None,
) -> dict:
    total_q = db.query(func.coalesce(func.sum(IncomeRecord.amount), 0)).filter(
        IncomeRecord.school_id == school_id, IncomeRecord.deleted_at.is_(None)
    )
    count_q = db.query(func.count(IncomeRecord.id)).filter(
        IncomeRecord.school_id == school_id, IncomeRecord.deleted_at.is_(None)
    )
    bids = _branch_ids_filter(branch_id, allowed_branch_ids)
    if bids is not None and hasattr(IncomeRecord, "branch_id"):
        total_q = total_q.filter(IncomeRecord.branch_id.in_(bids))
        count_q = count_q.filter(IncomeRecord.branch_id.in_(bids))
    total = total_q.scalar()
    count = count_q.scalar() or 0
    return {
        "total_amount": float(total or 0),
        "count": int(count),
        "branch_id": branch_id,
        "consolidated": branch_id in (None, 0) and allowed_branch_ids is not None,
    }


def report_financial_summary(
    db: Session,
    school_id: int,
    *,
    branch_id: int | None = None,
    allowed_branch_ids: list[int] | None = None,
) -> dict:
    income = report_income(
        db, school_id, branch_id=branch_id, allowed_branch_ids=allowed_branch_ids
    )
    expense = report_expenses(
        db, school_id, branch_id=branch_id, allowed_branch_ids=allowed_branch_ids
    )
    fees_q = db.query(func.coalesce(func.sum(FeePayment.amount), 0)).filter(
        FeePayment.school_id == school_id,
        FeePayment.deleted_at.is_(None),
        FeePayment.status == "success",
    )
    bids = _branch_ids_filter(branch_id, allowed_branch_ids)
    if bids is not None and hasattr(FeePayment, "branch_id"):
        fees_q = fees_q.filter(FeePayment.branch_id.in_(bids))
    fees_collected = fees_q.scalar()
    return {
        "income_total": income["total_amount"],
        "expense_total": expense["total_amount"],
        "fees_collected": float(fees_collected or 0),
        "net": income["total_amount"] - expense["total_amount"],
        "branch_id": branch_id,
        "consolidated": branch_id in (None, 0) and allowed_branch_ids is not None,
    }


# ---------------------------------------------------------------------------
# Diary / notifications / announcements / sliders / gallery
# ---------------------------------------------------------------------------


def list_diary_categories(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(db, DiaryCategory, school_id, page=page, page_size=page_size)


def create_diary_category(db: Session, school_id: int, body: dict) -> dict:
    name = str(body.get("name") or "").strip()
    if not name:
        raise AcademicError(422, "name is required")
    row = DiaryCategory(school_id=school_id, name=name, created_at=_now(), updated_at=_now())
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def soft_delete_diary_category(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, DiaryCategory, row_id, school_id))


def list_student_diaries(db: Session, school_id: int, page: int = 1, page_size: int = 20, student_id: int | None = None) -> dict:
    def filt(q):
        if student_id is not None:
            q = q.filter(StudentDiaryEntry.student_id == student_id)
        return q

    return _list_active(db, StudentDiaryEntry, school_id, page=page, page_size=page_size, filters=filt)


def create_student_diary(db: Session, school_id: int, body: dict) -> dict:
    student_id = int(body.get("student_id") or 0)
    title = str(body.get("title") or "").strip()
    if not student_id or not title:
        raise AcademicError(422, "student_id and title are required")
    _owned(db, Student, student_id, school_id)
    cat = body.get("category_id")
    if cat is not None:
        _owned(db, DiaryCategory, int(cat), school_id)
    row = StudentDiaryEntry(
        school_id=school_id,
        category_id=int(cat) if cat is not None else None,
        student_id=student_id,
        title=title,
        body=body.get("body"),
        entry_date=_parse_date(body.get("entry_date") or date.today().isoformat(), "entry_date"),
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def soft_delete_student_diary(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, StudentDiaryEntry, row_id, school_id))


_ANNOUNCEMENT_STATUSES = frozenset({"draft", "scheduled", "published", "archived"})
_AUDIENCE_VALUES = frozenset({"all", "students", "parents", "teachers", "staff"})


def _normalize_audience(raw) -> list[str]:
    if raw is None:
        return ["all"]
    if isinstance(raw, dict):
        raw = raw.get("roles") or raw.get("audience") or ["all"]
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list) or not raw:
        raise AcademicError(422, "audience must be a non-empty list")
    out: list[str] = []
    for item in raw:
        key = str(item).strip().lower()
        if key not in _AUDIENCE_VALUES:
            raise AcademicError(422, f"Invalid audience value: {item}")
        if key not in out:
            out.append(key)
    return out


def _target_user_ids(db: Session, school_id: int, body: dict) -> list[int] | None:
    ids: set[int] = set()
    targeted = False
    for raw in body.get("user_ids") or []:
        targeted = True
        ids.add(int(raw))
    student_id = body.get("student_id")
    if student_id:
        targeted = True
        from app.services.v1.notification_delivery import _fee_reminder_user_ids

        ids.update(_fee_reminder_user_ids(db, school_id, int(student_id)))
    staff_id = body.get("staff_id")
    if staff_id:
        targeted = True
        staff = db.get(Staff, int(staff_id))
        if staff is None or staff.school_id != school_id:
            raise AcademicError(404, "Staff member not found")
        if staff.user_id:
            ids.add(int(staff.user_id))
    return sorted(ids) if targeted else None


def _parse_audience_json(raw: str | None) -> list[str]:
    from app.services.v1.notification_delivery import audience_names

    return audience_names(raw)


def _notification_item(row: Notification) -> dict:
    data = _row_dict(row)
    data["audience"] = _parse_audience_json(getattr(row, "audience_json", None))
    data["delivery"] = getattr(row, "delivery", None) or "queued"
    data["recipients"] = getattr(row, "recipients", None)
    data["delivered"] = getattr(row, "delivered", None) or 0
    data["failed"] = getattr(row, "failed", None) or 0
    data["failure_reason"] = getattr(row, "failure_reason", None)
    return data


def list_notifications(
    db: Session,
    school_id: int,
    page: int = 1,
    page_size: int = 20,
    *,
    q: str | None = None,
    delivery: str | None = None,
) -> dict:
    page, page_size = _page(page, page_size)
    query = db.query(Notification).filter(
        Notification.school_id == school_id, Notification.deleted_at.is_(None)
    )
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(Notification.title.ilike(like))
    if delivery:
        query = query.filter(Notification.delivery == delivery)
    total = query.count()
    rows = query.order_by(Notification.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return _envelope([_notification_item(r) for r in rows], total, page, page_size)


def _notification_audience(db: Session, school_id: int, body: dict) -> list[str] | dict:
    """Whole groups, or only the named users and/or the people of the named class sections."""
    from app.services.v1 import notification_delivery as notif

    user_ids = {int(uid) for uid in body.get("user_ids") or []}
    section_ids = {int(cid) for cid in body.get("class_section_ids") or []}
    if not user_ids and not section_ids:
        return _normalize_audience(body.get("audience"))
    found = {
        int(uid)
        for (uid,) in db.query(User.id).filter(
            User.id.in_(user_ids), User.school_id == school_id, User.deleted_at.is_(None)
        )
    }
    if found != user_ids:
        raise AcademicError(422, "user_ids must be active users of this school")
    names: list[str] = []
    if section_ids:
        names = _normalize_audience(body.get("audience") or ["students", "parents"])
        if set(names) - {"all", "students", "parents"}:
            raise AcademicError(422, "A class can only be sent to students, parents or all")
        for section_id in section_ids:
            _same_school(db, ClassSection, section_id, school_id, "Class section")
        user_ids |= notif.class_section_user_ids(db, school_id, section_ids, names)
    if not user_ids:
        raise AcademicError(422, "Nobody in the chosen classes can receive this notification")
    return notif.targeted_audience(user_ids, audience=names)


def create_notification(db: Session, school_id: int, body: dict, *, created_by: str | None = None) -> dict:
    title = str(body.get("title") or "").strip()
    if not title:
        raise AcademicError(422, "title is required")
    merged = dict(body)
    extra_ids = _target_user_ids(db, school_id, body)
    if extra_ids is not None:
        merged["user_ids"] = extra_ids
    audience = _notification_audience(db, school_id, merged)
    row = Notification(
        title=title,
        body=body.get("body"),
        status=int(body.get("status", 1)),
        school_id=school_id,
        created_by=created_by,
        audience_json=json.dumps(audience),
        delivery="queued",
        recipients=0,
        delivered=0,
        failed=0,
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _notification_item(row)


def get_notification(db: Session, school_id: int, row_id: int) -> dict:
    row = db.get(Notification, row_id)
    if row is None or row.school_id != school_id or row.deleted_at is not None:
        raise AcademicError(404, "Notification not found")
    return _notification_item(row)


def cancel_notification(db: Session, school_id: int, row_id: int) -> dict:
    from app.services.v1 import notification_delivery as notif

    return notif.cancel_notification(db, school_id, row_id)


def _lazy_publish_announcement(db: Session, row: Announcement) -> None:
    """Flip scheduled → published when publish_at has passed (no cron)."""
    if getattr(row, "status", None) != "scheduled":
        return
    publish_at = getattr(row, "publish_at", None)
    if publish_at is None:
        return
    now = _now()
    if publish_at <= now:
        row.status = "published"
        row.published_at = row.published_at or now
        row.updated_at = now


def _announcement_item(row: Announcement) -> dict:
    data = _row_dict(row)
    data["audience"] = _parse_audience_json(getattr(row, "audience_json", None))
    data["status"] = getattr(row, "status", None) or "published"
    data["publish_at"] = data.get("publish_at")
    data["published_at"] = data.get("published_at")
    return data


def list_announcements(
    db: Session,
    school_id: int,
    page: int = 1,
    page_size: int = 20,
    *,
    status_filter: str | None = None,
    q: str | None = None,
    branch_id: int | None = None,
) -> dict:
    page, page_size = _page(page, page_size)
    query = db.query(Announcement).filter(
        Announcement.school_id == school_id,
        Announcement.deleted_at.is_(None),
    )
    if branch_id is not None and hasattr(Announcement, "branch_id"):
        query = query.filter(Announcement.branch_id == branch_id)
    if status_filter:
        query = query.filter(Announcement.status == status_filter)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(Announcement.title.ilike(like))
    total = query.count()
    rows = query.order_by(Announcement.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    dirty = False
    for row in rows:
        before = row.status
        _lazy_publish_announcement(db, row)
        if row.status != before:
            dirty = True
    if dirty:
        _commit(db)
    return _envelope([_announcement_item(r) for r in rows], total, page, page_size)


def get_announcement(db: Session, school_id: int, row_id: int) -> dict:
    row = _owned(db, Announcement, row_id, school_id)
    if getattr(row, "deleted_at", None) is not None:
        raise AcademicError(404, "Announcement not found")
    before = row.status
    _lazy_publish_announcement(db, row)
    if row.status != before:
        _commit(db)
        db.refresh(row)
    return _announcement_item(row)


def create_announcement(
    db: Session, school_id: int, body: dict, *, branch_id: int | None = None
) -> dict:
    title = str(body.get("title") or "").strip()
    session_year_id = int(body.get("session_year_id") or 0)
    if not title or not session_year_id:
        raise AcademicError(422, "title and session_year_id are required")
    _same_school(db, SessionYear, session_year_id, school_id, "Session year")
    audience = _normalize_audience(body.get("audience"))
    publish_at = _parse_datetime(body.get("publish_at"), "publish_at") if body.get("publish_at") else None
    status_val = str(body.get("status") or "").strip().lower() or None
    now = _now()
    if status_val is None:
        if publish_at and publish_at > now:
            status_val = "scheduled"
        else:
            status_val = "published"
    if status_val not in _ANNOUNCEMENT_STATUSES:
        raise AcademicError(422, "Invalid announcement status")
    if status_val == "scheduled" and publish_at is None:
        raise AcademicError(422, "publish_at is required when status is scheduled")
    published_at = now if status_val == "published" else None
    if status_val == "scheduled" and publish_at and publish_at <= now:
        status_val = "published"
        published_at = now
    resolved_branch = branch_id if branch_id is not None else body.get("branch_id")
    if resolved_branch is not None:
        resolved_branch = int(resolved_branch)
    row = Announcement(
        title=title,
        description=body.get("description") or body.get("body"),
        session_year_id=session_year_id,
        school_id=school_id,
        branch_id=resolved_branch,
        status=status_val,
        audience_json=json.dumps(audience),
        publish_at=publish_at,
        published_at=published_at,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _announcement_item(row)


def update_announcement(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    row = _owned(db, Announcement, row_id, school_id)
    if getattr(row, "deleted_at", None) is not None:
        raise AcademicError(404, "Announcement not found")
    data = sanitize_body(body)
    if "title" in data and data["title"] is not None:
        title = str(data["title"]).strip()
        if not title:
            raise AcademicError(422, "title is required")
        row.title = title
    if "description" in data or "body" in data:
        row.description = data.get("description") if "description" in data else data.get("body")
    if "session_year_id" in data and data["session_year_id"] is not None:
        _same_school(db, SessionYear, int(data["session_year_id"]), school_id, "Session year")
        row.session_year_id = int(data["session_year_id"])
    if "audience" in data:
        row.audience_json = json.dumps(_normalize_audience(data["audience"]))
    if "publish_at" in data:
        row.publish_at = (
            _parse_datetime(data["publish_at"], "publish_at") if data["publish_at"] else None
        )
    if "status" in data and data["status"] is not None:
        status_val = str(data["status"]).strip().lower()
        if status_val not in _ANNOUNCEMENT_STATUSES:
            raise AcademicError(422, "Invalid announcement status")
        row.status = status_val
        if status_val == "published" and row.published_at is None:
            row.published_at = _now()
    _lazy_publish_announcement(db, row)
    row.updated_at = _now()
    _commit(db)
    db.refresh(row)
    return _announcement_item(row)


def soft_delete_announcement(db: Session, school_id: int, row_id: int) -> dict:
    row = _owned(db, Announcement, row_id, school_id)
    return _soft_delete(db, row)


def list_sliders(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(db, SchoolSlider, school_id, page=page, page_size=page_size)


def create_slider(db: Session, school_id: int, body: dict) -> dict:
    title = str(body.get("title") or "").strip()
    if not title:
        raise AcademicError(422, "title is required")
    row = SchoolSlider(
        school_id=school_id,
        title=title,
        image_url=body.get("image_url"),
        link_url=body.get("link_url"),
        sort_order=int(body.get("sort_order") or 0),
        status=int(body.get("status", 1)),
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def update_slider(db: Session, school_id: int, row_id: int, body: dict) -> dict:
    row = _owned(db, SchoolSlider, row_id, school_id)
    for key in ("title", "image_url", "link_url"):
        if key in body:
            setattr(row, key, body[key] if key != "title" else str(body[key] or "").strip())
    if "sort_order" in body:
        row.sort_order = int(body["sort_order"])
    if "status" in body:
        row.status = int(body["status"])
    row.updated_at = _now()
    _commit(db)
    return _row_dict(row)


def soft_delete_slider(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, SchoolSlider, row_id, school_id))


def list_gallery(db: Session, school_id: int, page: int = 1, page_size: int = 20) -> dict:
    return _list_active(db, SchoolGalleryItem, school_id, page=page, page_size=page_size)


def create_gallery_item(db: Session, school_id: int, body: dict) -> dict:
    title = str(body.get("title") or "").strip()
    if not title:
        raise AcademicError(422, "title is required")
    row = SchoolGalleryItem(
        school_id=school_id,
        title=title,
        image_url=body.get("image_url"),
        sort_order=int(body.get("sort_order") or 0),
        created_at=_now(),
        updated_at=_now(),
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return _row_dict(row)


def soft_delete_gallery_item(db: Session, school_id: int, row_id: int) -> dict:
    return _soft_delete(db, _owned(db, SchoolGalleryItem, row_id, school_id))


# ---------------------------------------------------------------------------
# Subscription catalog (read-only)
# ---------------------------------------------------------------------------


def list_subscription_plans(db: Session, school_id: int) -> dict:
    del school_id  # catalog is global; auth still school-scoped at router
    rows = (
        db.query(Package)
        .filter(Package.deleted_at.is_(None), Package.status == 1)
        .order_by(Package.id.asc())
        .all()
    )
    return {
        "items": [
            {
                "id": p.id,
                "name": p.name,
                "description": p.description,
                "monthly_price": p.monthly_price,
                "yearly_price": p.yearly_price,
                "student_limit": p.student_limit,
                "staff_limit": p.staff_limit,
                "status": p.status,
            }
            for p in rows
        ],
        "total": len(rows),
    }


def list_subscription_addons(db: Session, school_id: int) -> dict:
    del school_id
    rows = (
        db.query(Addon)
        .filter(Addon.deleted_at.is_(None), Addon.status == 1)
        .order_by(Addon.id.asc())
        .all()
    )
    return {
        "items": [
            {"id": a.id, "name": a.name, "description": a.description, "price": a.price, "status": a.status}
            for a in rows
        ],
        "total": len(rows),
    }


# ---- Staff bulk upload + Spatie role permissions (school-scoped) ----


def list_staff_roles(db: Session, school_id: int) -> dict:
    """List Spatie web roles for this school (Teacher/Staff and any custom roles)."""
    from app.models.tables import Role

    rows = (
        db.query(Role)
        .filter(Role.school_id == school_id, Role.guard_name == "web")
        .order_by(Role.name.asc())
        .all()
    )
    return {
        "items": [{"id": r.id, "name": r.name, "school_id": r.school_id} for r in rows],
        "total": len(rows),
    }


def get_staff_user_roles(db: Session, school_id: int, user_id: int) -> dict:
    from app.models.tables import USER_MODEL, ModelHasRole, Role

    user = db.get(User, user_id)
    if user is None or user.school_id != school_id or user.deleted_at is not None:
        raise AcademicError(404, "Staff user not found")
    roles = (
        db.query(Role)
        .join(ModelHasRole, ModelHasRole.role_id == Role.id)
        .filter(
            ModelHasRole.model_id == user_id,
            ModelHasRole.model_type == USER_MODEL,
            Role.school_id == school_id,
            Role.guard_name == "web",
        )
        .order_by(Role.name.asc())
        .all()
    )
    return {
        "user_id": user_id,
        "roles": [{"id": r.id, "name": r.name} for r in roles],
    }


def set_staff_user_roles(db: Session, school_id: int, user_id: int, role_names: list[str]) -> dict:
    """Replace school-scoped Spatie roles for a staff/teacher user.

    Allowed names are existing school roles or Teacher/Staff (auto-created).
    Does not change v1 school-admin RBAC keys (those stay Super Admin).
    """
    from app.models.tables import USER_MODEL, ModelHasRole, Role
    from app.services.v1.school_academics import _assign_user_role, _ensure_school_role

    user = db.get(User, user_id)
    if user is None or user.school_id != school_id or user.deleted_at is not None:
        raise AcademicError(404, "Staff user not found")
    if not role_names:
        raise AcademicError(422, "roles must be a non-empty list")

    cleaned = [str(n).strip() for n in role_names if str(n).strip()]
    if not cleaned:
        raise AcademicError(422, "roles must be a non-empty list")

    # Clear existing school web roles for this user.
    existing = (
        db.query(ModelHasRole)
        .join(Role, Role.id == ModelHasRole.role_id)
        .filter(
            ModelHasRole.model_id == user_id,
            ModelHasRole.model_type == USER_MODEL,
            Role.school_id == school_id,
            Role.guard_name == "web",
        )
        .all()
    )
    for link in existing:
        db.delete(link)
    db.flush()

    for name in cleaned:
        role = _ensure_school_role(db, school_id, name)
        _assign_user_role(db, user_id, role)
    _commit(db)
    return get_staff_user_roles(db, school_id, user_id)


def bulk_import_staff(db: Session, school_id: int, rows: list[dict]) -> dict:
    """All-or-nothing non-teaching staff create (single commit)."""
    from app.models.tables import Staff
    from app.services.v1.school_academics import (
        _assert_unique_school_email,
        _assign_user_role,
        _ensure_school_role,
    )
    from app.services.v1.school_staff import STAFF_ROLE_NAME, _parse_employment_body, _require_password
    from app.services.v1.school_teachers import _assert_unique_employee_id

    if not rows:
        raise AcademicError(422, "rows must be a non-empty list")
    if len(rows) > 500:
        raise AcademicError(422, "At most 500 staff rows per import")

    created: list[dict] = []
    try:
        for idx, raw in enumerate(rows):
            body = sanitize_body(dict(raw))
            for field in ("first_name", "last_name", "email"):
                if field not in body or not str(body.get(field) or "").strip():
                    raise AcademicError(422, f"row {idx}: {field} is required")
            password = _require_password(body)
            email = str(body["email"]).strip().lower()
            _assert_unique_school_email(db, school_id, email)
            emp = _parse_employment_body(body, school_id=school_id, db=db)
            _assert_unique_employee_id(db, school_id, emp["employee_id"])

            user = User(
                first_name=str(body["first_name"]).strip(),
                last_name=str(body["last_name"]).strip(),
                email=email,
                mobile=(str(body["mobile"]).strip()[:255] if body.get("mobile") else None),
                password=hash_password(password),
                status=1,
                school_id=school_id,
                created_at=_now(),
                updated_at=_now(),
            )
            db.add(user)
            db.flush()
            staff = Staff(
                user_id=user.id,
                school_id=school_id,
                qualification=emp["qualification"],
                salary=emp["salary"],
                employee_id=emp["employee_id"],
                joining_date=emp["joining_date"],
                employment_status=emp["employment_status"],
                department=emp["department"],
                designation=emp["designation"],
                created_at=_now(),
                updated_at=_now(),
            )
            db.add(staff)
            role = _ensure_school_role(db, school_id, STAFF_ROLE_NAME)
            _assign_user_role(db, user.id, role)
            created.append({"row": idx, "user_id": user.id, "staff_id": staff.id, "email": email})
        _commit(db)
    except AcademicError:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise AcademicError(422, f"Staff import failed: {exc}") from exc

    return {"created": len(created), "items": created}
