"""Student attendance: filtered register, corrections and class/date locks."""

from __future__ import annotations

import logging
from datetime import date

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.models.tables import (
    Attendance,
    AttendanceEvent,
    AttendanceLock,
    ClassSection,
    SessionYear,
    Student,
    TeacherAssignment,
    User,
)
from app.services.v1 import audit_service
from app.services.v1.school_academics import (
    AcademicError,
    _commit,
    _envelope,
    _now,
    _owned,
    _page,
    _same_school,
    _user_name,
    parse_attendance_type,
)

logger = logging.getLogger(__name__)

STATUS_NAMES = {0: "absent", 1: "present", 2: "late"}
LOCKED_DETAIL = "Attendance for this section and date is locked. Unlock it before making changes."


def _item(row: Attendance, student: Student | None, user: User | None) -> dict:
    return {
        "id": row.id,
        "name": row.date.isoformat(),
        "student_id": row.student_id,
        "student_name": _user_name(user),
        "admission_no": student.admission_no if student is not None else None,
        "roll_number": student.roll_number if student is not None else None,
        "class_section_id": row.class_section_id,
        "session_year_id": row.session_year_id,
        "type": row.type,
        "status": STATUS_NAMES.get(row.type),
        "date": row.date.isoformat(),
        "remark": row.remark,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def list_attendances(
    db: Session,
    school_id: int,
    page: int,
    page_size: int,
    *,
    class_section_id: int | None = None,
    class_id: int | None = None,
    session_year_id: int | None = None,
    student_id: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict:
    if from_date and to_date and from_date > to_date:
        raise AcademicError(422, "from_date must be on or before to_date")
    page, page_size = _page(page, page_size)
    query = db.query(Attendance).filter(Attendance.school_id == school_id)
    for column, value in (
        (Attendance.class_section_id, class_section_id),
        (Attendance.session_year_id, session_year_id),
        (Attendance.student_id, student_id),
    ):
        if value is not None:
            query = query.filter(column == value)
    if class_id is not None:
        sections = db.query(ClassSection.id).filter(
            ClassSection.school_id == school_id, ClassSection.class_id == class_id
        )
        query = query.filter(Attendance.class_section_id.in_(sections))
    if from_date is not None:
        query = query.filter(Attendance.date >= from_date)
    if to_date is not None:
        query = query.filter(Attendance.date <= to_date)
    total = query.count()
    rows = (
        query.order_by(Attendance.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    )
    people = {
        student.id: (student, user)
        for student, user in db.query(Student, User)
        .join(User, User.id == Student.user_id)
        .filter(Student.school_id == school_id, Student.id.in_({row.student_id for row in rows}))
    }
    return _envelope(
        [_item(row, *people.get(row.student_id, (None, None))) for row in rows],
        total,
        page,
        page_size,
    )


# --- Locks ---


def assert_not_locked(db: Session, school_id: int, class_section_id: int, day: date) -> None:
    """409 when this section's register for the day is locked."""
    section = db.get(ClassSection, class_section_id)
    whole_branch = and_(
        AttendanceLock.class_section_id.is_(None),
        AttendanceLock.branch_id == getattr(section, "branch_id", None),
    )
    locked = (
        db.query(AttendanceLock.id)
        .filter(
            AttendanceLock.school_id == school_id,
            AttendanceLock.attendance_date == day,
            AttendanceLock.unlocked_at.is_(None),
            or_(AttendanceLock.class_section_id == class_section_id, whole_branch),
        )
        .first()
    )
    if locked is not None:
        raise AcademicError(409, LOCKED_DETAIL)


def _lock_item(row: AttendanceLock) -> dict:
    return {
        "id": row.id,
        "class_section_id": row.class_section_id,
        "session_year_id": row.session_year_id,
        "date": row.attendance_date.isoformat(),
        "reason": row.reason or None,
        "locked": row.unlocked_at is None,
        "locked_at": row.created_at.isoformat() if row.created_at else None,
        "unlocked_at": row.unlocked_at.isoformat() if row.unlocked_at else None,
    }


def list_locks(
    db: Session,
    school_id: int,
    page: int,
    page_size: int,
    *,
    class_section_id: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict:
    """Active locks, newest date first."""
    page, page_size = _page(page, page_size)
    query = db.query(AttendanceLock).filter(
        AttendanceLock.school_id == school_id, AttendanceLock.unlocked_at.is_(None)
    )
    if class_section_id is not None:
        query = query.filter(AttendanceLock.class_section_id == class_section_id)
    if from_date is not None:
        query = query.filter(AttendanceLock.attendance_date >= from_date)
    if to_date is not None:
        query = query.filter(AttendanceLock.attendance_date <= to_date)
    total = query.count()
    rows = (
        query.order_by(AttendanceLock.attendance_date.desc(), AttendanceLock.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return _envelope([_lock_item(row) for row in rows], total, page, page_size)


def lock(db: Session, school_id: int, body: dict, *, actor) -> dict:
    """Lock one class section's register for one day. Locking it again changes nothing."""
    section = _same_school(
        db, ClassSection, int(body["class_section_id"]), school_id, "Class section"
    )
    session_year_id = body.get("session_year_id")
    if session_year_id is None:
        session_year_id = (
            db.query(SessionYear.id)
            .filter(
                SessionYear.school_id == school_id,
                SessionYear.deleted_at.is_(None),
                SessionYear.default == 1,
            )
            .scalar()
        )
        if session_year_id is None:
            raise AcademicError(422, "session_year_id is required: the school has no active session")
    else:
        _same_school(db, SessionYear, int(session_year_id), school_id, "Session year")
    day = body["date"]
    current = (
        db.query(AttendanceLock)
        .filter(
            AttendanceLock.school_id == school_id,
            AttendanceLock.class_section_id == section.id,
            AttendanceLock.attendance_date == day,
            AttendanceLock.unlocked_at.is_(None),
        )
        .first()
    )
    if current is not None:
        return _lock_item(current)
    now = _now()
    row = AttendanceLock(
        school_id=school_id,
        branch_id=section.branch_id,
        session_year_id=int(session_year_id),
        attendance_date=day,
        class_section_id=section.id,
        locked_by=str(actor.id),
        reason=(body.get("reason") or "").strip()[:512],
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    _audit(db, actor, school_id, "attendance.lock", section.id, {"date": day.isoformat()})
    _commit(db)
    db.refresh(row)
    return _lock_item(row)


def unlock(db: Session, school_id: int, lock_id: int, *, actor) -> dict:
    row = _owned(db, AttendanceLock, lock_id, school_id)
    if row.unlocked_at is None:
        now = _now()
        row.unlocked_at = now
        row.unlocked_by = str(actor.id)
        row.updated_at = now
        _audit(
            db,
            actor,
            school_id,
            "attendance.unlock",
            row.class_section_id,
            {"date": row.attendance_date.isoformat()},
        )
        _commit(db)
    return _lock_item(row)


def _audit(db: Session, actor, school_id: int, action: str, entity_id, metadata: dict) -> None:
    audit_service.record_audit(
        db,
        actor=actor,
        action=action,
        entity_type="attendance",
        entity_id=entity_id,
        school_id=school_id,
        metadata=metadata,
        commit=False,
    )


# --- Corrections and absence notices ---


def correct_attendance(db: Session, school_id: int, row_id: int, body: dict, *, actor) -> dict:
    """Change the status or remark of a saved record. Student, class and date stay as marked."""
    if set(body) - {"type", "remark"}:
        raise AcademicError(422, "Only type and remark can be corrected")
    if not body:
        raise AcademicError(422, "Send type and/or remark")
    row = _owned(db, Attendance, row_id, school_id)
    assert_not_locked(db, school_id, row.class_section_id, row.date)
    before = {"type": row.type, "remark": row.remark}
    if "type" in body:
        if body["type"] is None or str(body["type"]).strip() == "":
            raise AcademicError(422, "Attendance type must be 1 present, 0 absent, or 2 late")
        row.type = parse_attendance_type(body["type"])
    if "remark" in body:
        row.remark = (body["remark"] or "")[:512]
    after = {"type": row.type, "remark": row.remark}
    if after != before:
        row.updated_at = _now()
        _audit(
            db,
            actor,
            school_id,
            "attendance.correct",
            row.id,
            {
                "student_id": row.student_id,
                "date": row.date.isoformat(),
                "before": before,
                "after": after,
            },
        )
        _commit(db)
        if row.type == 0 and before["type"] != 0:
            notify_absence(db, row)
    student = db.get(Student, row.student_id)
    return _item(row, student, db.get(User, student.user_id) if student is not None else None)


def notify_absence(db: Session, row: Attendance) -> None:
    """Record the absence event and tell the guardians. Never fails the saved attendance."""
    attendance_id = row.id
    try:
        from app.services.v1 import notification_delivery as notif

        db.add(
            AttendanceEvent(
                school_id=row.school_id,
                branch_id=row.branch_id,
                attendance_id=row.id,
                student_id=row.student_id,
                session_year_id=row.session_year_id,
                attendance_date=row.date,
                event_type="absence",
                status_type=0,
                metadata_json=None,
                created_at=_now(),
                processed_at=None,
            )
        )
        _commit(db)
        notif.enqueue_student_absence(
            db,
            row.school_id,
            attendance_id=row.id,
            student_id=row.student_id,
            attendance_date=row.date,
        )
    except Exception:
        db.rollback()
        logger.exception("absence_notification_enqueue_failed attendance_id=%s", attendance_id)


def teacher_may_mark(db: Session, school_id: int, user_id: int, class_section_id: int) -> bool:
    """A teacher marks the sections they are assigned to; an assignment without a section covers all."""
    return (
        db.query(TeacherAssignment.id)
        .filter(
            TeacherAssignment.school_id == school_id,
            TeacherAssignment.teacher_user_id == user_id,
            TeacherAssignment.deleted_at.is_(None),
            or_(
                TeacherAssignment.class_section_id.is_(None),
                TeacherAssignment.class_section_id == class_section_id,
            ),
        )
        .first()
        is not None
    )
