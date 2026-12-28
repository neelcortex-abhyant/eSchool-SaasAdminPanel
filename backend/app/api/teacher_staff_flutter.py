"""Laravel-compatible Teacher/Staff/Driver Flutter routes.

Registered before ``stubs`` so real adapters take precedence.
Reuses ``mobile_teacher_staff_compat`` + existing ERP services.
"""

from __future__ import annotations

from typing import Any, Optional, Tuple

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import require_staff_user, require_teacher_user, require_tenant_user
from app.api.downloads import download_response
from app.core.responses import fail, ok
from app.models.tables import School, User
from app.services import mobile_teacher_staff_compat as compat
from app.services.mobile_auth import validation_error
from app.services.v1.school_academics import AcademicError

router = APIRouter(tags=["teacher-staff-flutter"])


async def _body(request: Request) -> dict[str, Any]:
    """Parse Flutter Dio FormData / JSON into a plain dict.

    Multipart files are kept under ``_uploads`` as
    ``{field: [{"filename", "content_type", "data"}, ...]}`` so lesson /
    assignment / profile adapters can store them via document_storage.
    """
    ctype = (request.headers.get("content-type") or "").lower()
    if "application/json" in ctype:
        try:
            payload = await request.json()
            return payload if isinstance(payload, dict) else {}
        except Exception:
            return {}
    try:
        form = await request.form()
    except Exception:
        return {}
    out: dict[str, Any] = {}
    uploads: dict[str, list[dict[str, Any]]] = {}
    for key in form.keys():
        values = form.getlist(key)
        scalars: list[Any] = []
        for val in values:
            if hasattr(val, "filename") and hasattr(val, "read"):
                try:
                    data = await val.read()
                except Exception:
                    data = b""
                if not data:
                    continue
                uploads.setdefault(key, []).append(
                    {
                        "filename": getattr(val, "filename", None),
                        "content_type": getattr(val, "content_type", None),
                        "data": data,
                    }
                )
                continue
            scalars.append(val)
        if len(scalars) == 1:
            out[key] = scalars[0]
        elif len(scalars) > 1:
            out[key] = scalars
    if uploads:
        out["_uploads"] = uploads
    return out


def _pdf(render, filename: str):
    """The PDF, or the app's usual error envelope."""
    try:
        return download_response(render(), "application/pdf", filename)
    except AcademicError as exc:
        return fail(str(exc.detail), code=exc.status_code)


def _page(value: Any, default: int = 1) -> int:
    try:
        return max(1, int(value or default))
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Teacher academics
# ---------------------------------------------------------------------------


@router.get("/teacher/subjects")
async def teacher_subjects(
    class_section_id: Optional[str] = Query(default=None),
    teacher_id: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.teacher_subjects(
        db, school, user, class_section_id=class_section_id, teacher_id=teacher_id or user.id
    )


@router.get("/teacher/teacher_timetable")
async def teacher_timetable(
    type: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.teacher_timetable(db, school, user, type_filter=type)


@router.get("/teacher/student-list")
async def teacher_student_list(
    class_section_id: Optional[str] = Query(default=None),
    page: Optional[int] = Query(default=1),
    paginate: Optional[str] = Query(default="1"),
    search: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.teacher_student_list(
        db,
        school,
        user,
        class_section_id=class_section_id,
        page=_page(page),
        paginate=paginate,
        search=search,
    )


@router.get("/teacher/class-detail")
@router.post("/teacher/class-detail")
async def teacher_class_detail(
    request: Request,
    class_id: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    body = await _body(request) if request.method.upper() == "POST" else {}
    return compat.teacher_class_detail(
        db, school, user, class_id=body.get("class_id") or class_id
    )


# --- Lessons ---


@router.get("/teacher/get-lesson")
async def get_lesson(
    class_section_id: Optional[str] = Query(default=None),
    class_subject_id: Optional[str] = Query(default=None),
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.get_lessons(
        db,
        school,
        user,
        class_section_id=class_section_id,
        class_subject_id=class_subject_id,
        page=_page(page),
    )


@router.post("/teacher/create-lesson")
async def create_lesson(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.create_lesson(db, school, user, await _body(request))


@router.post("/teacher/update-lesson")
async def update_lesson(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.update_lesson(db, school, user, await _body(request))


@router.post("/teacher/delete-lesson")
async def delete_lesson(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.delete_lesson(db, school, user, await _body(request))


# --- Topics ---


@router.get("/teacher/get-topic")
async def get_topic(
    lesson_id: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.get_topics(db, school, user, lesson_id=lesson_id)


@router.post("/teacher/create-topic")
async def create_topic(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.create_topic(db, school, user, await _body(request))


@router.post("/teacher/update-topic")
async def update_topic(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.update_topic(db, school, user, await _body(request))


@router.post("/teacher/delete-topic")
async def delete_topic(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.delete_topic(db, school, user, await _body(request))


# --- Assignments / homework ---


@router.get("/teacher/get-assignment")
async def get_assignment(
    class_section_id: Optional[str] = Query(default=None),
    class_subject_id: Optional[str] = Query(default=None),
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.get_assignments(
        db,
        school,
        user,
        class_section_id=class_section_id,
        class_subject_id=class_subject_id,
        page=_page(page),
    )


@router.post("/teacher/create-assignment")
async def create_assignment(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.create_assignment(db, school, user, await _body(request))


@router.post("/teacher/update-assignment")
async def update_assignment(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.update_assignment(db, school, user, await _body(request))


@router.post("/teacher/delete-assignment")
async def delete_assignment(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.delete_assignment(db, school, user, await _body(request))


@router.get("/teacher/get-assignment-submission")
async def get_assignment_submission(
    assignment_id: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.get_assignment_submissions(db, school, user, assignment_id=assignment_id)


@router.post("/teacher/update-assignment-submission")
async def update_assignment_submission(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.update_assignment_submission(db, school, user, await _body(request))


# --- Attendance ---


@router.get("/teacher/get-attendance")
async def get_attendance(
    class_section_id: Optional[str] = Query(default=None),
    date: Optional[str] = Query(default=None),
    type: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.get_attendance(
        db, school, user, class_section_id=class_section_id, date_str=date, type_filter=type
    )


@router.post("/teacher/submit-attendance")
async def submit_attendance(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.submit_attendance(db, school, user, await _body(request))


# --- Exams ---


@router.get("/teacher/get-exam-list")
async def get_exam_list(
    class_section_id: Optional[str] = Query(default=None),
    medium_id: Optional[str] = Query(default=None),
    session_year_id: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.get_exam_list(
        db,
        school,
        user,
        class_section_id=class_section_id,
        medium_id=medium_id,
        session_year_id=session_year_id,
    )


@router.post("/teacher/submit-exam-marks/subject")
async def submit_exam_marks(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    body = await _body(request)
    return compat.submit_exam_marks(
        db,
        school,
        user,
        exam_id=body.get("exam_id"),
        class_subject_id=body.get("class_subject_id"),
        status=body.get("status"),
        marks_body=body,
    )


# --- Online classes ---


@router.get("/teacher/online-classes/subject-classes")
async def online_class_subjects(
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.online_class_subjects(db, school, user)


@router.get("/teacher/online-classes/periods")
async def online_class_periods(
    subject_teacher_id: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.online_class_periods(db, school, user, subject_teacher_id=subject_teacher_id)


@router.post("/teacher/online-classes")
async def create_online_class(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.create_online_class(db, school, user, await _body(request))


@router.post("/teacher/online-classes/update")
async def update_online_class(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.update_online_class(db, school, user, await _body(request))


@router.post("/teacher/online-classes/delete")
async def delete_online_class(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.delete_online_class(db, school, user, await _body(request))


# --- Teacher diary ---


@router.get("/teacher/diary-categories")
async def teacher_diary_categories(
    type: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, _user, school = tenant
    return compat.teacher_diary_categories(db, school, type_filter=type)


@router.post("/teacher/create-diary-category")
async def create_diary_category(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, _user, school = tenant
    return compat.create_diary_category(db, school, await _body(request))


@router.post("/teacher/update-diary-category")
async def update_diary_category(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, _user, school = tenant
    return compat.update_diary_category(db, school, await _body(request))


@router.post("/teacher/delete-diary-category")
async def delete_diary_category(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, _user, school = tenant
    return compat.delete_diary_category(db, school, await _body(request))


@router.post("/teacher/create-diary")
async def create_diary(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    return compat.create_diary(db, school, user, await _body(request))


@router.post("/teacher/delete-diary")
async def delete_diary(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, _user, school = tenant
    return compat.delete_diary(db, school, await _body(request))


# --- Announcements (teacher + staff) ---


@router.get("/teacher/get-announcement")
@router.get("/staff/get-announcement")
async def get_announcement(
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, _user, school = tenant
    return compat.list_announcements(db, school, page=_page(page))


@router.post("/teacher/send-announcement")
@router.post("/staff/send-announcement")
async def send_announcement(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.create_announcement(db, school, user, await _body(request))


@router.post("/teacher/update-announcement")
@router.post("/staff/update-announcement")
async def update_announcement(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.update_announcement(db, school, user, await _body(request))


@router.post("/teacher/delete-announcement")
@router.post("/staff/delete-announcement")
async def delete_announcement(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.delete_announcement(db, school, user, await _body(request))


# --- Profile ---


@router.post("/update-profile")
async def update_profile(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    return compat.update_profile(db, school, user, await _body(request))


# ---------------------------------------------------------------------------
# Staff operations
# ---------------------------------------------------------------------------


@router.get("/staff/my-payroll")
async def my_payroll(
    session_year_id: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.my_payroll(db, school, user, session_year_id=session_year_id)


@router.get("/staff/payroll-year")
async def payroll_year(
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.payroll_years(db, school, user)


@router.get("/staff/payroll-slip")
async def payroll_slip(
    id: Optional[str] = Query(default=None),
    slip_id: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return _pdf(
        lambda: compat.payroll_slip_pdf(db, school, user, slip_id=slip_id or id), "payslip.pdf"
    )


@router.get("/staff/payroll-staff-list")
async def payroll_staff_list(
    month: Optional[str] = Query(default=None),
    year: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.payroll_staff_list(db, school, user, month=month, year=year)


@router.post("/staff/payroll-create")
async def payroll_create(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.payroll_create(db, school, user, await _body(request))


@router.get("/staff/allowances-deductions")
async def allowances_deductions(
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.allowances_deductions(db, school, user)


# --- QR attendance ---


@router.get("/staff/qr-attendance/config")
async def qr_config(
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.qr_config(db, school, user)


@router.get("/staff/qr-attendance/today")
async def qr_today(
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.qr_today(db, school, user)


@router.post("/staff/qr-attendance/punch")
async def qr_punch(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.qr_punch(db, school, user, await _body(request))


@router.get("/staff/qr-attendance/my-attendance")
async def qr_my_attendance(
    from_date: Optional[str] = Query(default=None),
    to_date: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.qr_my_attendance(db, school, user, from_date=from_date, to_date=to_date)


@router.get("/staff/qr-attendance/punches")
async def qr_punches(
    date: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.qr_punches(db, school, user, date_str=date)


# --- Tasks ---


@router.get("/staff/tasks")
async def list_tasks(
    page: Optional[int] = Query(default=1),
    type: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    user_id: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.list_tasks(
        db, school, user, page=_page(page), type=type, status=status, user_id=user_id
    )


@router.post("/staff/tasks")
async def create_task(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.create_task(db, school, user, await _body(request))


@router.post("/staff/tasks/update")
async def update_task(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.update_task(db, school, user, await _body(request))


@router.post("/staff/tasks/delete")
async def delete_task(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.delete_task(db, school, user, await _body(request))


@router.post("/staff/tasks/status")
async def task_status(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.task_status(db, school, user, await _body(request))


@router.get("/staff/users-role-wise")
async def users_role_wise(
    page: Optional[int] = Query(default=1),
    role_name: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.users_role_wise(
        db, school, user, page=_page(page), role_name=role_name, search=search
    )


# --- Staff attendance ---


@router.get("/staff/staff-attendance")
async def staff_attendance(
    date: Optional[str] = Query(default=None),
    class_section_id: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    mode: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    del mode
    db, user, school = tenant
    if not date:
        return validation_error("date is required.")
    return compat.staff_attendance_list(
        db, school, user, date_str=date, class_section_id=class_section_id, search=search
    )


@router.post("/staff/staff-attendance-store")
async def staff_attendance_store(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.staff_attendance_store(db, school, user, await _body(request))


@router.get("/staff/attendance")
async def staff_self_attendance(
    month: Optional[str] = Query(default=None),
    year: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    """Personal staff attendance history (empty when no rows)."""
    db, user, school = tenant
    return compat.my_staff_attendance(db, school, user, month=month, year=year)


# --- Student leave (staff review) ---


@router.get("/staff/student-leave")
async def staff_student_leave(
    status: Optional[str] = Query(default=None),
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.staff_student_leaves(db, school, user, status=status, page=_page(page))


@router.post("/staff/student-leave/update-status")
async def staff_student_leave_status(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.staff_update_student_leave_status(db, school, user, await _body(request))


# Timetable aliases used by staff app
@router.get("/staff/teacher-timetable")
async def staff_teacher_timetable(
    type: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.teacher_timetable(db, school, user, type_filter=type)


@router.get("/staff/class-timetable")
async def staff_class_timetable(
    class_section_id: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    # Reuse teacher timetable filtered by class when available
    result = compat.teacher_timetable(db, school, user, type_filter=None)
    if class_section_id and isinstance(result.get("data"), list):
        try:
            cs = int(class_section_id)
            result["data"] = [r for r in result["data"] if int(r.get("class_section_id") or 0) == cs]
        except (TypeError, ValueError):
            pass
    return result


# ---------------------------------------------------------------------------
# Driver helpers
# ---------------------------------------------------------------------------


@router.get("/driver-helpr/dashboard")
async def driver_dashboard(
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.driver_dashboard(db, school, user)


@router.get("/driver-helpr/get-trips")
async def driver_get_trips(
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.driver_get_trips(db, school, user, page=page)


@router.get("/driver-helpr/get-vehicle-details")
async def driver_vehicle_details(
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.driver_vehicle_details(db, school, user)


@router.post("/driver-helpr/trip/start-end")
async def driver_start_end(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.driver_start_end_trip(db, school, user, await _body(request))


# Study material file stubs: soft-delete / update via lesson material helpers
@router.post("/teacher/delete-file")
async def delete_file(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    body = await _body(request)
    if "lesson_id" not in body and body.get("id"):
        body = {**body, "lesson_id": body.get("id")}
    return compat.delete_lesson(db, school, user, body)


@router.post("/teacher/update-file")
async def update_file(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_teacher_user),
):
    db, user, school = tenant
    body = await _body(request)
    if "lesson_id" not in body and body.get("id"):
        body = {**body, "lesson_id": body.get("id"), "name": body.get("name") or body.get("title")}
    return compat.update_lesson(db, school, user, body)


# --- Additional staff Flutter reads ---


@router.get("/staff/roles")
async def staff_roles(
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.staff_roles(db, school, user)


@router.get("/staff/users")
async def staff_users(
    search: Optional[str] = Query(default=None),
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.staff_users_search(db, school, user, search=search, page=_page(page))


@router.get("/staff/staffs")
async def staff_staffs(
    search: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.staff_staffs_list(db, school, user, search=search)


@router.get("/staff/get-fees")
async def staff_get_fees(
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.staff_get_fees(db, school, user)


@router.get("/staff/fees-paid-list")
async def staff_fees_paid_list(
    fees_id: Optional[str] = Query(default=None),
    class_section_id: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.staff_fees_paid_list(
        db, school, user, fees_id=fees_id, class_section_id=class_section_id
    )


@router.get("/staff/student/attendance")
async def staff_student_attendance(
    class_section_id: Optional[str] = Query(default=None),
    date: Optional[str] = Query(default=None),
    page: Optional[int] = Query(default=1),
    status: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.staff_student_attendance(
        db,
        school,
        user,
        class_section_id=class_section_id,
        date_str=date,
        page=_page(page),
        status=status,
    )


@router.get("/staff/id-card")
async def staff_id_card(
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.staff_id_card(db, school, user)


@router.get("/staff/student-offline-exam-result")
async def staff_student_offline_exam_result(
    exam_id: Optional[str] = Query(default=None),
    class_section_id: Optional[str] = Query(default=None),
    student_id: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return compat.staff_student_offline_exam_result(
        db,
        school,
        user,
        exam_id=exam_id,
        class_section_id=class_section_id,
        student_id=student_id,
    )


@router.get("/staff/student-fees-receipt")
async def staff_student_fees_receipt(
    payment_id: Optional[str] = Query(default=None),
    id: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    return _pdf(
        lambda: compat.student_fee_receipt_pdf(db, school, user, payment_id=payment_id or id),
        "fee-receipt.pdf",
    )


# ---------------------------------------------------------------------------
# Staff-app routes previously served only by contract stubs
# ---------------------------------------------------------------------------


@router.get("/staff/leave-request")
async def staff_leave_requests(
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    from app.services import mobile_staff_gaps as gaps

    return gaps.list_leave_requests(db, school, user)


@router.post("/staff/leave-approve")
async def staff_leave_approve(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    from app.services import mobile_staff_gaps as gaps

    return gaps.decide_leave(db, school, user, await _body(request))


@router.get("/staff-leaves-details")
async def staff_leaves_details(
    session_year_id: Optional[int] = Query(default=None),
    staff_id: Optional[int] = Query(default=None),
    month: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    from app.services import mobile_staff_gaps as gaps

    if session_year_id is None or staff_id is None:
        return fail("Session year and staff are required.", code=102)
    return gaps.user_leave_details(
        db,
        school,
        user,
        staff_id=staff_id,
        session_year_id=session_year_id,
        month=month,
    )


@router.post("/staff/notification")
async def staff_send_notification(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    from app.services import mobile_staff_gaps as gaps

    return gaps.send_staff_notification(db, school, user, await _body(request))


@router.post("/staff/notification-delete")
async def staff_delete_notification(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    from app.services import mobile_staff_gaps as gaps

    return gaps.delete_staff_notification(db, school, user, await _body(request))


@router.post("/users-by-role")
async def users_by_role(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, _user, school = tenant
    from app.services import mobile_staff_gaps as gaps

    return gaps.users_by_role(db, school, await _body(request))


@router.get("/transport/expense/categories/list")
async def transport_expense_categories(
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, _user, school = tenant
    from app.services import mobile_staff_gaps as gaps

    return gaps.list_expense_categories(db, school)


@router.post("/create-transportation-expense")
async def create_transportation_expense(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    from app.services import mobile_staff_gaps as gaps

    return gaps.create_transport_expense(db, school, user, await _body(request))


@router.get("/get-transportation-expense")
async def get_transportation_expense(
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, _user, school = tenant
    from app.services import mobile_staff_gaps as gaps

    return gaps.list_transport_expenses(db, school)


@router.post("/transportation/trip/location")
async def transportation_trip_location(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    from app.services import mobile_staff_gaps as gaps

    return gaps.record_trip_location(db, school, user, await _body(request))


@router.post("/transport/attendance/create")
async def transport_attendance_create(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    from app.services import mobile_staff_gaps as gaps

    return gaps.create_transport_attendance(db, school, user, await _body(request))


@router.post("/staff/student/update")
async def staff_update_student(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    from app.services import mobile_staff_gaps as gaps

    return gaps.update_managed_student(db, school, user, await _body(request))


@router.post("/staff/teacher/update")
async def staff_update_teacher(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    from app.services import mobile_staff_gaps as gaps

    return gaps.update_managed_teacher(db, school, user, await _body(request))


@router.post("/staff/staff/update")
async def staff_update_staff(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_staff_user),
):
    db, user, school = tenant
    from app.services import mobile_staff_gaps as gaps

    return gaps.update_managed_staff(db, school, user, await _body(request))
