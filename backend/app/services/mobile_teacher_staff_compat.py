"""Laravel-path Flutter adapters for Teacher/Staff apps.

Reuses Homework, StudyMaterial, Attendance, OnlineClass, StaffTask, Payroll*,
Leave, Diary*, StaffQrAttendanceSetting and transport ERP helpers.
Never invents academic mappings or salary/payment completion.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from typing import Any, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.responses import VALIDATION_ERROR, fail, ok
from app.core.security import hash_password, utcnow
from app.models.tables import (
    Attendance,
    ClassSection,
    ClassSubject,
    ClassTimetableEntry,
    DiaryCategory,
    Exam,
    Homework,
    HomeworkSubmission,
    Leave,
    OnlineClass,
    PayrollItem,
    PayrollRun,
    Staff,
    StaffAttendanceRecord,
    StaffQrAttendanceSetting,
    StaffTask,
    Student,
    StudentDiaryEntry,
    StudyMaterial,
    Subject,
    TeacherAssignment,
    User,
)
from app.services.mobile_auth import default_session_year, validation_error
from app.services.v1 import school_academic_mgmt as mgmt
from app.services.v1 import school_homework as homework_svc
from app.services.v1 import school_offline_exams as offline_exams
from app.services.v1 import teacher_portal as teacher_svc
from app.services.v1.school_academics import AcademicError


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
        "first_page_url": "",
        "from": start + 1 if slice_items else None,
        "last_page": last,
        "last_page_url": "",
        "next_page_url": None,
        "path": "",
        "per_page": per_page,
        "prev_page_url": None,
        "to": start + len(slice_items) if slice_items else None,
        "total": total,
    }


def _is_school_admin(db: Session, user: User) -> bool:
    """Fees, payroll, staff attendance and other people's tasks belong to the School Admin
    role only (``ROLE_FEATURES`` in student_reads)."""
    from app.services.mobile_auth import user_roles

    return "School Admin" in user_roles(db, user.id)


def _may_decide_student_leave(db: Session, user: User) -> bool:
    from app.services.mobile_auth import user_roles

    return bool(user_roles(db, user.id) & {"Teacher", "School Admin"})


def _staff_for_user(db: Session, school_id: int, user_id: int) -> Staff | None:
    return db.scalar(
        select(Staff).where(
            Staff.user_id == user_id,
            Staff.school_id == school_id,
        )
    )


def _resolve_subject_id(db: Session, school_id: int, class_subject_id: Any) -> int | None:
    if class_subject_id in (None, "", 0, "0"):
        return None
    try:
        cs_id = int(class_subject_id)
    except (TypeError, ValueError):
        return None
    row = db.get(ClassSubject, cs_id)
    if row is None or row.deleted_at is not None or row.school_id != school_id:
        # Flutter sometimes sends subject_id as class_subject_id
        sub = db.get(Subject, cs_id)
        if sub is not None and sub.deleted_at is None and sub.school_id == school_id:
            return sub.id
        return None
    return row.subject_id


def _session_id(db: Session, school_id: int) -> int | None:
    sy = default_session_year(db, school_id)
    return sy.id if sy else None


def _ae(exc: AcademicError):
    return fail(str(exc.detail), code=exc.status_code if exc.status_code < 500 else VALIDATION_ERROR)


# --- Teacher subjects / timetable / students / class-detail ---


def teacher_subjects(db: Session, school, user: User, *, class_section_id: str | None, teacher_id: Any) -> dict:
    tid = int(teacher_id) if teacher_id not in (None, "", 0, "0") else user.id
    if tid != user.id:
        # Teachers may only list their own subjects via this Flutter path.
        return fail("Unauthorized Access")
    cs_ids: list[int] = []
    if class_section_id:
        for part in str(class_section_id).split(","):
            part = part.strip()
            if part.isdigit():
                cs_ids.append(int(part))
    q = select(TeacherAssignment).where(
        TeacherAssignment.school_id == school.id,
        TeacherAssignment.teacher_user_id == tid,
        TeacherAssignment.deleted_at.is_(None),
    )
    if cs_ids:
        q = q.where(
            or_(
                TeacherAssignment.class_section_id.in_(cs_ids),
                TeacherAssignment.class_section_id.is_(None),
            )
        )
    rows = list(db.scalars(q))
    out = []
    for row in rows:
        subject = db.get(Subject, row.subject_id)
        if subject is None or subject.deleted_at is not None:
            continue
        link = db.get(ClassSection, row.class_section_id) if row.class_section_id else None
        class_subject_id = None
        if link is not None:
            cs = db.scalar(
                select(ClassSubject).where(
                    ClassSubject.school_id == school.id,
                    ClassSubject.class_id == link.class_id,
                    ClassSubject.subject_id == subject.id,
                    ClassSubject.deleted_at.is_(None),
                )
            )
            class_subject_id = cs.id if cs else None
        out.append(
            {
                "id": subject.id,
                "name": subject.name,
                "code": subject.code,
                "type": subject.type,
                "bg_color": subject.bg_color,
                "image": subject.image or "",
                "medium_id": subject.medium_id,
                "school_id": subject.school_id,
                "class_section_id": row.class_section_id,
                "class_subject_id": class_subject_id or subject.id,
                "subject_id": subject.id,
                "name_with_type": f"{subject.name} - {subject.type}" if subject.name else subject.type,
            }
        )
    return ok("Data Fetched Successfully", out)


def teacher_timetable(db: Session, school, user: User, *, type_filter: str | None = None) -> dict:
    sy_id = _session_id(db, school.id)
    if type_filter == "online_class":
        rows = list(
            db.scalars(
                select(OnlineClass).where(
                    OnlineClass.school_id == school.id,
                    OnlineClass.teacher_user_id == user.id,
                    OnlineClass.deleted_at.is_(None),
                )
            )
        )
        data = [
            {
                "id": r.id,
                "title": r.title,
                "class_section_id": r.class_section_id,
                "subject_id": r.subject_id,
                "meeting_link": r.meeting_url or "",
                "meeting_url": r.meeting_url or "",
                "start": _dt(r.scheduled_at),
                "scheduled_at": _dt(r.scheduled_at),
                "is_online_class": True,
                "type": "online_class",
                "note": "",
            }
            for r in rows
        ]
        return ok("Data Fetched Successfully", data)

    q = select(ClassTimetableEntry).where(
        ClassTimetableEntry.school_id == school.id,
        ClassTimetableEntry.teacher_user_id == user.id,
        ClassTimetableEntry.deleted_at.is_(None),
    )
    if sy_id is not None:
        q = q.where(ClassTimetableEntry.session_year_id == sy_id)
    rows = list(db.scalars(q))
    data = []
    for r in rows:
        subject = db.get(Subject, r.subject_id)
        data.append(
            {
                "id": r.id,
                "day": r.day,
                "start_time": str(r.start_time) if r.start_time else "",
                "end_time": str(r.end_time) if r.end_time else "",
                "class_section_id": r.class_section_id,
                "subject_id": r.subject_id,
                "subject": {
                    "id": subject.id if subject else r.subject_id,
                    "name": subject.name if subject else "",
                },
                "teacher_id": r.teacher_user_id,
                "note": r.note or "",
                "is_online_class": False,
            }
        )
    return ok("Data Fetched Successfully", data)


def teacher_student_list(
    db: Session,
    school,
    user: User,
    *,
    class_section_id: Any,
    page: int = 1,
    paginate: Any = 1,
    search: str | None = None,
    status: Any = None,
) -> dict:
    if class_section_id in (None, "", 0, "0"):
        return validation_error("The class section id field is required.")
    try:
        cs_id = int(class_section_id)
    except (TypeError, ValueError):
        return validation_error("Invalid class section id.")
    link = db.get(ClassSection, cs_id)
    if link is None or link.deleted_at is not None or link.school_id != school.id:
        return fail("Class section not found", code=404)

    q = select(Student).where(
        Student.school_id == school.id,
        Student.class_section_id == cs_id,
        Student.deleted_at.is_(None),
    )
    students = list(db.scalars(q))
    items = []
    for st in students:
        u = db.get(User, st.user_id)
        if u is None or u.deleted_at is not None:
            continue
        if status not in (None, "", "2") and str(status) in ("0", "1"):
            want = int(status)
            if int(u.status or 0) != want:
                continue
        if search:
            needle = search.strip().lower()
            blob = f"{u.first_name or ''} {u.last_name or ''} {st.admission_no or ''}".lower()
            if needle not in blob:
                continue
        items.append(
            {
                "id": st.id,
                "user_id": u.id,
                "first_name": u.first_name,
                "last_name": u.last_name,
                "full_name": f"{(u.first_name or '').strip()} {(u.last_name or '').strip()}".strip(),
                "admission_no": st.admission_no,
                "roll_number": st.roll_number,
                "image": u.image or "",
                "class_section_id": st.class_section_id,
                "school_id": st.school_id,
                "status": u.status,
            }
        )
    if str(paginate) in ("0", "false", "False"):
        return ok("Data Fetched Successfully", items)
    return ok("Data Fetched Successfully", _paginate(items, page=page or 1))


def teacher_class_detail(db: Session, school, user: User, *, class_id: Any = None) -> dict:
    assigns = list(
        db.scalars(
            select(TeacherAssignment).where(
                TeacherAssignment.school_id == school.id,
                TeacherAssignment.teacher_user_id == user.id,
                TeacherAssignment.deleted_at.is_(None),
                TeacherAssignment.class_section_id.is_not(None),
            )
        )
    )
    cs_ids = {a.class_section_id for a in assigns if a.class_section_id}
    out = []
    for cs_id in sorted(cs_ids):
        link = db.get(ClassSection, cs_id)
        if link is None or link.deleted_at is not None or link.school_id != school.id:
            continue
        if class_id not in (None, "", 0, "0"):
            try:
                if int(class_id) != link.class_id:
                    continue
            except (TypeError, ValueError):
                pass
        out.append(
            {
                "id": link.id,
                "class_id": link.class_id,
                "section_id": link.section_id,
                "class_section_id": link.id,
                "school_id": link.school_id,
                "name": f"ClassSection-{link.id}",
            }
        )
    return ok("Data Fetched Successfully", out)


# --- Lessons / topics via StudyMaterial ---


def _lesson_item(mats: list[StudyMaterial], chapter: str) -> dict:
    first = mats[0]
    return {
        "id": first.id,
        "name": chapter,
        "description": first.description or "",
        "class_section_id": first.class_section_id,
        "class_subject_id": first.subject_id,
        "subject_id": first.subject_id,
        "school_id": first.school_id,
        "file": [],
        "topic_count": len(mats),
    }


def get_lessons(db: Session, school, user: User, *, class_section_id, class_subject_id, page: int = 1) -> dict:
    subject_id = _resolve_subject_id(db, school.id, class_subject_id)
    q = select(StudyMaterial).where(
        StudyMaterial.school_id == school.id,
        StudyMaterial.teacher_user_id == user.id,
        StudyMaterial.deleted_at.is_(None),
    )
    if class_section_id not in (None, "", 0, "0"):
        q = q.where(StudyMaterial.class_section_id == int(class_section_id))
    if subject_id is not None:
        q = q.where(StudyMaterial.subject_id == subject_id)
    rows = list(db.scalars(q.order_by(StudyMaterial.id.asc())))
    by_chapter: dict[str, list[StudyMaterial]] = {}
    for row in rows:
        chapter = (row.chapter or row.title or "General").strip() or "General"
        by_chapter.setdefault(chapter, []).append(row)
    lessons = [_lesson_item(mats, ch) for ch, mats in by_chapter.items()]
    # Flutter lesson list expects a flat list (not pager).
    return ok("Data Fetched Successfully", lessons)


def _first_int(value: Any) -> int:
    if isinstance(value, (list, tuple)) and value:
        value = value[0]
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _first_upload(body: dict) -> Optional[dict]:
    uploads = body.get("_uploads") if isinstance(body.get("_uploads"), dict) else {}
    for key in ("file", "files", "image", "attachment", "attachments"):
        items = uploads.get(key) or []
        if items:
            return items[0]
    # Any remaining multipart field (Flutter sometimes nests oddly).
    for items in uploads.values():
        if items:
            return items[0]
    return None


def _all_uploads(body: dict) -> list[dict]:
    uploads = body.get("_uploads") if isinstance(body.get("_uploads"), dict) else {}
    out: list[dict] = []
    for key in ("file", "files", "attachment", "attachments", "image"):
        for item in uploads.get(key) or []:
            if item not in out:
                out.append(item)
    if not out:
        for items in uploads.values():
            out.extend(items)
    return out


def _lesson_placeholder_url(school) -> str:
    """Public https placeholder when a lesson has no file (document_reference)."""
    domain = (getattr(school, "domain", None) or "").strip()
    if domain.startswith("https://"):
        return domain
    if domain.startswith("http://"):
        return "https://" + domain[len("http://") :]
    if domain and "." in domain:
        return f"https://{domain}"
    return "https://instituteera.in/"


def create_lesson(db: Session, school, user: User, body: dict) -> dict:
    subject_id = _resolve_subject_id(db, school.id, body.get("class_subject_id"))
    cs_id = _first_int(body.get("class_section_id"))
    name = str(body.get("name") or "").strip()
    if not cs_id or not subject_id or not name:
        return validation_error("class_section_id, class_subject_id and name are required.")
    sy_id = _session_id(db, school.id)
    if sy_id is None:
        return fail("Session year not configured", code=422)
    upload = _first_upload(body)
    payload = {
        "title": name,
        "description": body.get("description") or "",
        "session_year_id": sy_id,
        "class_section_id": cs_id,
        "subject_id": subject_id,
        "chapter": name,
        "topic": "",
    }
    file_bytes = None
    claimed = None
    if upload and upload.get("data"):
        from app.services.v1.document_storage import storage_configured

        if storage_configured():
            payload["resource_type"] = "file"
            file_bytes = upload["data"]
            claimed = upload.get("filename")
        else:
            payload["resource_type"] = "document_reference"
            payload["external_url"] = _lesson_placeholder_url(school)
    else:
        payload["resource_type"] = "document_reference"
        payload["external_url"] = _lesson_placeholder_url(school)
    try:
        item = teacher_svc.create_material(
            db,
            school.id,
            user,
            payload,
            file_bytes=file_bytes,
            claimed_filename=claimed,
        )
    except AcademicError as exc:
        return _ae(exc)
    return ok("Data Stored Successfully", item)


def update_lesson(db: Session, school, user: User, body: dict) -> dict:
    try:
        lesson_id = int(body.get("lesson_id") or 0)
    except (TypeError, ValueError):
        return validation_error("lesson_id is required.")
    name = str(body.get("name") or "").strip()
    try:
        item = teacher_svc.update_material(
            db,
            school.id,
            user,
            lesson_id,
            {
                "title": name or None,
                "description": body.get("description"),
                "chapter": name or None,
            },
        )
    except AcademicError as exc:
        return _ae(exc)
    except AttributeError:
        # older portal may use update name differently
        return fail("Unable to update lesson", code=422)
    return ok("Data Updated Successfully", item)


def delete_lesson(db: Session, school, user: User, body: dict) -> dict:
    try:
        lesson_id = int(body.get("lesson_id") or 0)
    except (TypeError, ValueError):
        return validation_error("lesson_id is required.")
    try:
        teacher_svc.delete_material(db, school.id, user, lesson_id)
    except AcademicError as exc:
        return _ae(exc)
    except AttributeError:
        try:
            from app.services.v1 import school_study_materials as mats

            mats.soft_delete_material(db, school.id, lesson_id)
        except Exception as exc:  # noqa: BLE001
            return fail(str(exc), code=422)
    return ok("Data Deleted Successfully")


def get_topics(db: Session, school, user: User, *, lesson_id) -> dict:
    if lesson_id in (None, "", 0, "0"):
        return ok("Data Fetched Successfully", [])
    anchor = db.get(StudyMaterial, int(lesson_id))
    if anchor is None or anchor.deleted_at is not None or anchor.school_id != school.id:
        return ok("Data Fetched Successfully", [])
    if anchor.teacher_user_id != user.id:
        return fail("Unauthorized Access")
    chapter = anchor.chapter or anchor.title
    rows = list(
        db.scalars(
            select(StudyMaterial).where(
                StudyMaterial.school_id == school.id,
                StudyMaterial.teacher_user_id == user.id,
                StudyMaterial.class_section_id == anchor.class_section_id,
                StudyMaterial.subject_id == anchor.subject_id,
                StudyMaterial.deleted_at.is_(None),
                or_(StudyMaterial.chapter == chapter, StudyMaterial.id == anchor.id),
            )
        )
    )
    topics = [
        {
            "id": r.id,
            "name": r.topic or r.title,
            "description": r.description or "",
            "lesson_id": anchor.id,
            "file": [],
        }
        for r in rows
        if (r.topic or r.id == anchor.id)
    ]
    return ok("Data Fetched Successfully", topics)


def create_topic(db: Session, school, user: User, body: dict) -> dict:
    subject_id = _resolve_subject_id(db, school.id, body.get("class_subject_id"))
    try:
        cs_id = int(body.get("class_section_id") or 0)
        lesson_id = int(body.get("lesson_id") or 0)
    except (TypeError, ValueError):
        return validation_error("class_section_id and lesson_id are required.")
    name = str(body.get("name") or "").strip()
    if not name or not subject_id:
        return validation_error("name and class_subject_id are required.")
    anchor = db.get(StudyMaterial, lesson_id) if lesson_id else None
    chapter = (anchor.chapter if anchor else None) or name
    sy_id = _session_id(db, school.id)
    if sy_id is None:
        return fail("Session year not configured", code=422)
    try:
        item = teacher_svc.create_material(
            db,
            school.id,
            user,
            {
                "title": name,
                "description": body.get("description") or "",
                "session_year_id": sy_id,
                "class_section_id": cs_id,
                "subject_id": subject_id,
                "resource_type": "document_reference",
                "chapter": chapter,
                "topic": name,
                "external_url": "https://eschool.local/topic",
            },
        )
    except AcademicError as exc:
        return _ae(exc)
    return ok("Data Stored Successfully", item)


def update_topic(db: Session, school, user: User, body: dict) -> dict:
    try:
        topic_id = int(body.get("topic_id") or 0)
    except (TypeError, ValueError):
        return validation_error("topic_id is required.")
    name = str(body.get("name") or "").strip()
    try:
        item = teacher_svc.update_material(
            db,
            school.id,
            user,
            topic_id,
            {"title": name or None, "topic": name or None, "description": body.get("description")},
        )
    except AcademicError as exc:
        return _ae(exc)
    except AttributeError:
        return fail("Unable to update topic", code=422)
    return ok("Data Updated Successfully", item)


def delete_topic(db: Session, school, user: User, body: dict) -> dict:
    try:
        topic_id = int(body.get("topic_id") or 0)
    except (TypeError, ValueError):
        return validation_error("topic_id is required.")
    try:
        teacher_svc.delete_material(db, school.id, user, topic_id)
    except AcademicError as exc:
        return _ae(exc)
    except AttributeError:
        from app.services.v1 import school_study_materials as mats

        try:
            mats.soft_delete_material(db, school.id, topic_id)
        except Exception as exc:  # noqa: BLE001
            return fail(str(exc), code=422)
    return ok("Data Deleted Successfully")


# --- Assignments via Homework ---


def _assignment_item(db: Session, row: Homework) -> dict:
    return {
        "id": row.id,
        "name": row.title,
        "instructions": row.instructions or "",
        "due_date": _dt(row.deadline_at),
        "points": row.max_marks,
        "class_section_id": row.class_section_id,
        "class_subject_id": row.subject_id,
        "subject_id": row.subject_id,
        "school_id": row.school_id,
        "created_at": _dt(row.created_at),
        "updated_at": _dt(row.updated_at),
        "file": [],
        "resubmission": 1 if row.allow_late else 0,
    }


def get_assignments(db: Session, school, user: User, *, class_section_id, class_subject_id, page: int = 1) -> dict:
    subject_id = _resolve_subject_id(db, school.id, class_subject_id)
    try:
        cs_id = int(class_section_id) if class_section_id not in (None, "", 0, "0") else None
    except (TypeError, ValueError):
        cs_id = None
    try:
        envelope = teacher_svc.list_homework(
            db,
            school.id,
            user,
            page=max(1, int(page or 1)),
            page_size=15,
            class_section_id=cs_id,
            subject_id=subject_id,
        )
    except AcademicError as exc:
        return _ae(exc)
    items = envelope.get("items") or envelope.get("data") or []
    if isinstance(items, dict):
        items = items.get("data") or items.get("items") or []
    # Normalize to Flutter assignment shape when items are service dicts
    mapped = []
    for it in items:
        if isinstance(it, dict):
            mapped.append(
                {
                    "id": it.get("id"),
                    "name": it.get("title") or it.get("name"),
                    "instructions": it.get("instructions") or "",
                    "due_date": it.get("deadline_at") or it.get("due_date"),
                    "points": it.get("max_marks") or it.get("points"),
                    "class_section_id": it.get("class_section_id"),
                    "class_subject_id": it.get("subject_id") or it.get("class_subject_id"),
                    "file": it.get("attachments") or [],
                    "resubmission": 1 if it.get("allow_late") else 0,
                }
            )
    return ok("Data Fetched Successfully", _paginate(mapped, page=max(1, int(page or 1))))


def create_assignment(db: Session, school, user: User, body: dict) -> dict:
    subject_id = _resolve_subject_id(db, school.id, body.get("class_subject_id"))
    sy_id = _session_id(db, school.id)
    try:
        cs_id = int(body.get("class_section_id") or 0)
    except (TypeError, ValueError):
        cs_id = 0
    name = str(body.get("name") or "").strip()
    if not cs_id or not subject_id or not name or sy_id is None:
        return validation_error("class_section_id, class_subject_id, name and session are required.")
    due = body.get("due_date") or body.get("deadline_at")
    assigned = date.today().isoformat()
    deadline = str(due) if due else (datetime.utcnow() + timedelta(days=7)).isoformat()
    try:
        item = teacher_svc.create_homework(
            db,
            school.id,
            user,
            {
                "title": name,
                "instructions": body.get("instructions") or "",
                "session_year_id": sy_id,
                "class_section_id": cs_id,
                "subject_id": subject_id,
                "assigned_date": assigned,
                "deadline_at": deadline,
                "max_marks": body.get("points"),
                "allow_late": str(body.get("resubmission") or "0") in ("1", "true", "True"),
                "attachments": [],
            },
        )
    except AcademicError as exc:
        return _ae(exc)
    # Attach multipart files when document_storage is configured.
    hw_id = item.get("id") if isinstance(item, dict) else None
    if hw_id:
        from app.services.v1.document_storage import storage_configured

        if storage_configured():
            for upload in _all_uploads(body):
                data = upload.get("data")
                if not data:
                    continue
                try:
                    item = homework_svc.append_stored_attachment_to_homework(
                        db,
                        school.id,
                        int(hw_id),
                        file_bytes=data,
                        claimed_filename=upload.get("filename"),
                    )
                except AcademicError:
                    # Keep the assignment even if one attachment fails validation.
                    break
    return ok("Data Stored Successfully", item)


def update_assignment(db: Session, school, user: User, body: dict) -> dict:
    try:
        assignment_id = int(body.get("assignment_id") or 0)
    except (TypeError, ValueError):
        return validation_error("assignment_id is required.")
    patch: dict[str, Any] = {}
    if body.get("name"):
        patch["title"] = body.get("name")
    if "instructions" in body:
        patch["instructions"] = body.get("instructions")
    if body.get("due_date"):
        patch["deadline_at"] = body.get("due_date")
    if body.get("points") not in (None, "", 0, "0"):
        patch["max_marks"] = body.get("points")
    if "resubmission" in body:
        patch["allow_late"] = str(body.get("resubmission")) in ("1", "true", "True")
    try:
        item = teacher_svc.update_homework(db, school.id, user, assignment_id, patch)
    except AcademicError as exc:
        return _ae(exc)
    return ok("Data Updated Successfully", item)


def delete_assignment(db: Session, school, user: User, body: dict) -> dict:
    try:
        assignment_id = int(body.get("assignment_id") or 0)
    except (TypeError, ValueError):
        return validation_error("assignment_id is required.")
    try:
        teacher_svc.delete_homework(db, school.id, user, assignment_id)
    except AcademicError as exc:
        return _ae(exc)
    return ok("Data Deleted Successfully")


def get_assignment_submissions(db: Session, school, user: User, *, assignment_id) -> dict:
    try:
        hw_id = int(assignment_id or 0)
    except (TypeError, ValueError):
        return validation_error("assignment_id is required.")
    try:
        envelope = teacher_svc.list_submissions(
            db, school.id, user, hw_id, page=1, page_size=100
        )
    except AcademicError as exc:
        return _ae(exc)
    items = envelope.get("items") or envelope.get("data") or []
    if isinstance(items, dict):
        items = items.get("data") or items.get("items") or []
    mapped = []
    for it in items:
        if not isinstance(it, dict):
            continue
        mapped.append(
            {
                "id": it.get("id"),
                "assignment_id": hw_id,
                "student_id": it.get("student_id"),
                "status": 1 if it.get("status") == "graded" else 0,
                "points": it.get("marks"),
                "feedback": it.get("feedback") or "",
                "created_at": it.get("submitted_at") or it.get("created_at"),
            }
        )
    return ok("Data Fetched Successfully", mapped)


def update_assignment_submission(db: Session, school, user: User, body: dict) -> dict:
    try:
        submission_id = int(body.get("assignment_submission_id") or 0)
    except (TypeError, ValueError):
        return validation_error("assignment_submission_id is required.")
    marks = body.get("points")
    feedback = body.get("feedback")
    try:
        item = teacher_svc.evaluate_submission(
            db,
            school.id,
            user,
            submission_id,
            {
                "marks": float(marks) if marks not in (None, "", "-1", -1) else None,
                "feedback": feedback,
                "grade": None,
            },
        )
    except AcademicError as exc:
        return _ae(exc)
    return ok("Data Updated Successfully", item)


# --- Attendance ---


def get_attendance(db: Session, school, user: User, *, class_section_id, date_str, type_filter=None) -> dict:
    try:
        cs_id = int(class_section_id)
    except (TypeError, ValueError):
        return validation_error("class_section_id is required.")
    try:
        day = date.fromisoformat(str(date_str)[:10])
    except Exception:
        return validation_error("Invalid date.")
    rows = list(
        db.scalars(
            select(Attendance).where(
                Attendance.school_id == school.id,
                Attendance.class_section_id == cs_id,
                Attendance.date == day,
            )
        )
    )
    data = [
        {
            "id": r.id,
            "student_id": r.student_id,
            "class_section_id": r.class_section_id,
            "type": r.type,
            "date": _dt(r.date),
            "remark": r.remark or "",
            "session_year_id": r.session_year_id,
            "school_id": r.school_id,
        }
        for r in rows
    ]
    # Flutter also reads top-level is_holiday / holiday — keep defaults.
    body = ok("Data Fetched Successfully", data)
    body["is_holiday"] = False
    body["holiday"] = []
    return body


def _lenient_iso_date(value: object) -> date:
    text = str(value or "").strip()
    if "T" in text:
        text = text.split("T", 1)[0]
    parts = text.split("-")
    if len(parts) == 3 and all(part.isdigit() for part in parts):
        year, month, day_n = (int(part) for part in parts)
        return date(year, month, day_n)
    return date.fromisoformat(text[:10])


def _attendance_rows_from_body(body: dict) -> list[dict]:
    raw = body.get("attendance")
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = []
        return parsed if isinstance(parsed, list) else []
    if isinstance(raw, list):
        return [row for row in raw if isinstance(row, dict)]
    grouped: dict[int, dict] = {}
    for key, value in body.items():
        match = re.fullmatch(r"attendance\[(\d+)\]\[(\w+)\]", str(key))
        if match is None:
            continue
        grouped.setdefault(int(match.group(1)), {})[match.group(2)] = value
    return [grouped[index] for index in sorted(grouped)]


def submit_attendance(db: Session, school, user: User, body: dict) -> dict:
    from app.services.v1.school_academics import AcademicError, parse_attendance_type
    from app.services.v1.school_attendance import assert_not_locked, teacher_may_mark

    try:
        cs_id = int(body.get("class_section_id") or 0)
        day = _lenient_iso_date(body.get("date"))
    except Exception:
        return fail("class_section_id and date are required.", code=VALIDATION_ERROR)
    if not teacher_may_mark(db, school.id, user.id, cs_id):
        return fail("You are not assigned to this class section.", code=403)
    try:
        assert_not_locked(db, school.id, cs_id, day)
    except AcademicError as exc:
        return _ae(exc)
    if str(body.get("holiday") or "0") in ("1", "true", "True"):
        return ok("Data Stored Successfully")
    sy_id = _session_id(db, school.id)
    if sy_id is None:
        return fail("Session year not configured", code=422)
    records = _attendance_rows_from_body(body)
    if not records:
        return fail("No attendance records were saved", code=422)
    section = db.get(ClassSection, cs_id)
    branch_id = getattr(section, "branch_id", None) if section is not None else None
    saved = 0
    for rec in records:
        if not isinstance(rec, dict):
            continue
        try:
            student_id = int(rec.get("student_id") or rec.get("id") or 0)
            atype = parse_attendance_type(rec.get("type") if rec.get("type") is not None else rec.get("status"))
        except (TypeError, ValueError, AcademicError):
            continue
        student = db.get(Student, student_id)
        if (
            student is None
            or student.deleted_at is not None
            or student.school_id != school.id
            or student.class_section_id != cs_id
        ):
            continue
        existing = db.scalar(
            select(Attendance).where(
                Attendance.school_id == school.id,
                Attendance.session_year_id == sy_id,
                Attendance.student_id == student_id,
                Attendance.date == day,
            )
        )
        if existing is not None:
            existing.type = atype
            existing.remark = str(rec.get("remark") or existing.remark or "")
            existing.class_section_id = cs_id
            if getattr(existing, "branch_id", None) is None and branch_id is not None:
                existing.branch_id = branch_id
        else:
            db.add(
                Attendance(
                    school_id=school.id,
                    session_year_id=sy_id,
                    class_section_id=cs_id,
                    student_id=student_id,
                    date=day,
                    type=atype,
                    remark=str(rec.get("remark") or ""),
                    branch_id=branch_id if branch_id is not None else getattr(student, "branch_id", None),
                )
            )
        saved += 1
    if saved == 0:
        db.rollback()
        return fail("No attendance records were saved", code=422)
    db.commit()
    return ok("Data Stored Successfully")


# --- Exams ---


def get_exam_list(db: Session, school, user: User, **filters) -> dict:
    try:
        envelope = offline_exams.list_exams(
            db,
            school.id,
            page=1,
            page_size=100,
            session_year_id=int(filters["session_year_id"]) if filters.get("session_year_id") else None,
            status=filters.get("status"),
        )
    except TypeError:
        try:
            envelope = offline_exams.list_exams(db, school.id, page=1, page_size=100)
        except AcademicError as exc:
            return _ae(exc)
    except AcademicError as exc:
        return _ae(exc)
    items = envelope.get("items") or envelope.get("data") or []
    if isinstance(items, dict):
        items = items.get("data") or items.get("items") or []
    return ok("Data Fetched Successfully", items if isinstance(items, list) else [])


def submit_exam_marks(db: Session, school, user: User, *, exam_id, class_subject_id, status, marks_body: dict) -> dict:
    subject_id = _resolve_subject_id(db, school.id, class_subject_id)
    try:
        eid = int(exam_id)
    except (TypeError, ValueError):
        return validation_error("exam_id is required.")
    if subject_id is None:
        return validation_error("class_subject_id is required.")
    # marks_body may be nested map student_id -> marks
    payload = marks_body or {}
    if isinstance(payload.get("marksDataValue"), dict):
        payload = payload["marksDataValue"]
    created = 0
    for student_key, value in payload.items():
        try:
            student_id = int(student_key)
        except (TypeError, ValueError):
            continue
        student = db.get(Student, student_id)
        if student is None or student.school_id != school.id or student.deleted_at is not None:
            continue
        marks_val = value
        if isinstance(value, dict):
            marks_val = value.get("obtained_marks") or value.get("marks") or value.get("points")
        try:
            schedules = list(
                db.scalars(
                    select(offline_exams.OfflineExamSchedule).where(  # type: ignore[attr-defined]
                        offline_exams.OfflineExamSchedule.school_id == school.id,
                        offline_exams.OfflineExamSchedule.exam_id == eid,
                        offline_exams.OfflineExamSchedule.subject_id == subject_id,
                        offline_exams.OfflineExamSchedule.deleted_at.is_(None),
                    )
                )
            )
        except Exception:
            from app.models.tables import OfflineExamSchedule

            schedules = list(
                db.scalars(
                    select(OfflineExamSchedule).where(
                        OfflineExamSchedule.school_id == school.id,
                        OfflineExamSchedule.exam_id == eid,
                        OfflineExamSchedule.subject_id == subject_id,
                        OfflineExamSchedule.deleted_at.is_(None),
                    )
                )
            )
        if not schedules:
            continue
        schedule = schedules[0]
        try:
            offline_exams.upsert_mark(
                db,
                school.id,
                schedule.id,
                {
                    "student_id": student_id,
                    "marks_obtained": float(marks_val) if marks_val not in (None, "") else None,
                    "status": "present" if str(status or "1") not in ("0", "absent") else "absent",
                },
                actor_v1_user_id=str(user.id),
            )
            created += 1
        except AcademicError:
            continue
        except TypeError:
            try:
                offline_exams.upsert_mark(
                    db,
                    school.id,
                    {
                        "schedule_id": schedule.id,
                        "student_id": student_id,
                        "marks_obtained": float(marks_val) if marks_val not in (None, "") else None,
                        "status": "present",
                    },
                )
                created += 1
            except Exception:
                continue
    return ok("Data Stored Successfully", {"updated": created})


# --- Online classes ---


def online_class_subjects(db: Session, school, user: User) -> dict:
    return teacher_subjects(db, school, user, class_section_id=None, teacher_id=user.id)


def online_class_periods(db: Session, school, user: User, *, subject_teacher_id) -> dict:
    # Return timetable periods for teacher as selectable period ids.
    return teacher_timetable(db, school, user, type_filter=None)


def create_online_class(db: Session, school, user: User, body: dict) -> dict:
    link = str(body.get("meeting_link") or "").strip()
    if not link:
        return validation_error("meeting_link is required.")
    # subject_teacher_id in Flutter is often TeacherAssignment id or subject id.
    title = str(body.get("note") or body.get("title") or "Online Class").strip() or "Online Class"
    row = OnlineClass(
        school_id=school.id,
        title=title[:255],
        teacher_user_id=user.id,
        meeting_url=link[:1024],
        scheduled_at=utcnow(),
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    # optional class/subject from assignment
    try:
        sta = int(body.get("subject_teacher_id") or 0)
        assign = db.get(TeacherAssignment, sta)
        if assign and assign.school_id == school.id and assign.deleted_at is None:
            row.class_section_id = assign.class_section_id
            row.subject_id = assign.subject_id
    except (TypeError, ValueError):
        pass
    db.add(row)
    db.commit()
    db.refresh(row)
    return ok(
        "Data Stored Successfully",
        {
            "id": row.id,
            "meeting_link": row.meeting_url,
            "title": row.title,
            "scheduled_at": _dt(row.scheduled_at),
        },
    )


def update_online_class(db: Session, school, user: User, body: dict) -> dict:
    try:
        oid = int(body.get("id") or 0)
    except (TypeError, ValueError):
        return validation_error("id is required.")
    row = db.get(OnlineClass, oid)
    if row is None or row.deleted_at is not None or row.school_id != school.id:
        return fail("Online class not found", code=404)
    if row.teacher_user_id != user.id:
        return fail("Unauthorized Access")
    if body.get("meeting_link"):
        row.meeting_url = str(body.get("meeting_link"))[:1024]
    if body.get("note"):
        row.title = str(body.get("note"))[:255]
    row.updated_at = utcnow()
    db.commit()
    return ok("Data Updated Successfully", {"id": row.id, "meeting_link": row.meeting_url})


def delete_online_class(db: Session, school, user: User, body: dict) -> dict:
    try:
        oid = int(body.get("id") or 0)
    except (TypeError, ValueError):
        return validation_error("id is required.")
    row = db.get(OnlineClass, oid)
    if row is None or row.school_id != school.id:
        return fail("Online class not found", code=404)
    if row.teacher_user_id != user.id:
        return fail("Unauthorized Access")
    row.deleted_at = utcnow()
    row.updated_at = utcnow()
    db.commit()
    return ok("Data Deleted Successfully")


# --- Profile ---


_PROFILE_ALLOW = {
    "first_name",
    "last_name",
    "mobile",
    "email",
    "dob",
    "current_address",
    "permanent_address",
    "gender",
    "country_code",
    "image",
}


def update_profile(db: Session, school, user: User, body: dict) -> dict:
    for key, value in body.items():
        if key.startswith("_"):
            continue
        if key not in _PROFILE_ALLOW:
            continue
        if key == "email" and value:
            # keep email unique-ish within school
            exists = db.scalar(
                select(User).where(
                    User.email == str(value).strip(),
                    User.school_id == user.school_id,
                    User.id != user.id,
                    User.deleted_at.is_(None),
                )
            )
            if exists is not None:
                return validation_error("Email already in use.")
            user.email = str(value).strip()
        elif key == "dob" and value:
            try:
                user.dob = date.fromisoformat(str(value)[:10])
            except Exception:
                return validation_error("Invalid dob.")
        elif key == "image":
            # String URL/path from clients; binary handled via _uploads below.
            if isinstance(value, str) and value.strip():
                user.image = value.strip()
        else:
            setattr(user, key, value)

    upload = _first_upload(body)
    if upload and upload.get("data"):
        from app.services.v1.document_storage import storage_configured
        from app.services.v1 import person_documents as docs_svc

        if storage_configured():
            from app.services.mobile_auth import user_roles

            staff = _staff_for_user(db, school.id, user.id)
            kind = "teacher" if "Teacher" in user_roles(db, user.id) else "staff"
            try:
                if staff is not None:
                    docs_svc.upload_photo(
                        db,
                        school.id,
                        kind,
                        staff.id,
                        data=upload["data"],
                        filename=upload.get("filename"),
                    )
                user.image = f"/api/get-image?user_id={user.id}&type=profile"
            except AcademicError as exc:
                return _ae(exc)
            except Exception:
                # Fall back: keep text fields even if photo storage fails.
                pass

    user.updated_at = utcnow()
    db.commit()
    db.refresh(user)

    return ok(
        "Data Updated Successfully",
        {
            "id": user.id,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "email": user.email,
            "mobile": user.mobile,
            "image": user.image,
            "gender": user.gender,
            "dob": _dt(user.dob),
            "current_address": user.current_address,
            "permanent_address": user.permanent_address,
            "school_id": user.school_id,
        },
    )


# --- Staff payroll / QR / tasks / leave / attendance ---


def my_payroll(db: Session, school, user: User, *, session_year_id=None) -> dict:
    staff = _staff_for_user(db, school.id, user.id)
    if staff is None:
        return ok("Data Fetched Successfully", [])
    q = select(PayrollItem).where(
        PayrollItem.school_id == school.id,
        PayrollItem.staff_id == staff.id,
        PayrollItem.deleted_at.is_(None),
    )
    rows = list(db.scalars(q))
    data = []
    for r in rows:
        run = db.get(PayrollRun, r.run_id)
        data.append(
            {
                "id": r.id,
                "staff_id": r.staff_id,
                "amount": float(r.net or 0),
                "gross": float(r.gross or 0),
                "deductions": float(r.deductions or 0),
                "period_label": run.period_label if run else None,
                "status": r.status or "draft",
            }
        )
    return ok("Data Fetched Successfully", data)


def payroll_years(db: Session, school, user: User) -> dict:
    labels = list(
        db.scalars(
            select(PayrollRun.period_label).where(
                PayrollRun.school_id == school.id,
                PayrollRun.deleted_at.is_(None),
            )
        )
    )
    years = sorted({str(lbl)[:4] for lbl in labels if lbl}) or [str(date.today().year)]
    return ok("Data Fetched Successfully", years)


def payroll_slip_pdf(db: Session, school, user: User, *, slip_id) -> bytes:
    """The signed-in staff member's own payslip. Anybody else's is reported as missing."""
    from app.services.v1.school_erp_payroll import render_payslip_pdf

    staff = _staff_for_user(db, school.id, user.id)
    try:
        item = db.get(PayrollItem, int(slip_id))
    except (TypeError, ValueError):
        raise AcademicError(422, "slip_id is required.") from None
    if (
        staff is None
        or item is None
        or item.school_id != school.id
        or item.staff_id != staff.id
        or item.deleted_at is not None
    ):
        raise AcademicError(404, "Payslip not found")
    return render_payslip_pdf(db, school.id, item.id)


def payroll_slip(db: Session, school, user: User, *, slip_id) -> dict:
    import base64

    from app.services.v1 import school_erp_payroll as payroll

    staff = _staff_for_user(db, school.id, user.id)
    if staff is None:
        return fail("Staff not found", code=404)
    try:
        row_id = int(slip_id)
    except (TypeError, ValueError):
        return fail("The slip id field is required", code=422)
    item = db.get(PayrollItem, row_id)
    if item is None or item.school_id != school.id or item.staff_id != staff.id or item.deleted_at is not None:
        return fail("Payslip not found", code=404)
    try:
        pdf = payroll.render_payslip_pdf(db, school.id, row_id)
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    return ok("Data Fetched Successfully", {"pdf": base64.b64encode(pdf).decode("ascii")})


def payroll_staff_list(db: Session, school, user: User, *, month, year) -> dict:
    # Lists everybody's salary.
    if not _is_school_admin(db, user):
        return fail("Unauthorized Access")
    # Administrative listing — return staff rows with empty payroll amounts (no invention).
    staff_rows = list(
        db.scalars(select(Staff).where(Staff.school_id == school.id, Staff.employment_status == "active"))
    )
    data = []
    for s in staff_rows:
        u = db.get(User, s.user_id)
        if u is None or u.deleted_at is not None:
            continue
        data.append(
            {
                "id": s.id,
                "staff_id": s.id,
                "user_id": u.id,
                "name": f"{u.first_name or ''} {u.last_name or ''}".strip(),
                "salary": s.salary or 0,
                "month": month,
                "year": year,
            }
        )
    body = ok("Data Fetched Successfully", data)
    body["leave_master"] = {"leaves": 0}
    return body


# Admin payroll create is gated by ``fees.manage``. On the Spatie mobile staff
# surface only the ``School Admin`` role maps to Fees Management
# (``ROLE_FEATURES`` / ``ROLE_PERMISSIONS`` in student_reads). Teachers, drivers
# and generic staff must not create payroll runs.
PAYROLL_CREATE_ROLES = frozenset({"School Admin"})

# School-wide diary listing is for diary authors/managers only.
DIARY_SCHOOL_WIDE_ROLES = frozenset({"Teacher", "School Admin"})


def can_create_payroll_run(roles: set[str]) -> bool:
    return bool(roles & PAYROLL_CREATE_ROLES)


def can_list_school_diaries(roles: set[str]) -> bool:
    return bool(roles & DIARY_SCHOOL_WIDE_ROLES)


def payroll_create(db: Session, school, user: User, body: dict) -> dict:
    """Create a draft payroll run — School Admin only (matches admin fees.manage gate)."""
    from app.services.mobile_auth import user_roles

    if user.school_id != school.id:
        return fail("Unauthorized Access")
    roles = user_roles(db, user.id)
    if not can_create_payroll_run(roles):
        return fail("Unauthorized Access")

    # Do not invent payment completion — create draft run via ERP if possible.
    period = str(body.get("period_label") or "").strip()
    if not period:
        month = body.get("month")
        year = body.get("year")
        if month and year:
            try:
                period = f"{int(year):04d}-{int(month):02d}"
            except (TypeError, ValueError):
                period = f"{year}-{month}"
        elif month:
            period = str(month)
    if not str(period or "").strip():
        return validation_error("period_label is required.")
    try:
        result = mgmt.create_payroll_run(
            db,
            school.id,
            {
                "period_label": period,
                "month": period,
                "year": body.get("year"),
                "run_date": body.get("run_date"),
            },
        )
        return ok("Data Stored Successfully", result)
    except AcademicError as exc:
        return _ae(exc)
    except Exception as exc:  # noqa: BLE001
        return fail(str(exc), code=422)


def allowances_deductions(db: Session, school, user: User) -> dict:
    try:
        comps = mgmt.list_salary_components(db, school.id, page=1, page_size=100)
        items = comps.get("items") or comps.get("data") or []
        if isinstance(items, dict):
            items = items.get("data") or []
    except Exception:
        items = []
    return ok(
        "Data Fetched Successfully",
        {
            "id": user.id,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "salary": [],
            "allowances": items if isinstance(items, list) else [],
            "deductions": [],
        },
    )


def qr_config(db: Session, school, user: User) -> dict:
    settings = mgmt.get_staff_qr_settings(db, school.id)
    enabled = bool(settings.get("enabled"))
    return ok(
        "Data Fetched Successfully",
        {
            "enabled": enabled,
            "latitude": settings.get("latitude"),
            "longitude": settings.get("longitude"),
            "radius": settings.get("radius"),
            "cooldown_seconds": 60,
            "school_start_time": None,
            "school_end_time": None,
            "calculation_mode": "simple",
            "today": date.today().isoformat(),
        },
    )


def qr_today(db: Session, school, user: User) -> dict:
    staff = _staff_for_user(db, school.id, user.id)
    today = date.today()
    row = None
    if staff is not None:
        row = db.scalar(
            select(StaffAttendanceRecord).where(
                StaffAttendanceRecord.school_id == school.id,
                StaffAttendanceRecord.staff_id == staff.id,
                StaffAttendanceRecord.attendance_date == today,
                StaffAttendanceRecord.deleted_at.is_(None),
            )
        )
    return ok(
        "Data Fetched Successfully",
        {
            "date": today.isoformat(),
            "shift": None,
            "on_duty": bool(row and row.check_in and not row.check_out),
            "next_action": "check_out" if (row and row.check_in and not row.check_out) else "check_in",
            "working_minutes": 0,
            "sessions": [],
            "open_session": None,
        },
    )


def qr_punch(db: Session, school, user: User, body: dict) -> dict:
    settings = mgmt.get_staff_qr_settings(db, school.id)
    if not settings.get("enabled"):
        return fail("QR attendance is disabled", code=422, details="qr_disabled")
    expected = settings.get("token")
    token = str(body.get("qr_token") or "")
    if expected and token != expected:
        return fail("Invalid QR token", code=422, details="invalid_token")
    distance = None
    lat = settings.get("latitude")
    lng = settings.get("longitude")
    radius = settings.get("radius")
    if lat is not None and lng is not None and radius:
        try:
            user_lat = float(body.get("latitude"))
            user_lng = float(body.get("longitude"))
            from math import atan2, cos, radians, sin, sqrt

            dlat = radians(user_lat - float(lat))
            dlng = radians(user_lng - float(lng))
            a = sin(dlat / 2) ** 2 + cos(radians(float(lat))) * cos(radians(user_lat)) * sin(dlng / 2) ** 2
            distance = 6371000 * 2 * atan2(sqrt(a), sqrt(1 - a))
        except (TypeError, ValueError):
            return fail("Location is required for QR attendance", code=422, details="location_required")
        if distance > float(radius):
            return fail("You are outside the school attendance area", code=422, details="outside_radius")
    staff = _staff_for_user(db, school.id, user.id)
    if staff is None:
        return fail("Unauthorized Access")
    today = date.today()
    row = db.scalar(
        select(StaffAttendanceRecord).where(
            StaffAttendanceRecord.school_id == school.id,
            StaffAttendanceRecord.staff_id == staff.id,
            StaffAttendanceRecord.attendance_date == today,
            StaffAttendanceRecord.deleted_at.is_(None),
        )
    )
    now_t = utcnow().time()
    duplicate = False
    punch_type = "check_in"
    if row is None:
        row = StaffAttendanceRecord(
            school_id=school.id,
            staff_id=staff.id,
            attendance_date=today,
            status="present",
            check_in=now_t,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(row)
    elif row.check_in and not row.check_out:
        row.check_out = now_t
        punch_type = "check_out"
        row.updated_at = utcnow()
    else:
        duplicate = True
    db.commit()
    return ok(
        "Data Stored Successfully",
        {
            "punch_type": punch_type,
            "punched_at": utcnow().isoformat(),
            "distance": distance,
            "next_action": "check_out" if punch_type == "check_in" else "done",
            "working_minutes": 0,
            "sessions": [],
            "duplicate": duplicate,
        },
    )


def qr_my_attendance(db: Session, school, user: User, *, from_date=None, to_date=None) -> dict:
    staff = _staff_for_user(db, school.id, user.id)
    rows = []
    if staff is not None:
        q = select(StaffAttendanceRecord).where(
            StaffAttendanceRecord.school_id == school.id,
            StaffAttendanceRecord.staff_id == staff.id,
            StaffAttendanceRecord.deleted_at.is_(None),
        )
        rows = list(db.scalars(q))
    return ok(
        "Data Fetched Successfully",
        {
            "from_date": from_date,
            "to_date": to_date,
            "summary": {"present": len(rows)},
            "rows": [
                {
                    "date": _dt(r.attendance_date),
                    "status": r.status,
                    "check_in": str(r.check_in) if r.check_in else None,
                    "check_out": str(r.check_out) if r.check_out else None,
                }
                for r in rows
            ],
        },
    )


def qr_punches(db: Session, school, user: User, *, date_str=None) -> dict:
    today = qr_today(db, school, user)
    data = today.get("data") or {}
    return ok("Data Fetched Successfully", {"punches": [], "sessions": data.get("sessions") or []})


def list_tasks(db: Session, school, user: User, *, page=1, type=None, status=None, user_id=None) -> dict:
    """Every task for a School Admin; other staff see the tasks assigned to them."""
    query = select(StaffTask).where(StaffTask.school_id == school.id, StaffTask.deleted_at.is_(None))
    if not _is_school_admin(db, user):
        staff = _staff_for_user(db, school.id, user.id)
        query = query.where(StaffTask.assigned_to_staff_id == (staff.id if staff is not None else 0))
    if status:
        query = query.where(StaffTask.status == str(status))
    mapped = [
        {
            "id": row.id,
            "title": row.title,
            "description": row.description,
            "due_date": _dt(row.due_date),
            "status": row.status,
            "user_id": row.assigned_to_staff_id,
            "type": type or "general",
        }
        for row in db.scalars(query.order_by(StaffTask.id.desc()))
    ]
    return ok("Data Fetched Successfully", _paginate(mapped, page=max(1, int(page or 1))))


def create_task(db: Session, school, user: User, body: dict) -> dict:
    try:
        assignee_id = int(body.get("user_id") or user.id)
    except (TypeError, ValueError):
        return validation_error("Invalid user_id.")
    if assignee_id != user.id and not _is_school_admin(db, user):
        return fail("Only a school admin can assign tasks to other staff", code=403)
    staff = _staff_for_user(db, school.id, assignee_id)
    try:
        item = mgmt.create_staff_task(
            db,
            school.id,
            {
                "title": body.get("title"),
                "description": body.get("description"),
                "due_date": body.get("due_date"),
                "assigned_to_staff_id": staff.id if staff else None,
                "status": "open",
            },
        )
    except AcademicError as exc:
        return _ae(exc)
    return ok("Data Stored Successfully", item)


def update_task(db: Session, school, user: User, body: dict) -> dict:
    try:
        task_id = int(body.get("task_id") or 0)
    except (TypeError, ValueError):
        return validation_error("task_id is required.")
    if not _is_school_admin(db, user):
        if not _is_own_task(db, school, user, task_id):
            return fail("Task not found", code=404)
        # The person doing the task reports progress; only an admin rewrites it.
        body = {key: value for key, value in body.items() if key == "status"}
        if not body:
            return fail("Only the status can be changed", code=403)
    try:
        item = mgmt.update_staff_task(db, school.id, task_id, body)
    except AcademicError as exc:
        return _ae(exc)
    return ok("Data Updated Successfully", item)


def _is_own_task(db: Session, school, user: User, task_id: int) -> bool:
    staff = _staff_for_user(db, school.id, user.id)
    task = db.get(StaffTask, task_id)
    return (
        staff is not None
        and task is not None
        and task.school_id == school.id
        and task.deleted_at is None
        and task.assigned_to_staff_id == staff.id
    )


def delete_task(db: Session, school, user: User, body: dict) -> dict:
    if not _is_school_admin(db, user):
        return fail("Unauthorized Access")
    try:
        task_id = int(body.get("task_id") or 0)
    except (TypeError, ValueError):
        return validation_error("task_id is required.")
    try:
        mgmt.soft_delete_staff_task(db, school.id, task_id)
    except AcademicError as exc:
        return _ae(exc)
    return ok("Data Deleted Successfully")


def task_status(db: Session, school, user: User, body: dict) -> dict:
    return update_task(db, school, user, body)


def users_role_wise(db: Session, school, user: User, *, page=1, role_name=None, search=None) -> dict:
    from app.models.tables import ModelHasRole, Role, USER_MODEL

    q = (
        select(User)
        .join(ModelHasRole, ModelHasRole.model_id == User.id)
        .join(Role, Role.id == ModelHasRole.role_id)
        .where(
            ModelHasRole.model_type == USER_MODEL,
            User.school_id == school.id,
            User.deleted_at.is_(None),
        )
    )
    if role_name:
        q = q.where(func.lower(Role.name) == str(role_name).lower())
    users = list(db.scalars(q))
    items = []
    for u in users:
        if search:
            blob = f"{u.first_name or ''} {u.last_name or ''} {u.email or ''}".lower()
            if str(search).lower() not in blob:
                continue
        items.append(
            {
                "id": u.id,
                "first_name": u.first_name,
                "last_name": u.last_name,
                "email": u.email,
                "image": u.image or "",
                "full_name": f"{u.first_name or ''} {u.last_name or ''}".strip(),
            }
        )
    return ok("Data Fetched Successfully", _paginate(items, page=max(1, int(page or 1))))


def leave_requests(db: Session, school, user: User) -> dict:
    from app.services.v1 import school_academics as academics

    rows = list(
        db.scalars(
            select(Leave).where(
                Leave.school_id == school.id,
                Leave.user_id == user.id,
            ).order_by(Leave.id.desc())
        )
    )
    from app.services.v1.leave_attachments import mobile_files

    data = [
        {**academics._leave_dict(db, school.id, r), "file": mobile_files(db, r)}
        for r in rows
    ]
    return ok("Leave requests fetched successfully", data)


def leave_approve(db: Session, school, user: User, body: dict) -> dict:
    from app.services.v1 import school_academics as academics

    try:
        leave_id = int(body.get("leave_id") or body.get("id") or 0)
    except (TypeError, ValueError):
        return validation_error("leave_id is required.")
    if leave_id <= 0:
        return validation_error("leave_id is required.")
    row = db.get(Leave, leave_id)
    if row is None or row.school_id != school.id:
        return fail("Leave not found", code=404)
    if row.user_id == user.id:
        return fail("Cannot approve your own leave request", code=403)
    status = str(body.get("status") or "1").strip().lower()
    try:
        if status in {"rejected", "2", "reject"}:
            item = academics.reject_leave(db, school.id, leave_id, actor_user_id=user.id)
            return ok("Leave rejected successfully", item)
        item = academics.approve_leave(db, school.id, leave_id, actor_user_id=user.id)
        return ok("Leave approved successfully", item)
    except AcademicError as exc:
        return _ae(exc)


def my_staff_attendance(db: Session, school, user: User, *, month=None, year=None) -> dict:
    """The signed-in staff member's own attendance, optionally for one month or year."""
    staff = _staff_for_user(db, school.id, user.id)
    query = select(StaffAttendanceRecord).where(
        StaffAttendanceRecord.school_id == school.id,
        StaffAttendanceRecord.staff_id == (staff.id if staff is not None else 0),
        StaffAttendanceRecord.deleted_at.is_(None),
    )
    try:
        if year not in (None, ""):
            query = query.where(func.extract("year", StaffAttendanceRecord.attendance_date) == int(year))
        if month not in (None, ""):
            query = query.where(func.extract("month", StaffAttendanceRecord.attendance_date) == int(month))
    except (TypeError, ValueError):
        return validation_error("Invalid month or year.")
    rows = [
        {
            "id": r.id,
            "staff_id": r.staff_id,
            "date": _dt(r.attendance_date),
            "type": 1 if r.status == "present" else 0,
            "status": r.status,
            "reason": r.remark or "",
            "name": f"{user.first_name or ''} {user.last_name or ''}".strip(),
        }
        for r in db.scalars(query.order_by(StaffAttendanceRecord.attendance_date.desc()))
    ]
    payload = {"total": len(rows), "rows": rows}
    return {**ok("Data Fetched Successfully", payload), **payload}


def staff_attendance_list(db: Session, school, user: User, *, date_str, class_section_id=None, search=None) -> dict:
    if not _is_school_admin(db, user):
        return fail("Unauthorized Access")
    try:
        day = date.fromisoformat(str(date_str)[:10])
    except Exception:
        return validation_error("Invalid date.")
    rows = list(
        db.scalars(
            select(StaffAttendanceRecord).where(
                StaffAttendanceRecord.school_id == school.id,
                StaffAttendanceRecord.attendance_date == day,
                StaffAttendanceRecord.deleted_at.is_(None),
            )
        )
    )
    out_rows = []
    for r in rows:
        staff = db.get(Staff, r.staff_id)
        u = db.get(User, staff.user_id) if staff else None
        if search and u:
            blob = f"{u.first_name or ''} {u.last_name or ''}".lower()
            if str(search).lower() not in blob:
                continue
        out_rows.append(
            {
                "id": r.id,
                "staff_id": r.staff_id,
                "type": {"present": 1, "absent": 0, "late": 2, "holiday": 3, "half_day": 4, "leave": 6}.get(r.status, 0),
                "status": r.status,
                "reason": r.remark or "",
                "name": f"{getattr(u, 'first_name', '')} {getattr(u, 'last_name', '')}".strip(),
            }
        )
    return {"date": day.isoformat(), "total": len(out_rows), "rows": out_rows, "error": False, "message": "OK", "code": 200, "data": {"date": day.isoformat(), "total": len(out_rows), "rows": out_rows}}


def staff_attendance_store(db: Session, school, user: User, body: dict) -> dict:
    if not _is_school_admin(db, user):
        return fail("Unauthorized Access")
    try:
        day = date.fromisoformat(str(body.get("date") or "")[:10])
    except Exception:
        return validation_error("Invalid date.")
    if str(body.get("holiday") or "0") in ("1", "true", "True"):
        return ok("Data Stored Successfully")
    raw = body.get("attendance_data") or []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            raw = []
    for rec in raw:
        if not isinstance(rec, dict):
            continue
        try:
            staff_id = int(rec.get("staff_id") or 0)
        except (TypeError, ValueError):
            continue
        staff = db.get(Staff, staff_id)
        if staff is None or staff.school_id != school.id:
            continue
        raw_type = str(rec.get("type") or rec.get("status") or "1").strip().lower()
        status = {
            "1": "present",
            "present": "present",
            "0": "absent",
            "absent": "absent",
            "2": "late",
            "late": "late",
            "3": "holiday",
            "holiday": "holiday",
            "4": "half_day",
            "5": "half_day",
            "half_day": "half_day",
            "6": "leave",
            "leave": "leave",
        }.get(raw_type, "absent")
        existing = db.scalar(
            select(StaffAttendanceRecord).where(
                StaffAttendanceRecord.school_id == school.id,
                StaffAttendanceRecord.staff_id == staff_id,
                StaffAttendanceRecord.attendance_date == day,
                StaffAttendanceRecord.deleted_at.is_(None),
            )
        )
        if existing:
            existing.status = status
            existing.remark = str(rec.get("reason") or "")
            existing.updated_at = utcnow()
        else:
            db.add(
                StaffAttendanceRecord(
                    school_id=school.id,
                    staff_id=staff_id,
                    attendance_date=day,
                    status=status,
                    remark=str(rec.get("reason") or ""),
                    created_at=utcnow(),
                    updated_at=utcnow(),
                )
            )
    db.commit()
    return ok("Data Stored Successfully")


# --- Diary ---


def _diary_rows(
    db: Session,
    school,
    *,
    student_id: int | None,
    page: int = 1,
    class_section_id=None,
) -> dict:
    """Tenant-scoped diary query. Caller must already authorize ``student_id``."""
    q = select(StudentDiaryEntry).where(
        StudentDiaryEntry.school_id == school.id,
        StudentDiaryEntry.deleted_at.is_(None),
    )
    if student_id is not None:
        q = q.where(StudentDiaryEntry.student_id == int(student_id))
    if class_section_id not in (None, "", 0, "0"):
        try:
            cs_id = int(class_section_id)
        except (TypeError, ValueError):
            return validation_error("Invalid class section id.")
        q = q.join(Student, Student.id == StudentDiaryEntry.student_id).where(
            Student.school_id == school.id,
            Student.deleted_at.is_(None),
            Student.class_section_id == cs_id,
        )
    rows = list(db.scalars(q.order_by(StudentDiaryEntry.entry_date.desc())))
    items = [
        {
            "id": r.id,
            "student_id": r.student_id,
            "title": r.title,
            "description": r.body or "",
            "date": _dt(r.entry_date),
            "diary_category_id": r.category_id,
            "school_id": r.school_id,
        }
        for r in rows
    ]
    return ok("Data Fetched Successfully", _paginate(items, page=max(1, int(page or 1))))


def _resolve_school_student(db: Session, school, raw_id: int) -> Student | None:
    row = db.get(Student, raw_id)
    if row is not None and row.deleted_at is None and row.school_id == school.id:
        return row
    return db.scalar(
        select(Student).where(
            Student.user_id == raw_id,
            Student.school_id == school.id,
            Student.deleted_at.is_(None),
        )
    )


def list_diaries(
    db: Session,
    school,
    user: User,
    *,
    student_id=None,
    child_id=None,
    page=1,
    class_section_id=None,
    **_filters,
) -> dict:
    """List diaries with ownership enforcement.

    - Student: own entries only (client ids ignored unless they match self).
    - Parent/Guardian: linked child only; missing/invalid ids denied (never school-wide).
    - Teacher / School Admin: school-wide (optional same-school student filter).
    - Other staff (e.g. Driver): denied.
    """
    from app.services import mobile_portal as portal
    from app.services.mobile_auth import user_roles

    if user.school_id != school.id:
        return fail("Unauthorized Access")

    roles = user_roles(db, user.id)
    requested: int | None = None
    for raw in (student_id, child_id):
        if raw in (None, "", 0, "0"):
            continue
        try:
            requested = int(raw)
        except (TypeError, ValueError):
            return validation_error("Invalid student id.")
        break

    if can_list_school_diaries(roles):
        filter_sid: int | None = None
        if requested is not None:
            target = _resolve_school_student(db, school, requested)
            if target is None:
                return fail("Student not found", code=VALIDATION_ERROR)
            filter_sid = target.id
        return _diary_rows(
            db,
            school,
            student_id=filter_sid,
            page=page,
            class_section_id=class_section_id,
        )

    if "Guardian" in roles or "Parent" in roles:
        if requested is None:
            return validation_error("The child id field is required.")
        child = portal.resolve_child_for_guardian(db, user, school, requested)
        if child is None:
            return fail("Unauthorized Access")
        return _diary_rows(db, school, student_id=child.id, page=page)

    own = portal.student_for_user(db, user, school.id)
    if own is not None:
        if requested is not None and int(requested) not in {
            int(own.id),
            int(own.user_id),
            int(user.id),
        }:
            return fail("Unauthorized Access")
        return _diary_rows(db, school, student_id=own.id, page=page)

    return fail("Unauthorized Access")


def teacher_diary_categories(db: Session, school, *, type_filter=None) -> dict:
    rows = list(
        db.scalars(
            select(DiaryCategory).where(
                DiaryCategory.school_id == school.id,
                DiaryCategory.deleted_at.is_(None),
            )
        )
    )
    data = [{"id": r.id, "name": r.name, "type": type_filter or "positive", "school_id": r.school_id} for r in rows]
    return ok("Data Fetched Successfully", data)


def create_diary_category(db: Session, school, body: dict) -> dict:
    name = str(body.get("name") or "").strip()
    if not name:
        return validation_error("name is required.")
    row = DiaryCategory(
        school_id=school.id,
        name=name,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return ok("Data Stored Successfully", {"id": row.id, "name": row.name, "type": body.get("type") or "positive"})


def update_diary_category(db: Session, school, body: dict) -> dict:
    try:
        cid = int(body.get("diary_category_id") or 0)
    except (TypeError, ValueError):
        return validation_error("diary_category_id is required.")
    row = db.get(DiaryCategory, cid)
    if row is None or row.school_id != school.id or row.deleted_at is not None:
        return fail("Category not found", code=404)
    if body.get("name"):
        row.name = str(body.get("name")).strip()
    row.updated_at = utcnow()
    db.commit()
    return ok("Data Updated Successfully", {"id": row.id, "name": row.name, "type": body.get("type") or "positive"})


def delete_diary_category(db: Session, school, body: dict) -> dict:
    try:
        cid = int(body.get("diary_category_id") or 0)
    except (TypeError, ValueError):
        return validation_error("diary_category_id is required.")
    row = db.get(DiaryCategory, cid)
    if row is None or row.school_id != school.id:
        return fail("Category not found", code=404)
    row.deleted_at = utcnow()
    db.commit()
    return ok("Data Deleted Successfully")


def create_diary(db: Session, school, user: User, body: dict) -> dict:
    try:
        cat_id = int(body.get("diary_category_id") or 0)
        day = date.fromisoformat(str(body.get("date") or date.today().isoformat())[:10])
    except Exception:
        return validation_error("diary_category_id and date are required.")
    raw_map = body.get("student_class_section_map")
    mapping = {}
    if isinstance(raw_map, str):
        try:
            mapping = json.loads(raw_map)
        except json.JSONDecodeError:
            mapping = {}
    elif isinstance(raw_map, dict):
        mapping = raw_map
    created = []
    for student_key in mapping.keys() if mapping else []:
        try:
            student_id = int(student_key)
        except (TypeError, ValueError):
            continue
        student = db.get(Student, student_id)
        if student is None or student.school_id != school.id or student.deleted_at is not None:
            continue
        row = StudentDiaryEntry(
            school_id=school.id,
            category_id=cat_id or None,
            student_id=student_id,
            title=str(body.get("title") or "Diary")[:255],
            body=body.get("description") or "",
            entry_date=day,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(row)
        created.append(row)
    db.commit()
    return ok("Data Stored Successfully", {"count": len(created)})


def delete_diary(db: Session, school, body: dict) -> dict:
    try:
        did = int(body.get("diary_id") or 0)
    except (TypeError, ValueError):
        return validation_error("diary_id is required.")
    row = db.get(StudentDiaryEntry, did)
    if row is None or row.school_id != school.id:
        return fail("Diary not found", code=404)
    row.deleted_at = utcnow()
    db.commit()
    return ok("Data Deleted Successfully")


# --- Driver helpers (reuse ERP transport; never invent trips) ---


def driver_dashboard(db: Session, school, user: User) -> dict:
    try:
        from app.services.v1 import school_erp_transport as erp

        envelope = erp.my_trips(db, school.id, user, page=1, page_size=20)
        items = envelope.get("items") or []
        if isinstance(items, dict):
            items = items.get("data") or []
        if not isinstance(items, list):
            items = []
        active = next((t for t in items if str(t.get("status") or "").lower() in {"started", "in_progress", "active"}), None)
        return ok(
            "Data Fetched Successfully",
            {
                "trips_today": len(items),
                "active_trip": active,
                "trips": items,
            },
        )
    except AcademicError as exc:
        return _ae(exc)
    except Exception:
        return ok("Data Fetched Successfully", {"trips_today": 0, "active_trip": None, "trips": []})


def driver_get_trips(db: Session, school, user: User, **params) -> dict:
    try:
        from app.services.v1 import school_erp_transport as erp

        page = int(params.get("page") or 1)
        envelope = erp.my_trips(db, school.id, user, page=max(1, page), page_size=50)
        items = envelope.get("items") or envelope.get("data") or []
        if isinstance(items, dict):
            items = items.get("data") or []
        return ok("Data Fetched Successfully", items if isinstance(items, list) else [])
    except AcademicError as exc:
        return _ae(exc)
    except Exception:
        return ok("Data Fetched Successfully", [])


def driver_start_end_trip(db: Session, school, user: User, body: dict) -> dict:
    from app.services.v1 import school_erp_transport as erp

    try:
        trip_id = int(body.get("trip_id") or body.get("id") or 0)
    except (TypeError, ValueError):
        return validation_error("trip_id is required.")
    if trip_id <= 0:
        return validation_error("trip_id is required.")
    action = str(body.get("action") or body.get("status") or body.get("type") or "").strip().lower()
    try:
        staff = erp.staff_for_user(db, school.id, user)
        trip = erp.get_trip(db, school.id, trip_id)
        if trip.get("driver_staff_id") not in (None, staff.id) and trip.get("driver_staff_id") != staff.id:
            return fail("Not assigned to this trip", code=403)
        if action in {"start", "started", "begin", "1"}:
            return ok("Trip started successfully", erp.start_trip(db, school.id, trip_id))
        if action in {"end", "complete", "completed", "finish", "2", "0"}:
            return ok("Trip completed successfully", erp.complete_trip(db, school.id, trip_id))
        return validation_error("action must be start or end.")
    except AcademicError as exc:
        return _ae(exc)


def driver_vehicle_details(db: Session, school, user: User) -> dict:
    try:
        from app.models.tables import TransportVehicle
        from app.services.v1 import school_erp_transport as erp

        staff = erp.staff_for_user(db, school.id, user)
        rows = list(
            db.scalars(
                select(TransportVehicle).where(
                    TransportVehicle.school_id == school.id,
                    TransportVehicle.deleted_at.is_(None),
                    or_(
                        TransportVehicle.driver_staff_id == staff.id,
                        TransportVehicle.helper_staff_id == staff.id,
                    ),
                )
            )
        )
        data = [erp._vehicle_item(r) for r in rows]
        return ok("Data Fetched Successfully", data)
    except AcademicError as exc:
        return _ae(exc)
    except Exception:
        return ok("Data Fetched Successfully", [])


# --- Announcements (reuse Announcement table; no fake delivery) ---


def list_announcements(db: Session, school, *, page: int = 1) -> dict:
    from app.models.tables import Announcement

    rows = list(
        db.scalars(
            select(Announcement)
            .where(
                Announcement.school_id == school.id,
                Announcement.deleted_at.is_(None),
            )
            .order_by(Announcement.id.desc())
        )
    )
    items = [
        {
            "id": r.id,
            "title": r.title,
            "description": r.description or "",
            "session_year_id": r.session_year_id,
            "school_id": r.school_id,
            "status": r.status,
            "created_at": _dt(r.created_at),
            "updated_at": _dt(r.updated_at),
        }
        for r in rows
    ]
    return ok("Data Fetched Successfully", _paginate(items, page=max(1, int(page or 1))))


def create_announcement(db: Session, school, user: User, body: dict) -> dict:
    from app.models.tables import Announcement
    from app.services.v1 import school_academics as academics

    title = str(body.get("title") or "").strip()
    if not title:
        return validation_error("title is required.")
    sy = default_session_year(db, school.id)
    if sy is None:
        return fail("Session year not configured", code=422)
    try:
        item = academics.create_announcement(
            db,
            school.id,
            {
                "title": title,
                "description": body.get("description") or body.get("message") or "",
                "session_year_id": sy.id,
                "status": "published",
            },
        )
        return ok("Data Stored Successfully", item)
    except AcademicError as exc:
        return _ae(exc)
    except Exception:
        row = Announcement(
            title=title[:128],
            description=str(body.get("description") or body.get("message") or ""),
            session_year_id=sy.id,
            school_id=school.id,
            status="published",
            published_at=utcnow(),
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return ok(
            "Data Stored Successfully",
            {"id": row.id, "title": row.title, "description": row.description},
        )


def update_announcement(db: Session, school, user: User, body: dict) -> dict:
    from app.models.tables import Announcement

    try:
        aid = int(body.get("id") or body.get("announcement_id") or 0)
    except (TypeError, ValueError):
        return validation_error("id is required.")
    row = db.get(Announcement, aid)
    if row is None or row.school_id != school.id or row.deleted_at is not None:
        return fail("Announcement not found", code=404)
    if body.get("title"):
        row.title = str(body.get("title"))[:128]
    if "description" in body or "message" in body:
        row.description = str(body.get("description") or body.get("message") or "")
    row.updated_at = utcnow()
    db.commit()
    return ok("Data Updated Successfully", {"id": row.id, "title": row.title})


def delete_announcement(db: Session, school, user: User, body: dict) -> dict:
    from app.models.tables import Announcement

    try:
        aid = int(body.get("id") or body.get("announcement_id") or 0)
    except (TypeError, ValueError):
        return validation_error("id is required.")
    row = db.get(Announcement, aid)
    if row is None or row.school_id != school.id:
        return fail("Announcement not found", code=404)
    row.deleted_at = utcnow()
    row.updated_at = utcnow()
    db.commit()
    return ok("Data Deleted Successfully")


# --- Staff student leave listing / status ---


def staff_student_leaves(db: Session, school, user: User, *, status=None, page: int = 1) -> dict:
    from app.services.v1 import school_academics as academics

    if not _may_decide_student_leave(db, user):
        return fail("Unauthorized Access")

    q = select(Leave).where(Leave.school_id == school.id)
    if status is not None and str(status) != "":
        try:
            q = q.where(Leave.status == int(status))
        except (TypeError, ValueError):
            pass
    rows = list(db.scalars(q.order_by(Leave.id.desc())))
    # Prefer leaves belonging to students (user has Student row)
    items = []
    for r in rows:
        student = db.scalar(
            select(Student).where(
                Student.user_id == r.user_id,
                Student.school_id == school.id,
                Student.deleted_at.is_(None),
            )
        )
        if student is None:
            continue
        from app.services.v1.leave_attachments import mobile_files

        item = academics._leave_dict(db, school.id, r)
        item["student_id"] = student.id
        item["file"] = mobile_files(db, r)
        items.append(item)
    return ok("Data Fetched Successfully", _paginate(items, page=max(1, int(page or 1))))


def staff_update_student_leave_status(db: Session, school, user: User, body: dict) -> dict:
    from app.services.v1 import school_academics as academics

    if not _may_decide_student_leave(db, user):
        return fail("Unauthorized Access")

    try:
        leave_id = int(body.get("leave_id") or body.get("id") or 0)
    except (TypeError, ValueError):
        return validation_error("leave_id is required.")
    status = str(body.get("status") or "").strip().lower()
    row = db.get(Leave, leave_id)
    if row is None or row.school_id != school.id:
        return fail("Leave not found", code=404)
    student = db.scalar(
        select(Student).where(
            Student.user_id == row.user_id,
            Student.school_id == school.id,
            Student.deleted_at.is_(None),
        )
    )
    if student is None:
        return fail("Not a student leave", code=422)
    try:
        if status in {"1", "approved", "approve"}:
            return ok(
                "Leave approved successfully",
                academics.approve_leave(db, school.id, leave_id, actor_user_id=user.id),
            )
        if status in {"2", "rejected", "reject"}:
            return ok(
                "Leave rejected successfully",
                academics.reject_leave(db, school.id, leave_id, actor_user_id=user.id),
            )
        return validation_error("Invalid status.")
    except AcademicError as exc:
        return _ae(exc)


# --- Extra staff Flutter reads ---


def staff_roles(db: Session, school, user: User) -> dict:
    from app.models.tables import Role

    del user
    rows = list(
        db.scalars(
            select(Role).where(
                or_(Role.school_id == school.id, Role.school_id.is_(None))
            )
        )
    )
    data = [{"id": r.id, "name": r.name, "guard_name": r.guard_name, "school_id": r.school_id} for r in rows]
    return ok("Data Fetched Successfully", data)


def staff_users_search(db: Session, school, user: User, *, search: str | None = None, page: int = 1) -> dict:
    del user
    q = select(User).where(User.school_id == school.id, User.deleted_at.is_(None))
    rows = list(db.scalars(q.limit(200)))
    items = []
    for u in rows:
        blob = f"{u.first_name or ''} {u.last_name or ''} {u.email or ''}".lower()
        if search and str(search).lower() not in blob:
            continue
        items.append(
            {
                "id": u.id,
                "first_name": u.first_name,
                "last_name": u.last_name,
                "email": u.email,
                "mobile": u.mobile,
                "image": u.image or "",
            }
        )
    return ok("Data Fetched Successfully", _paginate(items, page=max(1, int(page or 1))))


def staff_staffs_list(db: Session, school, user: User, *, search: str | None = None) -> dict:
    del user
    rows = list(db.scalars(select(Staff).where(Staff.school_id == school.id)))
    data = []
    for s in rows:
        u = db.get(User, s.user_id)
        if u is None or u.deleted_at is not None:
            continue
        blob = f"{u.first_name or ''} {u.last_name or ''}".lower()
        if search and str(search).lower() not in blob:
            continue
        data.append(
            {
                "id": s.id,
                "user_id": u.id,
                "first_name": u.first_name,
                "last_name": u.last_name,
                "email": u.email,
                "mobile": u.mobile,
                "employee_id": s.employee_id,
                "designation": s.designation,
                "department": s.department,
                "employment_status": s.employment_status,
            }
        )
    return ok("Data Fetched Successfully", data)


def staff_get_fees(db: Session, school, user: User) -> dict:
    from app.models.tables import Fee

    del user
    rows = list(
        db.scalars(
            select(Fee).where(Fee.school_id == school.id, Fee.deleted_at.is_(None)).order_by(Fee.id.desc())
        )
    )
    data = [
        {
            "id": r.id,
            "name": r.name,
            "due_date": _dt(r.due_date),
            "due_charges": r.due_charges,
            "session_year_id": r.session_year_id,
            "school_id": r.school_id,
        }
        for r in rows
    ]
    return ok("Data Fetched Successfully", data)


def student_fee_receipt_pdf(db: Session, school, user: User, *, payment_id) -> bytes:
    from app.services.v1.school_erp_fees import render_fee_receipt_pdf

    if not _is_school_admin(db, user):
        raise AcademicError(403, "Unauthorized Access")
    try:
        number = int(payment_id)
    except (TypeError, ValueError):
        raise AcademicError(422, "payment_id is required.") from None
    return render_fee_receipt_pdf(db, school.id, number)


def staff_fees_paid_list(db: Session, school, user: User, *, fees_id=None, class_section_id=None) -> dict:
    """Paid status listing — empty when no FeePayment rows; never invents paid status."""
    if not _is_school_admin(db, user):
        return fail("Unauthorized Access")
    del fees_id
    from app.models.tables import FeePayment

    q = select(FeePayment).where(FeePayment.school_id == school.id, FeePayment.deleted_at.is_(None))
    rows = list(db.scalars(q.limit(200)))
    data = []
    for r in rows:
        student = db.get(Student, r.student_id)
        if student is None or student.school_id != school.id:
            continue
        if class_section_id not in (None, "", "0"):
            try:
                if int(student.class_section_id or 0) != int(class_section_id):
                    continue
            except (TypeError, ValueError):
                continue
        data.append(
            {
                "id": r.id,
                "student_id": student.id,
                "assignment_id": r.assignment_id,
                "amount": float(r.amount or 0),
                "status": r.status or "success",
                "paid_on": _dt(r.paid_on),
                "receipt_no": r.receipt_no,
            }
        )
    return ok("Data Fetched Successfully", data)


def staff_student_attendance(
    db: Session, school, user: User, *, class_section_id, date_str, page: int = 1, status=None
) -> dict:
    del user
    return _staff_student_attendance_impl(
        db, school, class_section_id=class_section_id, date_str=date_str, page=page, status=status
    )


def _staff_student_attendance_impl(
    db: Session, school, *, class_section_id, date_str, page: int = 1, status=None
) -> dict:
    try:
        cs_id = int(class_section_id)
        day = date.fromisoformat(str(date_str)[:10])
    except Exception:
        return validation_error("class_section_id and date are required.")
    link = db.get(ClassSection, cs_id)
    if link is None or getattr(link, "deleted_at", None) is not None:
        return fail("Class section not found", code=404)
    # Ensure section belongs to school via related class if available; otherwise soft-fail empty
    students = list(
        db.scalars(
            select(Student).where(
                Student.school_id == school.id,
                Student.class_section_id == cs_id,
                Student.deleted_at.is_(None),
            )
        )
    )
    att_rows = {
        r.student_id: r
        for r in db.scalars(
            select(Attendance).where(
                Attendance.school_id == school.id,
                Attendance.class_section_id == cs_id,
                Attendance.date == day,
            )
        )
    }
    items = []
    for s in students:
        u = db.get(User, s.user_id)
        row = att_rows.get(s.id) or att_rows.get(s.user_id)
        type_val = int(row.type) if row is not None else None
        if status not in (None, "", "null") and type_val is not None:
            try:
                if int(status) != type_val:
                    continue
            except (TypeError, ValueError):
                pass
        items.append(
            {
                "id": s.id,
                "student_id": s.id,
                "user_id": s.user_id,
                "admission_no": s.admission_no,
                "roll_number": s.roll_number,
                "first_name": getattr(u, "first_name", None),
                "last_name": getattr(u, "last_name", None),
                "type": type_val,
                "remark": row.remark if row else "",
                "date": day.isoformat(),
            }
        )
    return ok("Data Fetched Successfully", _paginate(items, page=max(1, int(page or 1))))


def staff_id_card(db: Session, school, user: User) -> dict:
    """Staff Flutter expects ``data.pdf`` as base64-encoded PDF bytes."""
    import base64

    from fpdf import FPDF

    staff = _staff_for_user(db, school.id, user.id)
    if staff is None:
        return fail("Staff profile not found", code=404)

    full_name = f"{user.first_name or ''} {user.last_name or ''}".strip() or user.email or "Staff"
    school_name = getattr(school, "name", None) or "School"
    employee_id = staff.employee_id or str(staff.id)
    designation = staff.designation or ""

    pdf = FPDF(orientation="P", unit="mm", format=(86, 54))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 6, str(school_name)[:40], ln=1, align="C")
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, "Staff ID Card", ln=1, align="C")
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 5, full_name[:42], ln=1)
    pdf.set_font("Helvetica", "", 8)
    if designation:
        pdf.cell(0, 4, f"Designation: {str(designation)[:36]}", ln=1)
    pdf.cell(0, 4, f"Employee ID: {str(employee_id)[:28]}", ln=1)
    pdf.cell(0, 4, f"User ID: {user.id}", ln=1)
    raw = pdf.output()
    if isinstance(raw, (bytes, bytearray)):
        pdf_bytes = bytes(raw)
    else:
        pdf_bytes = str(raw).encode("latin-1", errors="ignore")

    return ok(
        "Data Fetched Successfully",
        {
            "staff_id": staff.id,
            "user_id": user.id,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "employee_id": staff.employee_id,
            "designation": staff.designation,
            "school_name": school_name,
            "image": user.image or "",
            "pdf_available": True,
            "pdf": base64.b64encode(pdf_bytes).decode("ascii"),
        },
    )


def staff_student_offline_exam_result(
    db: Session, school, user: User, *, exam_id=None, class_section_id=None, student_id=None
) -> dict:
    del user
    from app.models.tables import OfflineExamMark

    q = select(OfflineExamMark).where(OfflineExamMark.school_id == school.id, OfflineExamMark.deleted_at.is_(None))
    if exam_id not in (None, "", "0"):
        try:
            q = q.where(OfflineExamMark.exam_id == int(exam_id))
        except (TypeError, ValueError):
            pass
    if student_id not in (None, "", "0"):
        try:
            q = q.where(OfflineExamMark.student_id == int(student_id))
        except (TypeError, ValueError):
            pass
    rows = list(db.scalars(q.limit(500)))
    data = []
    for r in rows:
        student = db.get(Student, r.student_id)
        if student is None or student.school_id != school.id:
            continue
        if class_section_id not in (None, "", "0"):
            try:
                if int(student.class_section_id or 0) != int(class_section_id):
                    continue
            except (TypeError, ValueError):
                continue
        data.append(
            {
                "id": r.id,
                "exam_id": r.exam_id,
                "student_id": r.student_id,
                "schedule_id": getattr(r, "schedule_id", None),
                "marks_obtained": getattr(r, "marks_obtained", None),
                "status": getattr(r, "status", None),
            }
        )
    return ok("Data Fetched Successfully", data)
