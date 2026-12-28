from __future__ import annotations

import json
from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, Form, Header, Query, Request
from sqlalchemy import extract, select
from sqlalchemy.orm import Session

from app.api.deps import central_db, require_guardian_user, require_staff_user, require_student_user, require_tenant_user
from app.core.responses import (
    INACTIVE_CHILD,
    INVALID_PASSWORD,
    INVALID_USER_DETAILS,
    VALIDATION_ERROR,
    fail,
    ok,
)
from app.core.security import hash_password, verify_password
from app.models.tables import (
    Announcement,
    Attendance,
    ClassSection,
    ClassSubject,
    Exam,
    School,
    SessionYear,
    Student,
    StudentElective,
    Subject,
    SystemSetting,
    User,
)
from app.services.mobile_auth import (
    default_session_year,
    find_school,
    guardian_user_resource,
    student_user_resource,
    user_roles,
    validation_error,
)
from app.services import mobile_portal as portal
from app.services.v1.school_academic_mgmt import _lazy_publish_announcement


def _dt(value):
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _guardian_payload(db: Session, guardian_id: int) -> Optional[dict]:
    guardian = db.get(User, guardian_id)
    if guardian is None:
        return None
    return {
        "id": guardian.id,
        "first_name": guardian.first_name,
        "last_name": guardian.last_name,
        "email": guardian.email,
        "mobile": guardian.mobile,
        "image": guardian.image,
        "occupation": guardian.occupation,
    }

router = APIRouter()

MINIMAL_LANGUAGES = [
    {
        "id": 1,
        "code": "en",
        "name": "English",
        "name_in_english": "English",
        "student_app_file": "",
        "staff_app_file": "",
        "web_file": "",
        "panel_file": "",
        "rtl": False,
        "image": "",
        "country_code": None,
    }
]

DEFAULT_LABELS = {
    "home": "Home",
    "profile": "Profile",
    "attendance": "Attendance",
    "assignments": "Assignments",
    "exams": "Exams",
    "announcements": "Announcements",
    "settings": "Settings",
    "logout": "Logout",
    "changePassword": "Change password",
    "submit": "Submit",
    "cancel": "Cancel",
}

# Maps Spatie-style role names → Staff Flutter module names (FEATURE_IDS keys).
# Kept in sync with eschool-saas-staff lib/utils/systemModulesAndPermissions.dart.
ROLE_FEATURES = {
    "Teacher": [
        "Attendance Management",
        "Timetable Management",
        "Lesson Management",
        "Assignment Management",
        "Exam Management",
        "Announcement Management",
        "Holiday Management",
        "Staff Leave Management",
        "Student Leave Management",
        "Chat Module",
        "ID Card - Certificate Generation",
        "Staff Attendance Management",
    ],
    "School Admin": [
        "Student Management",
        "Academics Management",
        "Teacher Management",
        "Holiday Management",
        "Timetable Management",
        "Attendance Management",
        "Exam Management",
        "Lesson Management",
        "Assignment Management",
        "Announcement Management",
        "Staff Management",
        "Expense Management",
        "Staff Leave Management",
        "Fees Management",
        "Gallery Management",
        "ID Card - Certificate Generation",
        "Chat Module",
        "Transport Management",
        "Staff Attendance Management",
        "Student Leave Management",
    ],
    "Staff": [
        "Attendance Management",
        "Announcement Management",
        "Holiday Management",
        "Staff Leave Management",
        "Staff Attendance Management",
        "Chat Module",
        "ID Card - Certificate Generation",
    ],
    "Driver": ["Transport Management", "Chat Module"],
}

# Laravel feature ids, which the Staff app checks as string keys of
# data.features (e.g. "8" = Attendance Management).
FEATURE_IDS = {
    "Student Management": 1,
    "Academics Management": 2,
    "Slider Management": 3,
    "Teacher Management": 4,
    "Holiday Management": 6,
    "Timetable Management": 7,
    "Attendance Management": 8,
    "Exam Management": 9,
    "Lesson Management": 10,
    "Assignment Management": 11,
    "Announcement Management": 12,
    "Staff Management": 13,
    "Expense Management": 14,
    "Staff Leave Management": 15,
    "Fees Management": 16,
    "Gallery Management": 17,
    "ID Card - Certificate Generation": 18,
    "Chat Module": 20,
    "Transport Management": 21,
    "Staff Attendance Management": 22,
    "Student Leave Management": 24,
}

ROLE_PERMISSIONS = {
    "Teacher": [
        "attendance-list",
        "timetable-list",
        "assignment-list",
        "assignment-create",
        "assignment-edit",
        "assignment-submission",
        "exam-list",
        "exam-upload-marks",
        "exam-result",
        "lesson-list",
        "lesson-create",
        "topic-list",
        "topic-create",
        "announcement-list",
        "announcement-create",
        "class-teacher",
        "student-list",
        "student-leave-list",
        "student-diary-list",
        "student-diary-create",
        "approve-leave",
        "staff-attendance-list",
    ],
    "School Admin": [
        "attendance-list",
        "timetable-list",
        "assignment-list",
        "exam-list",
        "exam-result",
        "fees-list",
        "fees-paid",
        "announcement-list",
        "announcement-create",
        "announcement-edit",
        "announcement-delete",
        "notification-list",
        "notification-create",
        "student-list",
        "staff-list",
        "teacher-list",
        "class-list",
        "session-year-list",
        "payroll-list",
        "payroll-create",
        "payroll-edit",
        "approve-leave",
        "student-leave-list",
        "staff-attendance-list",
        "staff-attendance-edit",
        "task-create",
        "task-edit",
        "task-assign",
    ],
    "Staff": [
        "attendance-list",
        "announcement-list",
        "staff-attendance-list",
        "student-leave-list",
    ],
    "Driver": ["transport-list"],
}


def _session_year_payload(row: SessionYear) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "default": row.default,
        "start_date": row.start_date.strftime("%d-%m-%Y") if row.start_date else None,
        "end_date": row.end_date.strftime("%d-%m-%Y") if row.end_date else None,
        "school_id": row.school_id,
        "created_at": _dt(row.created_at),
        "updated_at": _dt(row.updated_at),
        "deleted_at": _dt(getattr(row, "deleted_at", None)),
    }


def _system_settings_map(central: Session) -> Dict[str, str]:
    rows = central.scalars(select(SystemSetting)).all()
    return {row.name: row.data for row in rows}


def _student_for_user(db: Session, user: User) -> Optional[Student]:
    return db.scalar(
        select(Student).where(
            Student.user_id == user.id,
            Student.school_id == user.school_id,
            Student.deleted_at.is_(None),
        )
    )


def _guardian_child(db: Session, guardian: User, child_id: Optional[int]) -> Optional[Student]:
    """Accept the students-table id or the child's user id, via either guardian link."""
    if child_id is None or guardian.school_id is None:
        return None
    school = db.get(School, guardian.school_id)
    if school is None or school.deleted_at is not None:
        return None
    return portal.resolve_child_for_guardian(db, guardian, school, child_id)


def _is_elective_subject_type(subject: Subject | None) -> bool:
    if subject is None:
        return False
    raw = (subject.type or "").strip().lower()
    return raw in {"elective", "optional"}


def _subject_payload(row: Subject, *, class_id: int | None = None, class_subject_id: int | None = None) -> dict:
    """Laravel-shaped subject row.

    Flutter ``CoreSubject.fromJson`` requires ``pivot.class_id`` (see
    ``lib/data/models/coreSubject.dart``). Missing ``pivot`` crashes the dashboard.
    """
    payload = {
        "id": row.id,
        "name": row.name,
        "code": row.code,
        "bg_color": row.bg_color,
        "image": row.image,
        "medium_id": row.medium_id,
        "type": row.type,
        "school_id": row.school_id,
        "name_with_type": f"{row.name} - {row.type}" if row.name else row.type,
    }
    if class_subject_id is not None:
        payload["class_subject_id"] = class_subject_id
    # Always include pivot when class_id is known — never leave pivot null.
    if class_id is not None:
        payload["pivot"] = {
            "class_id": class_id,
            "subject_id": row.id,
            "class_subject_id": class_subject_id,
            "type": row.type,
        }
    return payload


def _elective_subject_item(
    subject: Subject, *, class_id: int, class_subject_id: int
) -> dict:
    """Flutter ``ElectiveSubject.fromJson`` reads ``class_subject.subject`` + ``class_subject_id``."""
    subject_payload = _subject_payload(
        subject, class_id=class_id, class_subject_id=class_subject_id
    )
    return {
        "class_subject_id": class_subject_id,
        "class_subject": {"subject": subject_payload},
    }


def _subjects_bundle(db: Session, school_id: Optional[int], student: Student | None = None) -> dict:
    """Return class-scoped subjects with Flutter elective-selection contract.

    Flutter navigation rule (``homeContainer.dart``):
    - ``doesClassHaveElectiveSubjects = (data.elective_subject != null)``
    - If that flag is true AND selected electives are empty → navigate to Select Subjects.

    Therefore:
    - **Omit** ``elective_subject`` when the class has no elective mappings (dashboard OK).
    - Include ``elective_subject: []`` only when electives exist but the student has not selected.
    - Include selected elective rows when ``student_electives`` has rows for this session.
    Never invent class_subjects / electives.
    """
    if student is None:
        return {"core_subject": []}

    link = db.get(ClassSection, student.class_section_id)
    if link is None or link.deleted_at is not None:
        return {"core_subject": []}

    maps = list(
        db.scalars(
            select(ClassSubject).where(
                ClassSubject.school_id == school_id,
                ClassSubject.class_id == link.class_id,
                ClassSubject.deleted_at.is_(None),
            )
        )
    )
    core: list[dict] = []
    elective_maps: list[tuple[ClassSubject, Subject]] = []
    for cs in maps:
        subject = db.get(Subject, cs.subject_id)
        if subject is None or subject.deleted_at is not None:
            continue
        if school_id is not None and subject.school_id != school_id:
            continue
        if _is_elective_subject_type(subject):
            elective_maps.append((cs, subject))
            continue
        core.append(
            _subject_payload(
                subject,
                class_id=link.class_id,
                class_subject_id=cs.id,
            )
        )

    bundle: dict = {"core_subject": core}

    # No elective subjects mapped for this class → omit key so Flutter skips Select Subjects.
    if not elective_maps:
        return bundle

    selected = list(
        db.scalars(
            select(StudentElective).where(
                StudentElective.school_id == school_id,
                StudentElective.student_id == student.id,
                StudentElective.session_year_id == student.session_year_id,
                StudentElective.deleted_at.is_(None),
            )
        )
    )
    if not selected:
        # Electives exist; student has not chosen → empty list forces Select Subjects (correct).
        bundle["elective_subject"] = []
        return bundle

    selected_ids = {row.subject_id for row in selected}
    elective_items: list[dict] = []
    for cs, subject in elective_maps:
        if subject.id not in selected_ids:
            continue
        elective_items.append(
            _elective_subject_item(
                subject, class_id=link.class_id, class_subject_id=cs.id
            )
        )
    bundle["elective_subject"] = elective_items
    return bundle


def _attendance_payload(row: Attendance) -> dict:
    return {
        "id": row.id,
        "class_section_id": row.class_section_id,
        "student_id": row.student_id,
        "session_year_id": row.session_year_id,
        "type": row.type,
        "date": row.date.isoformat() if row.date else None,
        "remark": row.remark,
        "school_id": row.school_id,
    }


def _exam_payload(row: Exam, session_year_name: Optional[str] = None) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "description": row.description,
        "publish": row.publish,
        "session_year": session_year_name,
        "exam_starting_date": None,
        "exam_ending_date": None,
        "exam_status": 0,
    }


def _announcement_payload(row: Announcement) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "description": row.description,
        "session_year_id": row.session_year_id,
        "school_id": row.school_id,
        "created_at": _dt(row.created_at),
        "updated_at": _dt(row.updated_at),
        "file": [],
    }


def _audience_matches(audience_json: str | None, role: str) -> bool:
    """Portal recipients: published rows for ``all`` or matching audience role."""
    if not audience_json:
        return True
    try:
        data = json.loads(audience_json)
    except (TypeError, ValueError):
        return True
    if not isinstance(data, list) or not data:
        return True
    normalized = {str(x).strip().lower() for x in data}
    if "all" in normalized:
        return True
    return role in normalized


def _portal_announcements(
    db: Session, school_id: int, *, role: str, session_year_id: int | None
) -> list[Announcement]:
    q = select(Announcement).where(
        Announcement.school_id == school_id,
        Announcement.deleted_at.is_(None),
    )
    if session_year_id is not None:
        q = q.where(Announcement.session_year_id == session_year_id)
    rows = list(db.scalars(q.order_by(Announcement.id.desc())))
    dirty = False
    visible: list[Announcement] = []
    for row in rows:
        before = row.status
        _lazy_publish_announcement(db, row)
        if row.status != before:
            dirty = True
        if row.status != "published":
            continue
        if not _audience_matches(getattr(row, "audience_json", None), role):
            continue
        visible.append(row)
    if dirty:
        db.commit()
    return visible


def _paginate(items: List[dict], page: int = 1, per_page: int = 15) -> dict:
    total = len(items)
    last_page = max(1, (total + per_page - 1) // per_page) if total else 1
    page = max(1, page)
    start = (page - 1) * per_page
    chunk = items[start : start + per_page]
    return {
        "current_page": page,
        "data": chunk,
        "per_page": per_page,
        "total": total,
        "last_page": last_page,
        "from": start + 1 if chunk else None,
        "to": start + len(chunk) if chunk else None,
    }


def _school_settings_bootstrap(db: Session, user: User, school: School) -> dict:
    sy = default_session_year(db, school.id)
    return {
        "school_id": user.school_id or school.id,
        "session_year": None if sy is None else _session_year_payload(sy),
        "semester": None,
        "settings": {
            "school_name": school.name,
            "school_tagline": school.tagline or "",
            "horizontal_logo": school.logo or "",
            "privacy_policy": "",
            "terms_condition": "",
            "refund_cancellation": "",
            "about_us": "",
            "contact_us": "",
        },
        "features": {},
        "payment_gateway": [],
    }


def _attendance_bundle(
    db: Session,
    student_user_id: int,
    school_id: int,
    month: Optional[int],
    year: Optional[int],
) -> dict:
    sy = default_session_year(db, school_id)
    q = select(Attendance).where(Attendance.student_id == student_user_id)
    if sy is not None:
        q = q.where(Attendance.session_year_id == sy.id)
    if month is not None:
        q = q.where(extract("month", Attendance.date) == month)
    if year is not None:
        q = q.where(extract("year", Attendance.date) == year)
    rows = list(db.scalars(q))
    return {
        "attendance": [_attendance_payload(r) for r in rows],
        "holidays": [],
        "session_year": None if sy is None else _session_year_payload(sy),
    }


def _exams_for_class(db: Session, class_id: Optional[int], school_id: int) -> List[dict]:
    sy = default_session_year(db, school_id)
    q = select(Exam).where(Exam.school_id == school_id, Exam.deleted_at.is_(None))
    if class_id is not None:
        q = q.where(Exam.class_id == class_id)
    if sy is not None:
        q = q.where(Exam.session_year_id == sy.id)
    rows = list(db.scalars(q.order_by(Exam.id.desc())))
    sy_name = sy.name if sy else None
    return [_exam_payload(r, sy_name) for r in rows]


def _class_id_for_student(db: Session, student: Student) -> Optional[int]:
    from app.models.tables import ClassSection

    cs = db.get(ClassSection, student.class_section_id)
    return None if cs is None else cs.class_id


# --- Public / lightly authenticated common routes ---


@router.get("/settings")
async def get_settings(
    type: Optional[str] = Query(default=None),
    central: Session = Depends(central_db),
):
    allowed = {
        "student_parent_privacy_policy",
        "teacher_staff_privacy_policy",
        "student_terms_condition",
        "teacher_terms_condition",
        "contact_us",
        "about_us",
        "app_settings",
        "fees_settings",
        "terms_condition",
        "privacy_policy",
    }
    if not type or type not in allowed:
        return validation_error("The type field is required.")
    settings = _system_settings_map(central)
    if type == "app_settings":
        data = {
            "app_link": settings.get("app_link", ""),
            "ios_app_link": settings.get("ios_app_link", ""),
            "app_version": settings.get("app_version", ""),
            "ios_app_version": settings.get("ios_app_version", ""),
            "force_app_update": settings.get("force_app_update", ""),
            "app_maintenance": settings.get("app_maintenance", ""),
            "system_maintenance": settings.get("web_maintenance", "0"),
            "teacher_app_link": settings.get("teacher_app_link", ""),
            "teacher_ios_app_link": settings.get("teacher_ios_app_link", ""),
            "teacher_app_version": settings.get("teacher_app_version", ""),
            "teacher_ios_app_version": settings.get("teacher_ios_app_version", ""),
            "teacher_force_app_update": settings.get("teacher_force_app_update", ""),
            "teacher_app_maintenance": settings.get("teacher_app_maintenance", ""),
            "tagline": settings.get("tag_line", ""),
            "title": settings.get("system_name", ""),
        }
    else:
        data = settings.get(type, "")
    return ok("Data Fetched Successfully", data)


@router.get("/school-settings")
async def school_settings(
    type: Optional[str] = Query(default=None),
    child_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    if type:
        allowed = {"privacy_policy", "terms_condition", "refund_cancellation", "about_us", "contact_us"}
        if type not in allowed:
            return validation_error("The selected type is invalid.")
        bootstrap = _school_settings_bootstrap(db, user, school)
        return ok("Data Fetched Successfully", bootstrap["settings"].get(type, ""))
    return ok("Settings Fetched Successfully.", _school_settings_bootstrap(db, user, school))


@router.get("/student/school-settings")
async def student_school_settings(
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    return ok("Settings Fetched Successfully.", _school_settings_bootstrap(db, user, school))


@router.get("/get-languages")
async def get_languages():
    return ok("Data Fetched Successfully", MINIMAL_LANGUAGES)


@router.post("/set-languages")
async def set_languages(
    language_code: Optional[str] = Form(default=None),
    type: Optional[str] = Form(default=None),
):
    if not language_code:
        return ok("Data Fetched Successfully", MINIMAL_LANGUAGES)
    lang = next((l for l in MINIMAL_LANGUAGES if l["code"] == language_code), None)
    if lang is None:
        return fail("Language not found", code=404)
    data = dict(lang)
    data["file_name"] = dict(DEFAULT_LABELS)
    data["type"] = type or "student"
    return ok("Data Fetched Successfully", data)


@router.get("/holidays")
async def holidays(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, _user, school = tenant
    return portal.list_holidays(db, school.id)


@router.get("/notifications")
async def notifications(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    return portal.list_notifications(db, school.id, user.id)


@router.get("/gallery")
async def gallery(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, _user, school = tenant
    return portal.list_gallery(db, school.id)


@router.get("/session-years")
async def session_years(
    child_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    school_id = school.id
    if child_id is not None:
        # Only a child linked to this guardian; any other student id is refused.
        child = _guardian_child(db, user, child_id)
        if child is None:
            return validation_error("Invalid child selected.")
        school_id = child.school_id
    rows = list(
        db.scalars(
            select(SessionYear).where(
                SessionYear.school_id == school_id,
                SessionYear.deleted_at.is_(None),
            )
        )
    )
    return ok("Session Year Fetched Successfully", [_session_year_payload(r) for r in rows])


@router.get("/school-details")
async def school_details(
    school_code: Optional[str] = Header(default=None, alias="school-code"),
    central: Session = Depends(central_db),
):
    if not school_code:
        return fail("Unauthenticated", code=400)
    school = find_school(central, school_code)
    if school is None:
        return fail("Invalid school code", code=400)
    return ok(
        "Data Fetched Successfully",
        {
            "school_name": school.name,
            "school_tagline": school.tagline or "",
            "school_logo": school.logo or "",
            "school_images": [],
        },
    )


@router.get("/staff/features-permission")
async def staff_features_permission(
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, _school = tenant
    roles = user_roles(db, user.id)
    features: List[str] = []
    permissions: List[str] = []
    for role in roles:
        features.extend(ROLE_FEATURES.get(role, []))
        permissions.extend(ROLE_PERMISSIONS.get(role, []))
    # de-dupe preserving order
    features = list(dict.fromkeys(features))
    permissions = list(dict.fromkeys(permissions))
    # Laravel shape: features is an object {"<feature id>": "<feature name>"},
    # never a list or null; the Staff app parses it with Map.from().
    feature_map = {
        str(FEATURE_IDS[name]): name for name in features if name in FEATURE_IDS
    }
    return ok(
        "Data Fetched Successfully",
        {"features": feature_map, "permissions": permissions},
    )


@router.post("/change-password")
async def change_password(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, _school = tenant
    form = await request.form()
    current = form.get("current_password") or form.get("old_password")
    new_password = form.get("new_password")
    confirm = form.get("new_confirm_password") or form.get("confirm_password") or form.get("confirm")
    if not current:
        return validation_error("The current password field is required.")
    if not new_password:
        return validation_error("The new password field is required.")
    if len(str(new_password)) < 6:
        return validation_error("The new password must be at least 6 characters.")
    if confirm is not None and str(confirm) != str(new_password):
        return validation_error("The new confirm password and new password must match.")
    if not verify_password(str(current), user.password):
        return fail("Invalid Password", code=INVALID_PASSWORD)
    user.password = hash_password(str(new_password))
    db.commit()
    return ok("Password Changed successfully.")


@router.post("/forgot-password")
async def forgot_password(
    request: Request,
    central: Session = Depends(central_db),
):
    form = await request.form()
    school_code = form.get("school_code")
    email = form.get("email")
    gr_no = form.get("gr_no")
    dob = form.get("dob")
    if not school_code:
        return fail("Unauthenticated", code=VALIDATION_ERROR)
    school = find_school(central, str(school_code))
    if school is None or school.deleted_at is not None or school.installed != 1:
        return fail("Invalid school code", code=VALIDATION_ERROR)
    db = central
    user = None
    if email:
        user = db.scalar(
            select(User).where(User.email == str(email), User.school_id == school.id)
        )
    elif gr_no and dob:
        student = db.scalar(
            select(Student).where(
                Student.admission_no == str(gr_no),
                Student.school_id == school.id,
                Student.deleted_at.is_(None),
            )
        )
        if student is not None:
            candidate = db.get(User, student.user_id)
            if candidate is not None and candidate.dob and candidate.dob.isoformat() == str(dob):
                user = candidate
            elif candidate is not None:
                # Accept when dob not stored in mirror for local/dev flows
                if candidate.dob is None or candidate.dob.isoformat() == str(dob):
                    user = candidate
    else:
        return validation_error("Email or GR number with date of birth is required.")
    if user is None:
        # Avoid account enumeration: same generic message as success path when email used.
        if email:
            return ok(
                "If the account exists, a password reset request was recorded. Contact the school if email delivery is unavailable."
            )
        return fail("Invalid user Details", code=INVALID_USER_DETAILS)
    if hasattr(user, "reset_request"):
        user.reset_request = 1
        db.commit()
    emailed = False
    if user.email:
        from app.services.v1.mailer import send_mail

        emailed = send_mail(
            user.email,
            f"{school.name}: password reset request",
            f"A password reset was requested for {user.email} at {school.name}. "
            "Please contact the school office to complete the reset.",
        )
    if emailed:
        return ok("Request Send Successfully. Check the registered email, then contact the school if needed.")
    return ok(
        "Password reset request recorded. Contact the school administration to complete the reset."
        if email
        else "Request Send Successfully"
    )


# --- Student routes ---


@router.get("/student/get-profile-data")
async def student_profile(
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    student = _student_for_user(db, user)
    if student is None:
        return fail("Unauthenticated.", code=401)
    data = student_user_resource(db, user, student, school, extra_data={"fcm_id": user.fcm_id})
    data["extra_details"] = []
    return ok("Data Fetched Successfully", data)


@router.get("/student/subjects")
async def student_subjects(
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    student = _student_for_user(db, user)
    if student is None:
        return fail("Unauthenticated.", code=401)
    return ok(
        "Student Subject Fetched Successfully.",
        _subjects_bundle(db, school.id, student),
    )


@router.get("/student/timetable")
async def student_timetable(
    day: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    student = _student_for_user(db, user)
    if student is None:
        return fail("Unauthenticated.", code=401)
    return portal.list_timetable_slots(db, school, student, day=day)


@router.get("/student/attendance")
async def student_attendance(
    month: Optional[int] = Query(default=None),
    year: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    student = _student_for_user(db, user)
    if student is None:
        return fail("Unauthenticated.", code=401)
    data = _attendance_bundle(db, student.id, school.id, month, year)
    return ok("Attendance Details Fetched Successfully", data)


@router.get("/student/assignments")
async def student_assignments(
    page: Optional[int] = Query(default=1),
    is_submitted: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    return portal.list_assignments_for_student(
        db, school, user, page=page or 1, is_submitted=is_submitted
    )


@router.get("/student/get-exam-list")
async def student_exam_list(
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    student = _student_for_user(db, user)
    class_id = _class_id_for_student(db, student) if student else None
    return ok("", _exams_for_class(db, class_id, school.id))


@router.get("/student/announcements")
async def student_announcements(
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    sy = default_session_year(db, school.id)
    rows = _portal_announcements(
        db, school.id, role="students", session_year_id=sy.id if sy else None
    )
    items = [_announcement_payload(r) for r in rows]
    return ok("Announcement Details Fetched Successfully", _paginate(items, page=page or 1))


@router.get("/student/guradian-details")
async def student_guardian_details(
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, _school = tenant
    student = _student_for_user(db, user)
    if student is None:
        return fail("Unauthenticated.", code=401)
    guardian = _guardian_payload(db, student.guardian_id) or {}
    return ok("Guardian Details Fetched Successfully", {"guardian": guardian})


# --- Parent routes ---


@router.get("/parent/get-data")
async def parent_get_data(
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    sy = default_session_year(db, school.id)
    children = portal.guardian_children(db, user, school.id)
    if sy is not None:
        children = [child for child in children if child.session_year_id == sy.id]
    data = guardian_user_resource(db, user, school, children, extra_data={"fcm_id": user.fcm_id})
    return ok("Parent Data Fetched Successfully", data)


@router.get("/parent/subjects")
async def parent_subjects(
    child_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    if child_id is None:
        return validation_error("The child id field is required.")
    child = _guardian_child(db, user, child_id)
    if child is None:
        return fail("Child's Account is not Active.Contact School Support", code=INACTIVE_CHILD)
    return ok(
        "Student Subject Fetched Successfully.",
        _subjects_bundle(db, school.id, child),
    )


@router.get("/parent/attendance")
async def parent_attendance(
    child_id: Optional[int] = Query(default=None),
    month: Optional[int] = Query(default=None),
    year: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    if child_id is None:
        return validation_error("The child id field is required.")
    child = _guardian_child(db, user, child_id)
    if child is None:
        return fail("Child's Account is not Active.Contact School Support", code=INACTIVE_CHILD)
    data = _attendance_bundle(db, child.id, school.id, month, year)
    return ok("Attendance Details Fetched Successfully", data)


@router.get("/parent/get-exam-list")
async def parent_exam_list(
    child_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    if child_id is None:
        return validation_error("The child id field is required.")
    child = _guardian_child(db, user, child_id)
    if child is None:
        return fail("Child's Account is not Active.Contact School Support", code=INACTIVE_CHILD)
    class_id = _class_id_for_student(db, child)
    return ok("", _exams_for_class(db, class_id, school.id))


@router.get("/parent/announcements")
async def parent_announcements(
    child_id: Optional[int] = Query(default=None),
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    if child_id is not None:
        child = _guardian_child(db, user, child_id)
        if child is None:
            return fail("Child's Account is not Active.Contact School Support", code=INACTIVE_CHILD)
    sy = default_session_year(db, school.id)
    rows = _portal_announcements(
        db, school.id, role="parents", session_year_id=sy.id if sy else None
    )
    items = [_announcement_payload(r) for r in rows]
    return ok("Announcement Details Fetched Successfully", _paginate(items, page=page or 1))


@router.get("/parent/school-settings")
async def parent_school_settings(
    child_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    if child_id is None:
        return validation_error("The child id field is required.")
    child = _guardian_child(db, user, child_id)
    if child is None:
        return fail("Child's Account is not Active. Contact School Support", code=INACTIVE_CHILD)
    data = _school_settings_bootstrap(db, user, school)
    return ok("Settings Fetched Successfully.", data)
