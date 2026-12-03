"""Laravel-shaped Student/Parent mobile portal adapters.

Wraps existing school services and ORM reads into the envelopes and field names
expected by the Flutter Student/Parent apps. No fake rows — empty DB ⇒ empty lists.
"""

from __future__ import annotations

import json
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.responses import INVALID_USER_DETAILS, VALIDATION_ERROR, fail, ok
from app.models.tables import (
    ClassSection,
    ClassSubject,
    ClassTimetableEntry,
    Holiday,
    Notification,
    School,
    SchoolGalleryItem,
    SchoolLeaveSetting,
    SchoolSlider,
    Student,
    StudentGuardian,
    Subject,
    User,
)
from app.services.mobile_auth import find_school, validation_error
from app.services.v1 import school_homework as homework_svc
from app.services.v1 import school_offline_exams as offline_exams_svc
from app.services.v1 import school_online_assessments as online_svc
from app.services.v1 import school_study_materials as materials_svc
from app.services.v1 import school_timetable as timetable_svc
from app.services.v1.school_academics import AcademicError


def _dt(value: Any) -> Any:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _subject_payload(row: Subject | None) -> dict:
    if row is None:
        return {}
    return {
        "id": row.id,
        "name": row.name,
        "code": getattr(row, "code", None),
        "bg_color": getattr(row, "bg_color", None) or "#000000",
        "image": getattr(row, "image", None) or "",
        "medium_id": getattr(row, "medium_id", None),
        "type": getattr(row, "type", None) or "Theory",
        "school_id": row.school_id,
    }


def guardian_children(db: Session, guardian: User, school_id: int) -> list[Student]:
    """Prefer multi-guardian links; fall back to legacy students.guardian_id."""
    via_table = list(
        db.scalars(
            select(Student)
            .join(StudentGuardian, StudentGuardian.student_id == Student.id)
            .where(
                StudentGuardian.guardian_user_id == guardian.id,
                StudentGuardian.deleted_at.is_(None),
                Student.school_id == school_id,
                Student.deleted_at.is_(None),
            )
        )
    )
    if via_table:
        return via_table
    return list(
        db.scalars(
            select(Student).where(
                Student.guardian_id == guardian.id,
                Student.school_id == school_id,
                Student.deleted_at.is_(None),
            )
        )
    )


def resolve_child_for_guardian(
    db: Session, guardian: User, school: School, child_id: int | None
) -> Student | None:
    if child_id is None:
        return None
    children = guardian_children(db, guardian, school.id)
    for child in children:
        if child.id == child_id or child.user_id == child_id:
            child_user = db.get(User, child.user_id)
            if child_user is None or child_user.deleted_at is not None or child_user.status != 1:
                return None
            return child
    return None


def student_for_user(db: Session, user: User, school_id: int) -> Student | None:
    return db.scalar(
        select(Student).where(
            Student.user_id == user.id,
            Student.school_id == school_id,
            Student.deleted_at.is_(None),
        )
    )


def _paginate(items: list, page: int = 1, per_page: int = 15) -> dict:
    page = max(1, page)
    per_page = max(1, min(per_page, 50))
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


def _laravel_assignment(db: Session, hw_item: dict, school_id: int) -> dict:
    """Map internal homework item → Flutter Assignment.fromJson shape."""
    subject = db.get(Subject, hw_item.get("subject_id")) if hw_item.get("subject_id") else None
    sub = hw_item.get("my_submission") or {}
    status_map = {"pending": -1, "submitted": 1, "late": 1, "graded": 2}
    asg_status = status_map.get(hw_item.get("my_submission_status") or "pending", -1)
    due = hw_item.get("deadline_at") or ""
    created = hw_item.get("created_at") or ""
    submission = {
        "id": sub.get("id") or 0,
        "assignment_id": hw_item.get("id"),
        "student_id": sub.get("student_id") or 0,
        "session_year_id": hw_item.get("session_year_id") or 0,
        "feedback": sub.get("feedback") or "",
        "status": asg_status if sub else -1,
        "created_at": sub.get("submitted_at") or sub.get("created_at") or created,
        "created_at_original": sub.get("submitted_at") or sub.get("created_at") or "",
        "updated_at": sub.get("updated_at") or "",
        "points": int(sub.get("marks") or sub.get("score") or 0)
        if sub.get("marks") is not None or sub.get("score") is not None
        else 0,
        "file": sub.get("attachments") or [],
    }
    return {
        "id": hw_item.get("id"),
        "class_section_id": hw_item.get("class_section_id"),
        "class_subject_id": hw_item.get("subject_id"),
        "name": hw_item.get("title") or "",
        "instructions": hw_item.get("instructions") or "",
        "due_date": due,
        "due_date_original": due,
        "points": int(hw_item.get("max_marks") or 0),
        "resubmission": 1 if hw_item.get("allow_late") else 0,
        "extra_days_for_resubmission": 0,
        "session_year_id": hw_item.get("session_year_id"),
        "school_id": school_id,
        "created_at": created,
        "created_at_original": created,
        "file": hw_item.get("attachments") or [],
        "submission": submission if sub else {},
        "class_subject": {"subject": _subject_payload(subject)},
    }


def list_assignments_for_student(
    db: Session, school: School, user: User, *, page: int = 1, is_submitted: int | None = None
) -> dict:
    try:
        envelope = homework_svc.list_student_homework(
            db, school.id, user, page=1, page_size=200, subject_id=None, status_filter=None
        )
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    items = envelope.get("items") or envelope.get("data") or []
    if isinstance(items, dict):
        items = items.get("data") or items.get("items") or []
    mapped = [_laravel_assignment(db, item, school.id) for item in items]
    if is_submitted is not None:
        if int(is_submitted) == 1:
            mapped = [a for a in mapped if (a.get("submission") or {}).get("id")]
        elif int(is_submitted) == 0:
            mapped = [a for a in mapped if not (a.get("submission") or {}).get("id")]
    return ok("Data Fetched Successfully", _paginate(mapped, page=page or 1))


def submit_assignment_for_student(db: Session, school: School, user: User, body: dict) -> dict:
    assignment_id = body.get("assignment_id")
    try:
        assignment_id = int(assignment_id)
    except (TypeError, ValueError):
        return validation_error("The assignment id field is required.")
    text = body.get("text_response") or body.get("add_url") or None
    try:
        result = homework_svc.submit_homework(
            db,
            school.id,
            user,
            assignment_id,
            {"text_response": text, "attachments": None},
        )
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    # Flutter expects data as a list of submissions.
    return ok("Assignment submitted successfully", [result])


def list_timetable_slots(
    db: Session, school: School, student: Student, *, day: str | None = None
) -> dict:
    try:
        weekly = timetable_svc.weekly_timetable(
            db,
            school.id,
            session_year_id=student.session_year_id,
            class_section_id=student.class_section_id,
            branch_id=getattr(student, "branch_id", None),
        )
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    slots: list[dict] = []
    for day_block in weekly.get("days") or []:
        day_name = day_block.get("day") or ""
        if day and day_name.lower() != day.lower():
            continue
        # Flutter TimetableSlot expects title-case weekday names (e.g. Monday).
        day_label = day_name[:1].upper() + day_name[1:] if day_name else ""
        for entry in day_block.get("entries") or []:
            subject = db.get(Subject, entry.get("subject_id")) if entry.get("subject_id") else None
            slots.append(
                {
                    "id": entry.get("id"),
                    "start_time": entry.get("start_time") or "",
                    "end_time": entry.get("end_time") or "",
                    "day": day_label,
                    "subject": _subject_payload(subject),
                    "teacher_id": entry.get("teacher_user_id"),
                    "teacher_first_name": (entry.get("teacher_name") or "").split(" ")[0]
                    if entry.get("teacher_name")
                    else "",
                    "teacher_last_name": " ".join((entry.get("teacher_name") or "").split(" ")[1:])
                    if entry.get("teacher_name")
                    else "",
                    "note": entry.get("note") or "",
                    "class_section_id": entry.get("class_section_id"),
                }
            )
    return ok("Timetable Fetched Successfully", slots)


def list_holidays(db: Session, school_id: int) -> dict:
    rows = list(
        db.scalars(
            select(Holiday)
            .where(Holiday.school_id == school_id, Holiday.deleted_at.is_(None))
            .order_by(Holiday.holiday_date.asc())
        )
    )
    data = [
        {
            "id": r.id,
            "title": r.title,
            "date": _dt(r.holiday_date),
            "end_date": _dt(r.end_date),
            "description": r.description or "",
            "school_id": r.school_id,
        }
        for r in rows
    ]
    return ok("Holidays Fetched Successfully", data)


def list_gallery(db: Session, school_id: int) -> dict:
    rows = list(
        db.scalars(
            select(SchoolGalleryItem)
            .where(SchoolGalleryItem.school_id == school_id, SchoolGalleryItem.deleted_at.is_(None))
            .order_by(SchoolGalleryItem.sort_order.asc(), SchoolGalleryItem.id.asc())
        )
    )
    data = [
        {
            "id": r.id,
            "title": r.title,
            "thumbnail": r.image_url or "",
            "image": r.image_url or "",
            "school_id": r.school_id,
        }
        for r in rows
    ]
    return ok("Data Fetched Successfully", data)


def list_notifications(db: Session, school_id: int, user_id: int) -> dict:
    del user_id  # platform notifications are school-scoped (no per-user column)
    rows = list(
        db.scalars(
            select(Notification)
            .where(
                Notification.school_id == school_id,
                Notification.deleted_at.is_(None),
                Notification.status == 1,
            )
            .order_by(Notification.id.desc())
            .limit(100)
        )
    )
    data = [
        {
            "id": r.id,
            "title": r.title or "",
            "message": r.body or "",
            "type": r.delivery or "",
            "created_at": _dt(r.created_at),
        }
        for r in rows
    ]
    return ok("Data Fetched Successfully", data)


def list_sliders(db: Session, school_id: int) -> dict:
    rows = list(
        db.scalars(
            select(SchoolSlider)
            .where(
                SchoolSlider.school_id == school_id,
                SchoolSlider.deleted_at.is_(None),
                SchoolSlider.status == 1,
            )
            .order_by(SchoolSlider.sort_order.asc(), SchoolSlider.id.asc())
        )
    )
    data = [
        {
            "id": r.id,
            "image": r.image_url or "",
            "link": r.link_url or "",
            "title": r.title,
            "school_id": r.school_id,
        }
        for r in rows
    ]
    return ok("Data Fetched Successfully", data)


def list_lessons_for_student(
    db: Session, school: School, user: User, *, subject_id: int | None = None
) -> dict:
    """Study materials grouped as lessons (no separate Lesson ORM)."""
    try:
        envelope = materials_svc.list_student_materials(
            db,
            school.id,
            user,
            page=1,
            page_size=200,
            subject_id=subject_id,
            resource_type=None,
            chapter=None,
            topic=None,
            q="",
        )
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    items = envelope.get("items") or envelope.get("data") or []
    if isinstance(items, dict):
        items = items.get("data") or items.get("items") or []
    # Group by chapter (lesson name).
    by_chapter: dict[str, list] = {}
    for item in items:
        chapter = (item.get("chapter") or item.get("title") or "General").strip() or "General"
        by_chapter.setdefault(chapter, []).append(item)
    lessons = []
    for idx, (chapter, mats) in enumerate(by_chapter.items(), start=1):
        first = mats[0]
        lessons.append(
            {
                "id": first.get("id") or idx,
                "name": chapter,
                "description": first.get("description") or "",
                "class_section_id": first.get("class_section_id"),
                "class_subject_id": first.get("subject_id"),
                "topics": [
                    {
                        "id": m.get("id"),
                        "name": m.get("topic") or m.get("title") or "",
                        "description": m.get("description") or "",
                        "file": [
                            {
                                "id": m.get("id"),
                                "type": m.get("resource_type") or "file",
                                "file_url": m.get("file_url") or m.get("url") or "",
                                "file_name": m.get("title") or "",
                            }
                        ]
                        if m.get("id")
                        else [],
                    }
                    for m in mats
                ],
            }
        )
    return ok("Data Fetched Successfully", lessons)


def list_lesson_topics(
    db: Session, school: School, user: User, *, lesson_id: int | None = None
) -> dict:
    # lesson_id is often a material/chapter id from list_lessons; return materials for student.
    try:
        envelope = materials_svc.list_student_materials(
            db,
            school.id,
            user,
            page=1,
            page_size=200,
            subject_id=None,
            resource_type=None,
            chapter=None,
            topic=None,
            q="",
        )
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    items = envelope.get("items") or envelope.get("data") or []
    if isinstance(items, dict):
        items = items.get("data") or items.get("items") or []
    if lesson_id is not None:
        # Keep materials that match lesson id OR share chapter with that material.
        anchor = next((m for m in items if m.get("id") == lesson_id), None)
        if anchor is not None:
            chapter = anchor.get("chapter")
            if chapter:
                items = [m for m in items if m.get("chapter") == chapter]
            else:
                items = [anchor]
        else:
            items = [m for m in items if m.get("id") == lesson_id]
    topics = [
        {
            "id": m.get("id"),
            "name": m.get("topic") or m.get("title") or "",
            "description": m.get("description") or "",
            "lesson_id": lesson_id or m.get("id"),
            "file": [
                {
                    "id": m.get("id"),
                    "type": m.get("resource_type") or "file",
                    "file_url": m.get("file_url") or m.get("url") or "",
                    "file_name": m.get("title") or "",
                }
            ],
        }
        for m in items
    ]
    return ok("Data Fetched Successfully", topics)


def list_class_subjects(db: Session, school: School, student: Student) -> dict:
    link = db.get(ClassSection, student.class_section_id)
    if link is None:
        return ok("Data Fetched Successfully", [])
    rows = list(
        db.scalars(
            select(ClassSubject).where(
                ClassSubject.school_id == school.id,
                ClassSubject.class_id == link.class_id,
                ClassSubject.deleted_at.is_(None),
            )
        )
    )
    data = []
    for cs in rows:
        subject = db.get(Subject, cs.subject_id)
        payload = _subject_payload(subject)
        payload["class_subject_id"] = cs.id
        data.append(
            {
                "id": cs.id,
                "class_id": cs.class_id,
                "subject_id": cs.subject_id,
                "subject": payload,
            }
        )
    return ok("Data Fetched Successfully", data)


def exam_marks_for_student(db: Session, school: School, user: User, *, page: int = 1) -> dict:
    try:
        envelope = offline_exams_svc.list_student_exams(
            db, school.id, user, page=page or 1, page_size=20
        )
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    items = envelope.get("items") or envelope.get("data") or []
    if isinstance(items, dict):
        items = items.get("data") or items.get("items") or []
    # Enrich with result when published result exists.
    enriched = []
    for exam in items:
        exam_id = exam.get("id")
        row = dict(exam)
        if exam_id:
            try:
                result = offline_exams_svc.get_student_result(db, school.id, user, int(exam_id))
                row["result"] = result
            except AcademicError:
                row["result"] = None
        enriched.append(row)
    return ok("Data Fetched Successfully", _paginate(enriched, page=page or 1))


def exam_details(db: Session, school: School, user: User, exam_id: int) -> dict:
    try:
        result = offline_exams_svc.get_student_result(db, school.id, user, exam_id)
    except AcademicError as exc:
        # Details without marks still useful — return exam list item only.
        try:
            envelope = offline_exams_svc.list_student_exams(
                db, school.id, user, page=1, page_size=200
            )
        except AcademicError as exc2:
            return fail(exc2.detail, code=exc2.status_code)
        items = envelope.get("items") or envelope.get("data") or []
        if isinstance(items, dict):
            items = items.get("data") or items.get("items") or []
        match = next((e for e in items if e.get("id") == exam_id), None)
        if match is None:
            return fail(exc.detail, code=exc.status_code)
        return ok("Data Fetched Successfully", match)
    return ok("Data Fetched Successfully", result)


def online_exam_list(db: Session, school: School, user: User, *, page: int = 1) -> dict:
    try:
        envelope = online_svc.list_student_assessments(
            db, school.id, user, page=page or 1, page_size=20
        )
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    items = envelope.get("items") or envelope.get("data") or []
    if isinstance(items, dict):
        items = items.get("data") or items.get("items") or []
    return ok("Data Fetched Successfully", _paginate(items, page=page or 1))


def leave_settings(db: Session, school_id: int) -> dict:
    row = db.scalar(
        select(SchoolLeaveSetting).where(
            SchoolLeaveSetting.school_id == school_id,
            SchoolLeaveSetting.deleted_at.is_(None),
        )
    )
    policy: dict = {}
    if row and row.policy_json:
        try:
            loaded = json.loads(row.policy_json)
            if isinstance(loaded, dict):
                policy = loaded
        except json.JSONDecodeError:
            policy = {}
    data = {
        "id": row.id if row else None,
        "school_id": school_id,
        "notes": row.notes if row else None,
        "holiday": policy.get("holiday") or policy.get("holidays") or [],
        "session_year": policy.get("session_year"),
        "weekly_off": policy.get("weekly_off") or policy.get("week_off") or [],
    }
    return ok("Data Fetched Successfully", data)


def list_teachers_for_child(db: Session, school: School, student: Student) -> dict:
    """Teachers assigned via class timetable entries for the child's section."""
    teacher_ids = list(
        db.scalars(
            select(ClassTimetableEntry.teacher_user_id)
            .where(
                ClassTimetableEntry.school_id == school.id,
                ClassTimetableEntry.class_section_id == student.class_section_id,
                ClassTimetableEntry.session_year_id == student.session_year_id,
                ClassTimetableEntry.deleted_at.is_(None),
                ClassTimetableEntry.teacher_user_id.is_not(None),
            )
            .distinct()
        )
    )
    data = []
    for tid in teacher_ids:
        user = db.get(User, tid)
        if user is None or user.deleted_at is not None:
            continue
        data.append(
            {
                "id": user.id,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "email": user.email,
                "mobile": user.mobile,
                "image": user.image,
            }
        )
    return ok("Data Fetched Successfully", data)


def student_forgot_password(db: Session, *, school_code: str, gr_no: str, dob: str) -> dict:
    school = find_school(db, school_code.strip().upper() if school_code else "")
    if school is None:
        # try as-is
        school = find_school(db, school_code)
    if school is None or school.deleted_at is not None or school.installed != 1:
        return fail("Invalid school code", code=VALIDATION_ERROR)
    student = db.scalar(
        select(Student).where(
            func.lower(func.btrim(Student.admission_no)) == str(gr_no).strip().lower(),
            Student.school_id == school.id,
            Student.deleted_at.is_(None),
        )
    )
    if student is None:
        return fail("Invalid user Details", code=INVALID_USER_DETAILS)
    user = db.get(User, student.user_id)
    if user is None or user.school_id != school.id:
        return fail("Invalid user Details", code=INVALID_USER_DETAILS)
    if user.dob is not None and user.dob.isoformat() != str(dob):
        return fail("Invalid user Details", code=INVALID_USER_DETAILS)
    if hasattr(user, "reset_request"):
        user.reset_request = 1
        db.commit()
    return ok("Request Send Successfully")
