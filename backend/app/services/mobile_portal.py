"""Laravel-shaped Student/Parent mobile portal adapters.

Wraps existing school services and ORM reads into the envelopes and field names
expected by the Flutter Student/Parent apps. No fake rows — empty DB ⇒ empty lists.
"""

from __future__ import annotations

import json
from typing import Any, Optional

from sqlalchemy import func, or_, select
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
    TeacherAssignment,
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


def _subject_payload(row: Subject | None, *, class_subject_id: int | None = None) -> dict:
    if row is None:
        return {}
    subject_type = getattr(row, "type", None) or "Theory"
    payload = {
        "id": row.id,
        "name": row.name,
        "code": getattr(row, "code", None),
        "bg_color": getattr(row, "bg_color", None) or "#000000",
        "image": getattr(row, "image", None) or "",
        "medium_id": getattr(row, "medium_id", None),
        "type": subject_type,
        "school_id": row.school_id,
        "name_with_type": f"{row.name} - {subject_type}" if row.name else subject_type,
    }
    if class_subject_id is not None:
        payload["class_subject_id"] = class_subject_id
    return payload


def _teacher_payload(user: User | None) -> dict | None:
    """Flutter ``Teacher.fromJson`` — UI uses ``full_name`` and optional ``mobile``."""
    if user is None:
        return None
    first = (user.first_name or "").strip()
    last = (user.last_name or "").strip()
    full_name = f"{first} {last}".strip() or first or last
    return {
        "id": user.id,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "country_code": getattr(user, "country_code", None),
        "mobile": user.mobile,
        "email": user.email,
        "gender": user.gender,
        "image": user.image or "",
        "dob": _dt(getattr(user, "dob", None)),
        "current_address": getattr(user, "current_address", None),
        "permanent_address": getattr(user, "permanent_address", None),
        "status": getattr(user, "status", None),
        "reset_request": getattr(user, "reset_request", None),
        "school_id": user.school_id,
        "created_at": _dt(getattr(user, "created_at", None)),
        "updated_at": _dt(getattr(user, "updated_at", None)),
        "full_name": full_name,
        "role": "Teacher",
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


def _notification_visible_to_user(row: Notification, user_id: int) -> bool:
    """School-wide rows stay visible. Targeted staff sends store user_ids."""
    raw = getattr(row, "audience_json", None)
    if not raw:
        return True
    try:
        import json

        data = json.loads(raw)
    except Exception:
        return True
    if not isinstance(data, dict):
        return True
    user_ids = data.get("user_ids")
    if not user_ids:
        return True
    try:
        allowed = {int(item) for item in user_ids}
    except (TypeError, ValueError):
        return False
    if int(user_id) in allowed:
        return True
    return str(getattr(row, "created_by", "") or "") == str(user_id)


def list_notifications(db: Session, school_id: int, user_id: int) -> dict:
    rows = [
        row
        for row in db.scalars(
            select(Notification)
            .where(
                Notification.school_id == school_id,
                Notification.deleted_at.is_(None),
                Notification.status == 1,
            )
            .order_by(Notification.id.desc())
            .limit(100)
        )
        if _notification_visible_to_user(row, user_id)
    ]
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
    """Flutter ClassRepository expects ``data.elective_subject_group``."""
    from app.services import mobile_flutter_compat as flutter_compat

    return flutter_compat.class_subjects_elective_groups(db, school, student)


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
    from app.services import mobile_flutter_compat as flutter_compat

    return flutter_compat.online_exam_list_flutter(db, school, user, page=page or 1)


def leave_settings(db: Session, school_id: int) -> dict:
    from app.services import mobile_flutter_compat as flutter_compat

    return flutter_compat.leave_settings_flutter(db, school_id)


def list_teachers_for_child(db: Session, school: School, student: Student) -> dict:
    """Return Flutter ``SubjectTeacher`` rows for the child's class section.

    Sources (real rows only, never invented):
    1. ``teacher_assignments`` for this class_section (+ session match or null session)
    2. Distinct ``class_timetable_entries`` teacher/subject pairs for the same section

    Flutter ``ParentRepository.fetchChildTeachers`` expects ``data`` to be a **list** of
    subject-teacher objects with nested ``teacher`` (incl. ``full_name``) and ``subject``
    (incl. ``name_with_type``). A flat teacher list causes parse failures.
    """
    if student.class_section_id is None:
        return ok("Data Fetched Successfully", [])

    link = db.get(ClassSection, student.class_section_id)
    class_id = link.class_id if link is not None and link.deleted_at is None else None

    class_subject_by_subject: dict[int, int] = {}
    if class_id is not None:
        for cs in db.scalars(
            select(ClassSubject).where(
                ClassSubject.school_id == school.id,
                ClassSubject.class_id == class_id,
                ClassSubject.deleted_at.is_(None),
            )
        ):
            class_subject_by_subject[cs.subject_id] = cs.id

    assignments = list(
        db.scalars(
            select(TeacherAssignment).where(
                TeacherAssignment.school_id == school.id,
                TeacherAssignment.class_section_id == student.class_section_id,
                TeacherAssignment.deleted_at.is_(None),
                or_(
                    TeacherAssignment.session_year_id.is_(None),
                    TeacherAssignment.session_year_id == student.session_year_id,
                ),
            )
        )
    )

    # Deduplicate by (teacher_user_id, subject_id); prefer assignment rows.
    seen: set[tuple[int, int]] = set()
    pairs: list[tuple[int, int, int | None, int | None]] = []
    # tuple: teacher_user_id, subject_id, row_id, class_subject_id
    for row in assignments:
        key = (row.teacher_user_id, row.subject_id)
        if key in seen:
            continue
        seen.add(key)
        pairs.append(
            (
                row.teacher_user_id,
                row.subject_id,
                row.id,
                class_subject_by_subject.get(row.subject_id),
            )
        )

    timetable_rows = list(
        db.scalars(
            select(ClassTimetableEntry).where(
                ClassTimetableEntry.school_id == school.id,
                ClassTimetableEntry.class_section_id == student.class_section_id,
                ClassTimetableEntry.session_year_id == student.session_year_id,
                ClassTimetableEntry.deleted_at.is_(None),
            )
        )
    )
    for row in timetable_rows:
        key = (row.teacher_user_id, row.subject_id)
        if key in seen:
            continue
        seen.add(key)
        pairs.append(
            (
                row.teacher_user_id,
                row.subject_id,
                row.id,
                class_subject_by_subject.get(row.subject_id),
            )
        )

    data: list[dict] = []
    for teacher_user_id, subject_id, row_id, class_subject_id in pairs:
        teacher_user = db.get(User, teacher_user_id)
        if teacher_user is None or teacher_user.deleted_at is not None:
            continue
        if teacher_user.school_id is not None and teacher_user.school_id != school.id:
            continue
        subject = db.get(Subject, subject_id)
        if subject is None or subject.deleted_at is not None:
            continue
        if school.id is not None and subject.school_id != school.id:
            continue
        subject_payload = _subject_payload(subject, class_subject_id=class_subject_id)
        data.append(
            {
                "id": row_id,
                "class_section_id": student.class_section_id,
                "subject_id": subject_id,
                "teacher_id": teacher_user_id,
                "class_subject_id": class_subject_id,
                "semester_id": None,
                "school_id": school.id,
                "subject_with_name": subject.name,
                "subject": subject_payload,
                "teacher": _teacher_payload(teacher_user),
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
    emailed = False
    targets = []
    if user.email:
        targets.append(user.email)
    if student.guardian_id:
        guardian = db.get(User, student.guardian_id)
        if guardian is not None and guardian.email:
            targets.append(guardian.email)
    if targets:
        from app.services.v1.mailer import send_mail

        body = (
            f"A password reset was requested for admission number {student.admission_no} "
            f"at {school.name}. Please contact the school office to complete the reset."
        )
        emailed = any(send_mail(addr, f"{school.name}: password reset request", body) for addr in dict.fromkeys(targets))
    if emailed:
        return ok("Request Send Successfully. Check the registered email, then contact the school if needed.")
    return ok("Request Send Successfully. Contact the school to complete password reset.")
