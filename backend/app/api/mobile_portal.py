"""Student/Parent Flutter-compatible portal routes (Laravel path names).

Registered before contract stubs so these implementations take precedence.
"""

from __future__ import annotations

from typing import Optional, Tuple

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import (
    central_db,
    require_guardian_user,
    require_student_user,
    require_tenant_user,
    tenant_student,
)
from sqlalchemy import or_, select

from app.core.responses import INACTIVE_CHILD, fail, ok
from app.models.tables import School, Staff, TransportVehicle, User
from app.services import mobile_flutter_compat as flutter
from app.services import mobile_portal as portal
from app.services.mobile_auth import (
    NON_STAFF_ROLES,
    is_staff,
    normalize_school_code,
    student_user_resource,
    user_roles,
    validation_error,
)
from app.services.v1.school_academics import AcademicError
from app.services.v1 import school_messaging as messaging

router = APIRouter(tags=["mobile-portal"])


def _is_staff_only(db: Session, user: User) -> bool:
    """Staff-app account (teacher, admin, driver, staff) with no student/parent role."""
    roles = user_roles(db, user.id)
    return is_staff(roles) and not roles.intersection(NON_STAFF_ROLES)


def _staff_not_allowed() -> dict:
    """A staff token on a student/parent-only route.

    The caller is authenticated, so this is 403 rather than 401: the staff app
    treats any code-401 reply as an expired session and signs the user out.
    """
    return fail("Unauthorized Access", code=403)


def _staff_vehicle_assignment(db: Session, school: School, user: User) -> dict:
    """Staff-app shape: data is "assigned" or "false" (Laravel string status)."""
    staff_id = db.scalar(
        select(Staff.id).where(Staff.user_id == user.id, Staff.school_id == school.id)
    )
    assigned = staff_id is not None and db.scalar(
        select(TransportVehicle.id).where(
            TransportVehicle.school_id == school.id,
            TransportVehicle.deleted_at.is_(None),
            TransportVehicle.status == 1,
            or_(
                TransportVehicle.driver_staff_id == staff_id,
                TransportVehicle.helper_staff_id == staff_id,
            ),
        ).limit(1)
    ) is not None
    return ok("Data Fetched Successfully", "assigned" if assigned else "false")


def _child_or_fail(db, user, school, child_id: int | None):
    if child_id is None:
        return None, validation_error("The child id field is required.")
    child = portal.resolve_child_for_guardian(db, user, school, int(child_id))
    if child is None:
        return None, fail(
            "Child's Account is not Active.Contact School Support",
            code=INACTIVE_CHILD,
        )
    return child, None


# --- Auth / password ---


@router.post("/student/forgot-password")
async def student_forgot_password(
    request: Request,
    central: Session = Depends(central_db),
):
    form = await request.form()
    school_code = str(form.get("school_code") or "")
    gr_no = str(form.get("gr_no") or form.get("gr_number") or "")
    dob = str(form.get("dob") or "")
    if not school_code:
        return validation_error("The school code is required.")
    if not gr_no or not dob:
        return validation_error("GR number with date of birth is required.")
    return portal.student_forgot_password(
        central,
        school_code=normalize_school_code(school_code),
        gr_no=gr_no,
        dob=dob,
    )


# --- Student ---


@router.get("/student/class-subjects")
async def student_class_subjects(
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    student = portal.student_for_user(db, user, school.id)
    if student is None:
        return fail("Unauthenticated.", code=401)
    return portal.list_class_subjects(db, school, student)


@router.get("/student/lessons")
async def student_lessons(
    class_subject_id: Optional[int] = Query(default=None),
    subject_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    sid = subject_id or class_subject_id
    return portal.list_lessons_for_student(db, school, user, subject_id=sid)


@router.get("/student/lesson-topics")
async def student_lesson_topics(
    lesson_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    return portal.list_lesson_topics(db, school, user, lesson_id=lesson_id)


@router.get("/student/exam-marks")
async def student_exam_marks(
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    return portal.exam_marks_for_student(db, school, user, page=page or 1)


@router.get("/student/get-exam-details")
async def student_get_exam_details(
    exam_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    if exam_id is None:
        return validation_error("The exam id field is required.")
    db, user, school = tenant
    return portal.exam_details(db, school, user, int(exam_id))


@router.get("/student/get-online-exam-list")
async def student_online_exam_list(
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    return portal.online_exam_list(db, school, user, page=page or 1)


@router.get("/student/sliders")
@router.get("/student/web-sliders")
async def student_sliders(
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, _user, school = tenant
    return portal.list_sliders(db, school.id)


@router.post("/student/submit-assignment")
async def student_submit_assignment(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    form = await request.form()
    body = {k: form.get(k) for k in form.keys()}
    return portal.submit_assignment_for_student(db, school, user, body)


# --- Parent ---


@router.get("/parent/timetable")
async def parent_timetable(
    child_id: Optional[int] = Query(default=None),
    day: Optional[str] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    return portal.list_timetable_slots(db, school, child, day=day)


@router.get("/parent/assignments")
async def parent_assignments(
    child_id: Optional[int] = Query(default=None),
    page: Optional[int] = Query(default=1),
    is_submitted: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    child_user = db.get(User, child.user_id)
    if child_user is None:
        return fail("Child's Account is not Active.Contact School Support", code=INACTIVE_CHILD)
    return portal.list_assignments_for_student(
        db, school, child_user, page=page or 1, is_submitted=is_submitted
    )


@router.get("/parent/lessons")
async def parent_lessons(
    child_id: Optional[int] = Query(default=None),
    class_subject_id: Optional[int] = Query(default=None),
    subject_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    child_user = db.get(User, child.user_id)
    if child_user is None:
        return fail("Child's Account is not Active.Contact School Support", code=INACTIVE_CHILD)
    return portal.list_lessons_for_student(
        db, school, child_user, subject_id=subject_id or class_subject_id
    )


@router.get("/parent/lesson-topics")
async def parent_lesson_topics(
    child_id: Optional[int] = Query(default=None),
    lesson_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    child_user = db.get(User, child.user_id)
    if child_user is None:
        return fail("Child's Account is not Active.Contact School Support", code=INACTIVE_CHILD)
    return portal.list_lesson_topics(db, school, child_user, lesson_id=lesson_id)


@router.get("/parent/exam-marks")
async def parent_exam_marks(
    child_id: Optional[int] = Query(default=None),
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    child_user = db.get(User, child.user_id)
    if child_user is None:
        return fail("Child's Account is not Active.Contact School Support", code=INACTIVE_CHILD)
    return portal.exam_marks_for_student(db, school, child_user, page=page or 1)


@router.get("/parent/get-exam-details")
async def parent_get_exam_details(
    child_id: Optional[int] = Query(default=None),
    exam_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    if exam_id is None:
        return validation_error("The exam id field is required.")
    db, user, school = tenant
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    child_user = db.get(User, child.user_id)
    if child_user is None:
        return fail("Child's Account is not Active.Contact School Support", code=INACTIVE_CHILD)
    return portal.exam_details(db, school, child_user, int(exam_id))


@router.get("/parent/get-child-profile-data")
async def parent_child_profile(
    child_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    child_user = db.get(User, child.user_id)
    if child_user is None:
        return fail("Child's Account is not Active.Contact School Support", code=INACTIVE_CHILD)
    data = student_user_resource(
        db, child_user, child, school, extra_data={"fcm_id": child_user.fcm_id}
    )
    return ok("Data Fetched Successfully", data)


@router.get("/parent/sliders")
async def parent_sliders(
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, _user, school = tenant
    return portal.list_sliders(db, school.id)


@router.post("/class-section/teachers")
async def class_section_teachers(
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    """Teachers the student website can start a chat with: those of the student's own class."""
    db, user, school = tenant
    return portal.list_class_teachers(db, school, tenant_student(db, user, school))


@router.get("/teachers")
async def teachers_for_child(
    child_id: Optional[int] = Query(default=None),
    student_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    """Flutter Teachers screen (student + parent).

    - ParentRepository always calls ``GET /api/teachers?student_id=<id>``.
    - Student app navigates here with the logged-in profile id (Laravel user id).
    - Parent app passes a child id (student row id or child user id).

    Must accept student tokens (not guardian-only) and return SubjectTeacher-shaped
    rows (or ``[]``), never Unauthorized / non-list ``data``.
    """
    db, user, school = tenant
    target_id = child_id if child_id is not None else student_id
    roles = user_roles(db, user.id)

    if "Guardian" in roles or "Parent" in roles:
        child, err = _child_or_fail(db, user, school, target_id)
        if err is not None:
            return err
        return portal.list_teachers_for_child(db, school, child)

    student = tenant_student(db, user, school)
    if student is None:
        return fail("Unauthorized Access")
    # Student may only request their own teachers (profile id is user.id).
    if target_id is not None and int(target_id) not in {
        int(student.id),
        int(student.user_id),
        int(user.id),
    }:
        return fail("Unauthorized Access")
    return portal.list_teachers_for_child(db, school, student)


@router.get("/leave-settings")
async def get_leave_settings(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, _user, school = tenant
    return portal.leave_settings(db, school.id)


def _pdf(payload: bytes, filename: str) -> Response:
    return Response(
        content=payload,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _as_int_list(raw) -> list[int]:
    if raw is None:
        return []
    if isinstance(raw, list):
        out = []
        for x in raw:
            try:
                out.append(int(x))
            except (TypeError, ValueError):
                continue
        return out
    try:
        return [int(raw)]
    except (TypeError, ValueError):
        return []


# --- Online exam workflow (Flutter legacy paths) ---


@router.get("/student/get-online-exam-questions")
async def student_online_exam_questions(
    exam_id: Optional[int] = Query(default=None),
    exam_key: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    if exam_id is None:
        return validation_error("The exam id field is required.")
    db, user, school = tenant
    return flutter.online_exam_questions(db, school, user, int(exam_id), exam_key)


@router.post("/student/submit-online-exam-answers")
async def student_submit_online_exam_answers(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        body = await request.json()
        if not isinstance(body, dict):
            body = {}
    else:
        form = await request.form()
        body = {k: form.get(k) for k in form.keys()}
        # answers_data may arrive as JSON string
        import json

        raw = body.get("answers_data")
        if isinstance(raw, str):
            try:
                body["answers_data"] = json.loads(raw)
            except json.JSONDecodeError:
                pass
    return flutter.submit_online_exam_answers(db, school, user, body)


@router.get("/student/get-online-exam-result-list")
async def student_online_exam_result_list(
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    return flutter.online_exam_results(db, school, user, page=page or 1)


@router.get("/student/get-online-exam-result")
async def student_online_exam_result(
    online_exam_id: Optional[int] = Query(default=None),
    exam_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    eid = online_exam_id or exam_id
    if eid is None:
        return validation_error("The online exam id field is required.")
    return flutter.online_exam_results(db, school, user, exam_id=int(eid))


@router.get("/student/get-online-exam-report")
async def student_online_exam_report(
    online_exam_id: Optional[int] = Query(default=None),
    exam_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    eid = online_exam_id or exam_id
    if eid is None:
        return validation_error("The online exam id field is required.")
    return flutter.online_exam_results(db, school, user, exam_id=int(eid))


@router.get("/parent/get-online-exam-list")
async def parent_online_exam_list(
    child_id: Optional[int] = Query(default=None),
    page: Optional[int] = Query(default=1),
    class_subject_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    child_user = db.get(User, child.user_id)
    if child_user is None:
        return fail("Child's Account is not Active.Contact School Support", code=INACTIVE_CHILD)
    return flutter.online_exam_list_flutter(
        db, school, child_user, page=page or 1, class_subject_id=class_subject_id
    )


@router.get("/parent/get-online-exam-result-list")
async def parent_online_exam_result_list(
    child_id: Optional[int] = Query(default=None),
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    child_user = db.get(User, child.user_id)
    if child_user is None:
        return fail("Child's Account is not Active.Contact School Support", code=INACTIVE_CHILD)
    return flutter.online_exam_results(db, school, child_user, page=page or 1)


@router.get("/parent/get-online-exam-result")
async def parent_online_exam_result(
    child_id: Optional[int] = Query(default=None),
    online_exam_id: Optional[int] = Query(default=None),
    exam_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    child_user = db.get(User, child.user_id)
    if child_user is None:
        return fail("Child's Account is not Active.Contact School Support", code=INACTIVE_CHILD)
    eid = online_exam_id or exam_id
    if eid is None:
        return validation_error("The online exam id field is required.")
    return flutter.online_exam_results(db, school, child_user, exam_id=int(eid))


@router.get("/parent/get-online-exam-report")
async def parent_online_exam_report(
    child_id: Optional[int] = Query(default=None),
    online_exam_id: Optional[int] = Query(default=None),
    exam_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    return await parent_online_exam_result(
        child_id=child_id,
        online_exam_id=online_exam_id,
        exam_id=exam_id,
        tenant=tenant,
    )


# --- Electives / assignment delete / reports ---


@router.post("/student/select-subjects")
async def student_select_subjects(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        body = await request.json()
        if not isinstance(body, dict):
            body = {}
    else:
        form = await request.form()
        body = {k: form.get(k) for k in form.keys()}
        import json

        raw = body.get("subject_group")
        if isinstance(raw, str):
            try:
                body["subject_group"] = json.loads(raw)
            except json.JSONDecodeError:
                pass
    return flutter.select_elective_subjects(db, school, user, body)


@router.post("/student/delete-assignment-submission")
async def student_delete_assignment_submission(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        body = await request.json()
        if not isinstance(body, dict):
            body = {}
    else:
        form = await request.form()
        body = {k: form.get(k) for k in form.keys()}
    return flutter.delete_assignment_submission(db, school, user, body)


@router.get("/student/get-assignments-report")
async def student_assignments_report(
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    return flutter.assignments_report(db, school, user)


@router.get("/parent/get-assignments-report")
async def parent_assignments_report(
    child_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    child_user = db.get(User, child.user_id)
    if child_user is None:
        return fail("Child's Account is not Active.Contact School Support", code=INACTIVE_CHILD)
    return flutter.assignments_report(db, school, child_user)


@router.get("/student/report")
async def student_report(
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    return flutter.student_subject_report(db, school, user)


@router.get("/student-exan-result-pdf")
async def student_exan_result_pdf(
    exam_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    try:
        payload = flutter.result_pdf_bytes(db, school, user, exam_id=exam_id)
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    return _pdf(payload, "student-result.pdf")


@router.get("/student/id-card")
async def student_id_card(
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    student = portal.student_for_user(db, user, school.id)
    if student is None:
        return fail("Unauthenticated.", code=401)
    try:
        payload = flutter.student_id_card_pdf(db, school, user, student)
    except Exception as exc:  # fpdf / missing deps
        return fail(f"Unable to generate ID card: {type(exc).__name__}", code=500)
    return _pdf(payload, "student-id-card.pdf")


# --- Student leave ---


@router.get("/student/leave")
async def student_list_leave(
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    student = portal.student_for_user(db, user, school.id)
    if student is None:
        return fail("Unauthenticated.", code=401)
    return flutter.list_student_leaves(db, school, student)


@router.post("/student/leave")
async def student_apply_leave(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    student = portal.student_for_user(db, user, school.id)
    if student is None:
        return fail("Unauthenticated.", code=401)
    from app.services.v1.leave_attachments import read_form_files

    form = await request.form()
    body = {k: form.get(k) for k in form.keys()}
    try:
        attachments = await read_form_files(form)
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    return flutter.apply_student_leave(db, school, user, student, body, attachments=attachments)


@router.post("/student/leave/cancel")
async def student_cancel_leave(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_student_user),
):
    db, user, school = tenant
    student = portal.student_for_user(db, user, school.id)
    if student is None:
        return fail("Unauthenticated.", code=401)
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        payload = await request.json()
        leave_id = payload.get("leave_id") if isinstance(payload, dict) else None
    else:
        form = await request.form()
        leave_id = form.get("leave_id")
    try:
        leave_id_int = int(leave_id)
    except (TypeError, ValueError):
        return validation_error("The leave id field is required.")
    return flutter.cancel_own_student_leave(db, school, student, leave_id_int)


# --- Parent leave ---


@router.get("/parent/student/leave")
async def parent_list_student_leave(
    child_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    return flutter.list_student_leaves(db, school, child)


@router.post("/parent/student/leave")
async def parent_apply_student_leave(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    form = await request.form()
    body = {k: form.get(k) for k in form.keys()}
    child_id = body.get("child_id")
    try:
        child_id_int = int(child_id) if child_id is not None else None
    except (TypeError, ValueError):
        child_id_int = None
    child, err = _child_or_fail(db, user, school, child_id_int)
    if err is not None:
        return err
    from app.services.v1.leave_attachments import read_form_files

    try:
        attachments = await read_form_files(form)
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    return flutter.apply_student_leave(db, school, user, child, body, attachments=attachments)


@router.post("/parent/student/leave/cancel")
async def parent_cancel_student_leave(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        body = await request.json()
        leave_id = body.get("leave_id") if isinstance(body, dict) else None
    else:
        form = await request.form()
        leave_id = form.get("leave_id")
    try:
        leave_id_int = int(leave_id)
    except (TypeError, ValueError):
        return validation_error("The leave id field is required.")
    return flutter.cancel_student_leave(db, school, user, leave_id_int)


# --- Fees ---


@router.get("/parent/fees")
async def parent_fees(
    child_id: Optional[int] = Query(default=None),
    session_year_id: Optional[int] = Query(default=None),
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    del session_year_id
    db, user, school = tenant
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    return flutter.parent_fees_list(db, school, user, child, page=page or 1)


@router.get("/parent/fees-paid-list")
async def parent_fees_paid_list(
    child_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    return flutter.parent_fees_paid_list(db, school, user, child)


@router.get("/parent/fees/fees-transactions")
async def parent_fees_transactions(
    child_id: Optional[int] = Query(default=None),
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    return flutter.parent_fees_transactions(db, school, user, child, page=page or 1)


@router.get("/parent/fees/receipt")
@router.get("/parent/fees/transaction-receipt")
async def parent_fees_receipt(
    child_id: Optional[int] = Query(default=None),
    payment_id: Optional[int] = Query(default=None),
    id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    pid = payment_id or id
    if pid is None:
        return validation_error("The payment id field is required.")
    try:
        payload = flutter.parent_fee_receipt_pdf(db, school, user, child, int(pid))
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    return _pdf(payload, f"fee-receipt-{pid}.pdf")


@router.post("/parent/fees/compulsory/pay")
@router.post("/parent/fees/optional/pay")
async def parent_fees_gateway_pay(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    form = await request.form()
    body = {k: form.get(k) for k in form.keys()}
    return flutter.parent_gateway_pay(db, school, user, body)


@router.post("/parent/fees/manual/compulsory/pay")
@router.post("/parent/fees/manual/optional/pay")
async def parent_fees_manual_pay(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    form = await request.form()
    try:
        child_id = int(form.get("child_id"))
        fees_id = int(form.get("fees_id") or form.get("fee_id"))
    except (TypeError, ValueError):
        return validation_error("child_id and fees_id are required.")
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    amount_raw = form.get("amount") or form.get("advance")
    amount = None
    if amount_raw not in (None, ""):
        try:
            amount = float(amount_raw)
        except (TypeError, ValueError):
            return validation_error("amount must be a number.")
    return flutter.parent_manual_fee_pay(
        db,
        school,
        user,
        child,
        fees_id=fees_id,
        amount=amount,
        reference=str(form.get("reference") or form.get("transaction_id") or "") or None,
    )


@router.get("/payment-confirmation")
@router.get("/payment-transactions")
async def payment_transactions_placeholder(
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    del tenant
    return ok("Data Fetched Successfully", [])


# --- Certificates ---


@router.post("/certificate/assign")
async def certificate_assign(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    form = await request.form()
    user_id = form.get("user_id")
    student = portal.student_for_user(db, user, school.id)
    if user_id not in (None, "", "0"):
        try:
            lookup = int(user_id)
        except (TypeError, ValueError):
            return validation_error("Invalid user_id.")
        child = portal.resolve_child_for_guardian(db, user, school, lookup)
        if child is not None:
            student = child
        elif student is None or (student.id != lookup and student.user_id != lookup):
            return fail("Unauthorized for this student", code=403)
    if student is None:
        children = portal.guardian_children(db, user, school.id)
        student = children[0] if children else None
    if student is None:
        return fail("Student not found", code=404)
    return flutter.certificate_assign_list(db, school, user, student=student)


@router.post("/certificate/generate")
async def certificate_generate(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    form = await request.form()
    try:
        issue_id = int(form.get("id"))
    except (TypeError, ValueError):
        return validation_error("The certificate id field is required.")
    student = portal.student_for_user(db, user, school.id)
    if student is None:
        children = portal.guardian_children(db, user, school.id)
        # Find which child owns the certificate
        from app.models.tables import CertificateIssue

        row = db.get(CertificateIssue, issue_id)
        student = None
        if row and row.student_id:
            student = portal.resolve_child_for_guardian(db, user, school, row.student_id)
        if student is None and children:
            student = children[0]
    if student is None:
        return fail("Student not found", code=404)
    try:
        html_doc = flutter.certificate_generate_html(db, school, issue_id, student)
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    return Response(content=html_doc, media_type="text/html; charset=utf-8")


# --- Chat ---


@router.get("/users")
async def chat_users(
    role: Optional[str] = Query(default=None),
    child_id: Optional[str] = Query(default=None),
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    cid = None
    if child_id not in (None, "", "null"):
        try:
            cid = int(child_id)
        except (TypeError, ValueError):
            cid = None
    return flutter.chat_users(db, school, user, role=role, child_id=cid, page=page or 1)


@router.get("/users/chat/history")
async def chat_history(
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    return flutter.chat_history(db, school, user, page=page or 1)


@router.get("/message")
async def chat_get_messages(
    receiver_id: Optional[int] = Query(default=None),
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    if receiver_id is None:
        return validation_error("The receiver id field is required.")
    db, user, school = tenant
    return flutter.chat_list_messages(db, school, user, receiver_id=int(receiver_id), page=page or 1)


@router.post("/message")
async def chat_post_message(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    form = await request.form()
    try:
        receiver_id = int(form.get("to") or form.get("receiver_id"))
    except (TypeError, ValueError):
        return validation_error("The receiver id field is required.")
    message = str(form.get("message") or "")
    files = []
    for key in form.keys():
        if not str(key).startswith("files"):
            continue
        for item in form.getlist(key):
            if hasattr(item, "read"):
                files.append({"filename": getattr(item, "filename", None), "data": await item.read()})
    return flutter.chat_send_message(db, school, user, receiver_id=receiver_id, message=message, files=files)


@router.get("/message/attachment")
async def chat_download_attachment(
    message_id: int = Query(...),
    storage_key: str = Query(...),
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    staff = flutter._is_staff_actor(db, user) and portal.student_for_user(db, user, school.id) is None
    parent, _student = flutter._resolve_parent_student_for_chat(db, school, user)
    if not staff and parent is None:
        return fail("Chat is unavailable for this account", code=422)
    try:
        payload, content_type, filename = messaging.download_message_attachment(
            db,
            school.id,
            message_id,
            storage_key,
            role="teacher" if staff else "parent",
            user_id=user.id if staff else parent.id,
        )
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    return Response(
        content=payload,
        media_type=content_type or "application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/leave-attachment")
def leave_attachment_file(
    token: str = Query(...),
    db: Session = Depends(central_db),
):
    from itsdangerous import BadSignature, URLSafeTimedSerializer

    from app.core.config import get_settings
    from app.services.v1 import leave_attachments

    secret = get_settings().effective_session_secret
    if not secret:
        return fail("Attachment link is invalid or expired", code=404)
    try:
        data = URLSafeTimedSerializer(secret, salt="eschool-leave-attachment").loads(
            token, max_age=6 * 60 * 60
        )
        row = leave_attachments.get_attachment(
            db, int(data["school_id"]), int(data["leave_id"]), int(data["id"])
        )
    except (BadSignature, KeyError, TypeError, ValueError, AcademicError):
        return fail("Attachment link is invalid or expired", code=404)
    return leave_attachments.file_response(row)


@router.get("/message/file")
async def chat_public_attachment_file(
    token: str = Query(...),
    db: Session = Depends(central_db),
):
    payload_meta = flutter.read_chat_attachment_token(token)
    if not payload_meta:
        return fail("Attachment link is invalid or expired", code=404)
    try:
        payload, content_type, filename = messaging.download_message_attachment(
            db,
            int(payload_meta.get("school_id") or 0),
            int(payload_meta.get("message_id") or 0),
            str(payload_meta.get("storage_key") or ""),
            role="admin",
            user_id=0,
        )
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    return Response(
        content=payload,
        media_type=content_type or "application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/message/read")
async def chat_read_messages(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        body = await request.json()
        ids = body.get("message_id") if isinstance(body, dict) else body
    else:
        form = await request.form()
        ids = form.getlist("message_id") or form.get("message_id")
    return flutter.chat_mark_read(db, school, user, _as_int_list(ids))


@router.post("/delete/message")
async def chat_delete_messages(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        body = await request.json()
        ids = body.get("id") if isinstance(body, dict) else body
    else:
        form = await request.form()
        ids = form.getlist("id") or form.get("id")
    return flutter.chat_delete_messages(db, school, user, _as_int_list(ids))


# --- Transport / diary / semester ---


@router.get("/pickup-points")
async def get_pickup_points(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, _user, school = tenant
    return flutter.pickup_points(db, school.id)


@router.get("/transportation-shifts")
async def get_transportation_shifts(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    return ok("Data Fetched Successfully", [])


@router.get("/transportation-fees")
async def get_transportation_fees(
    child_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    student = portal.student_for_user(db, user, school.id)
    if student is None and child_id is not None:
        student = portal.resolve_child_for_guardian(db, user, school, child_id)
    return flutter.transportation_fees(db, school, student)


@router.post("/transportation-payments")
async def transportation_payments(
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    del tenant
    return flutter.parent_gateway_pay_unavailable()


@router.get("/transport/dashboard")
@router.post("/transport/dashboard")
async def transport_dashboard(
    child_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    if _is_staff_only(db, user):
        return _staff_not_allowed()
    return flutter.transport_dashboard(db, school, user, child_id)


@router.get("/transport/plans/current")
@router.post("/transport/plans/current")
async def transport_plans_current(
    child_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    if _is_staff_only(db, user):
        return _staff_not_allowed()
    return flutter.transport_dashboard(db, school, user, child_id)


@router.get("/transport/routes/stops")
@router.post("/transport/routes/stops")
async def transport_route_stops(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, _user, school = tenant
    return flutter.pickup_points(db, school.id)


@router.get("/transportation/live-route")
@router.post("/transportation/live-route")
async def transportation_live_route(
    child_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    if _is_staff_only(db, user):
        return _staff_not_allowed()
    return flutter.transport_live_route(db, school, user, child_id)


@router.post("/transportation/live-tracking/link")
async def transportation_live_tracking_link(
    request: Request,
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    from app.services import mobile_live_tracking as tracking

    db, user, school = tenant
    requested = None
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        try:
            body = await request.json()
        except Exception:
            body = {}
        if isinstance(body, dict):
            requested = body.get("user_id")
    else:
        form = await request.form()
        requested = form.get("user_id")
    try:
        requested_id = int(requested) if requested not in (None, "") else None
    except (TypeError, ValueError):
        requested_id = None
    return tracking.mint_tracking_link(db, school, user, requested_id)


@router.get("/transport/user/attendance-list")
@router.post("/transport/user/attendance-list")
async def transport_user_attendance_list(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    return ok("Data Fetched Successfully", [])


@router.get("/transport/requests")
@router.post("/transport/requests")
async def transport_requests(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, _user, school = tenant
    return flutter.transport_requests_list(db, school.id)


@router.post("/transport/store-trip-reports")
async def transport_store_trip_reports(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    return fail("Trip reports are staff/driver only on this deployment", code=403)


@router.get("/transport/receipt")
@router.post("/transport/receipt")
async def transport_receipt(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    return ok("Data Fetched Successfully", [])


@router.get("/get-vehicle-assignment-status")
@router.post("/get-vehicle-assignment-status")
async def vehicle_assignment_status(
    child_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, user, school = tenant
    # The staff app calls this on its home screen for every teacher/staff/driver.
    if _is_staff_only(db, user):
        return _staff_vehicle_assignment(db, school, user)
    return flutter.transport_dashboard(db, school, user, child_id)


@router.get("/student/diary-categories")
@router.get("/parent/diary-categories")
async def diary_categories(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, _user, school = tenant
    return flutter.diary_categories(db, school.id)


@router.get("/semester")
async def semester_list(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, _user, school = tenant
    return flutter.semesters_list(db, school.id)


@router.get("/diaries")
async def diaries_list(
    request: Request,
    student_id: Optional[int] = Query(default=None),
    class_section_id: Optional[int] = Query(default=None),
    page: Optional[int] = Query(default=1),
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    from app.services import mobile_teacher_staff_compat as tcompat

    db, user, school = tenant
    child_id = request.query_params.get("child_id")
    return tcompat.list_diaries(
        db,
        school,
        user,
        student_id=student_id,
        child_id=child_id,
        page=page or 1,
        class_section_id=class_section_id,
    )


@router.get("/get-image")
async def get_image(
    user_id: Optional[int] = Query(default=None),
    id: Optional[int] = Query(default=None),
    type: Optional[str] = Query(default="profile"),
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    """Serve a same-school user's profile image for Staff/Driver Flutter callers.

    Replaces the 501 contract stub. Query shape matches legacy
    ``?user_id=&type=profile`` (see flutter_staff_paths / trip.dart notes).
    """
    del type  # only profile photos are stored today
    db, _actor, school = tenant
    target_id = user_id or id
    if not target_id:
        return fail("user_id is required", code=422)
    target = db.get(User, int(target_id))
    if target is None or target.deleted_at is not None or target.school_id != school.id:
        return fail("User not found", code=404)

    # Prefer private PersonDocument profile_photo when document_storage is on.
    try:
        from app.models.tables import PersonDocument
        from app.services.v1.document_storage import get_storage, storage_configured

        if storage_configured():
            row = db.scalar(
                select(PersonDocument)
                .where(
                    PersonDocument.school_id == school.id,
                    PersonDocument.owner_user_id == target.id,
                    PersonDocument.category == "profile_photo",
                    PersonDocument.deleted_at.is_(None),
                )
                .order_by(PersonDocument.id.desc())
            )
            if row is not None:
                data = get_storage().get(row.storage_key)
                return Response(
                    content=data,
                    media_type=row.content_type or "application/octet-stream",
                    headers={"Cache-Control": "private, max-age=300"},
                )
    except Exception:
        pass

    image = (target.image or "").strip()
    if image.startswith("http://") or image.startswith("https://"):
        return Response(status_code=302, headers={"Location": image})
    if image.startswith("/api/"):
        # Authenticated photo path stored by school-admin people APIs — client must
        # call that route with a token; we only confirm the user exists here.
        return ok("Image path", {"image": image, "user_id": target.id})
    if image:
        return ok("Image path", {"image": image, "user_id": target.id})
    return fail("No image available", code=404)
