"""Student/Parent Flutter-compatible portal routes (Laravel path names).

Registered before contract stubs so these implementations take precedence.
"""

from __future__ import annotations

from typing import Optional, Tuple

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import (
    central_db,
    require_guardian_user,
    require_student_user,
    require_tenant_user,
)
from app.core.responses import INACTIVE_CHILD, fail, ok
from app.models.tables import School, User
from app.services import mobile_portal as portal
from app.services.mobile_auth import (
    normalize_school_code,
    student_user_resource,
    validation_error,
)

router = APIRouter(tags=["mobile-portal"])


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


@router.get("/teachers")
async def teachers_for_child(
    child_id: Optional[int] = Query(default=None),
    tenant: Tuple[Session, User, School] = Depends(require_guardian_user),
):
    db, user, school = tenant
    child, err = _child_or_fail(db, user, school, child_id)
    if err is not None:
        return err
    return portal.list_teachers_for_child(db, school, child)


@router.get("/leave-settings")
async def get_leave_settings(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
):
    db, _user, school = tenant
    return portal.leave_settings(db, school.id)
