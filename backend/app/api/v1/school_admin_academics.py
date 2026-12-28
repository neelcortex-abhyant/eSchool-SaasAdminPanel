"""School-admin academic CRUD. The school id is taken from the authenticated user."""

from __future__ import annotations

from datetime import date as Date
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy.orm import Session

from app.api.deps import central_db
from app.api.v1.deps import AuthContext, assert_school_permission, get_branch_context, require_school_admin
from app.services.v1.school_branches import BranchContext
from app.core.database import session_factory
from app.services.v1 import notification_delivery as notif_delivery
from app.models.tables import (
    Announcement,
    ClassSection,
    ClassSubject,
    Exam,
    Expense,
    Fee,
    Leave,
    Medium,
    SchoolClass,
    Section,
    SessionYear,
    Subject,
    TeacherAssignment,
)
from app.schemas.v1 import school_admin_core_responses as core_out
from app.services.v1 import rbac
from app.services.v1 import school_academics as academics
from app.services.v1 import school_attendance as attendance

# Mounted under school_admin.router (/school-admin) so URLs stay
# /api/v1/school-admin/academics/... . Tag is applied by the parent include.
router = APIRouter(prefix="/academics")


class LeaveDecisionBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    remarks: str | None = Field(default=None, max_length=255)


class WriteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    title: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    email: EmailStr | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)
    mobile: str | None = Field(default=None, max_length=32)
    qualification: str | None = None
    salary: float | None = None
    employee_id: str | None = Field(default=None, max_length=64)
    joining_date: Date | None = None
    employment_status: str | None = Field(default=None, max_length=32)
    department: str | None = Field(default=None, max_length=128)
    designation: str | None = Field(default=None, max_length=128)
    admission_no: str | None = None
    roll_number: int | None = None
    admission_date: Date | None = None
    class_section_id: int | None = None
    class_id: int | None = None
    section_id: int | None = None
    subject_id: int | None = None
    teacher_id: int | None = None
    session_year_id: int | None = None
    session_id: int | None = None  # alias for session_year_id on teacher-assignments
    guardian_id: int | None = None
    medium_id: int | None = None
    student_id: int | None = None
    user_id: int | None = None
    start_date: Date | None = None
    end_date: Date | None = None
    from_date: Date | None = None
    to_date: Date | None = None
    due_date: Date | None = None
    due_charges: float | None = None
    amount: float | None = None
    date: Date | None = None
    type: str | int | None = None
    code: str | None = None
    description: str | None = None
    reason: str | None = None
    remark: str | None = None
    publish: int | None = None
    status: int | None = None
    default: int | None = None
    include_semesters: int | None = None
    leave_type_id: int | None = Field(default=None, ge=1)
    leave_type: str | None = Field(default=None, max_length=128)
    leave_type_code: str | None = Field(default=None, max_length=64)
    leave_attachments: list[dict] | None = Field(default=None, max_length=5)
    locked: int | None = Field(default=None, ge=0, le=1)


def _school_id(auth: AuthContext) -> int:
    return int(auth.user.school_id)  # type: ignore[arg-type]


# Permission needed for each resource (reads and writes).
RESOURCE_PERMISSIONS = {
    "students": rbac.PERM_STUDENTS,
    "parents": rbac.PERM_STUDENTS,
    "teachers": rbac.PERM_TEACHERS,
    "leaves": rbac.PERM_TEACHERS,
    "exams": rbac.PERM_EXAMS,
    "attendances": rbac.PERM_ATTENDANCE,
    "fees": rbac.PERM_FEES,
    "expenses": rbac.PERM_FEES,
    "notices": rbac.PERM_SCHOOL,
    # Least privilege: teachers.manage (exists). Role catalog was not changed.
    "teacher-assignments": rbac.PERM_TEACHERS,
}
# Academic structure: every role may read it (forms need classes and sessions);
# only school.manage may change it.
STRUCTURE_RESOURCES = frozenset(
    {
        "classes",
        "sections",
        "subjects",
        "mediums",
        "sessions",
        "class-sections",
        "class-subjects",
    }
)


def _allow(auth: AuthContext, db: Session, resource: str, *, write: bool) -> None:
    if resource in STRUCTURE_RESOURCES:
        permission = rbac.PERM_SCHOOL if write else rbac.PERM_DASHBOARD
    else:
        permission = RESOURCE_PERMISSIONS.get(resource)
    if permission is None:
        # Still require a school-admin with dashboard.view before a generic 404.
        assert_school_permission(auth, db, rbac.PERM_DASHBOARD)
        return
    assert_school_permission(auth, db, permission)


def _run(action):
    try:
        return action()
    except academics.AcademicError as exc:
        # Detail is a fixed service string — never pass IntegrityError text through.
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None


@router.get("/summary", responses=core_out.json_response(core_out.AcademicSummaryOut))
def summary(
    auth: Annotated[AuthContext, Depends(require_school_admin)],
    db: Annotated[Session, Depends(central_db)],
    branch: Annotated[BranchContext, Depends(get_branch_context)],
    session_year_id: int | None = None,
):
    assert_school_permission(auth, db, rbac.PERM_DASHBOARD)
    return academics.summary(
        db, _school_id(auth), session_year_id, branch_id=branch.branch_id
    )


@router.post("/sessions/{session_id}/activate", responses=core_out.json_response(core_out.SessionYearOut))
def activate_session(
    session_id: int,
    auth: Annotated[AuthContext, Depends(require_school_admin)],
    db: Annotated[Session, Depends(central_db)],
):
    """Atomically set this session as the school's default and clear other defaults."""
    assert_school_permission(auth, db, rbac.PERM_SCHOOL)
    return _run(lambda: academics.activate_session(db, _school_id(auth), session_id))


@router.get("/sessions/{row_id}", responses=core_out.json_response(core_out.SessionYearOut))
def get_session(
    row_id: int,
    auth: Annotated[AuthContext, Depends(require_school_admin)],
    db: Annotated[Session, Depends(central_db)],
):
    assert_school_permission(auth, db, rbac.PERM_DASHBOARD)
    return _run(lambda: academics.get_session(db, _school_id(auth), row_id))


@router.get("/teacher-assignments/{row_id}", responses=core_out.json_response(core_out.TeacherAssignmentOut))
def get_teacher_assignment(
    row_id: int,
    auth: Annotated[AuthContext, Depends(require_school_admin)],
    db: Annotated[Session, Depends(central_db)],
):
    assert_school_permission(auth, db, rbac.PERM_TEACHERS)
    return _run(lambda: academics.get_teacher_assignment(db, _school_id(auth), row_id))


@router.post("/leaves/{row_id}/approve", responses=core_out.json_response(core_out.AcademicResourceOut))
def approve_leave(
    row_id: int,
    auth: Annotated[AuthContext, Depends(require_school_admin)],
    db: Annotated[Session, Depends(central_db)],
    background: BackgroundTasks,
    body: LeaveDecisionBody = Body(default_factory=LeaveDecisionBody),
):
    assert_school_permission(auth, db, rbac.PERM_TEACHERS)
    result = _run(
        lambda: academics.approve_leave(
            db,
            _school_id(auth),
            row_id,
            actor_user_id=None,
            actor_v1=str(auth.user.id),
            remarks=body.remarks,
        )
    )
    nid = result.get("notification_id")
    if nid:
        notif_delivery.schedule_delivery_background(background, session_factory(), int(nid))
    return result


@router.post("/leaves/{row_id}/reject", responses=core_out.json_response(core_out.AcademicResourceOut))
def reject_leave(
    row_id: int,
    auth: Annotated[AuthContext, Depends(require_school_admin)],
    db: Annotated[Session, Depends(central_db)],
    background: BackgroundTasks,
    body: LeaveDecisionBody = Body(default_factory=LeaveDecisionBody),
):
    assert_school_permission(auth, db, rbac.PERM_TEACHERS)
    result = _run(
        lambda: academics.reject_leave(
            db,
            _school_id(auth),
            row_id,
            actor_user_id=None,
            actor_v1=str(auth.user.id),
            remarks=body.remarks,
        )
    )
    nid = result.get("notification_id")
    if nid:
        notif_delivery.schedule_delivery_background(background, session_factory(), int(nid))
    return result


@router.post("/leaves/{row_id}/cancel", responses=core_out.json_response(core_out.AcademicResourceOut))
def cancel_leave(
    row_id: int,
    auth: Annotated[AuthContext, Depends(require_school_admin)],
    db: Annotated[Session, Depends(central_db)],
):
    assert_school_permission(auth, db, rbac.PERM_TEACHERS)
    return _run(
        lambda: academics.cancel_leave(
            db,
            _school_id(auth),
            row_id,
            actor_user_id=None,
            actor_v1=str(auth.user.id),
        )
    )


@router.get("/leaves/{row_id}/attachments/{attachment_id}")
def download_leave_attachment(
    row_id: int,
    attachment_id: int,
    auth: Annotated[AuthContext, Depends(require_school_admin)],
    db: Annotated[Session, Depends(central_db)],
    branch: Annotated[BranchContext, Depends(get_branch_context)],
):
    from app.services.v1 import leave_attachments

    assert_school_permission(auth, db, rbac.PERM_TEACHERS)
    school_id = _school_id(auth)

    def download():
        leave = academics._owned(db, Leave, row_id, school_id)
        if not branch.is_full_school_admin and leave.branch_id not in branch.allowed_branch_ids:
            raise academics.AcademicError(404, "Record not found")
        return leave_attachments.file_response(
            leave_attachments.get_attachment(db, school_id, row_id, attachment_id)
        )

    return _run(download)


@router.get("/attendance-locks")
def list_attendance_locks(
    auth: Annotated[AuthContext, Depends(require_school_admin)],
    db: Annotated[Session, Depends(central_db)],
    class_section_id: int | None = Query(default=None, ge=1),
):
    assert_school_permission(auth, db, rbac.PERM_ATTENDANCE)
    return _run(lambda: academics.list_attendance_locks(db, _school_id(auth), class_section_id))


@router.post("/attendance-locks", responses=core_out.json_response(core_out.AcademicResourceOut))
def set_attendance_lock(
    body: WriteBody,
    auth: Annotated[AuthContext, Depends(require_school_admin)],
    db: Annotated[Session, Depends(central_db)],
    branch: Annotated[BranchContext, Depends(get_branch_context)],
):
    assert_school_permission(auth, db, rbac.PERM_ATTENDANCE)
    data = academics.sanitize_write_body(body.model_dump(exclude_unset=True))
    return _run(
        lambda: academics.set_attendance_lock(
            db,
            _school_id(auth),
            {
                "class_section_id": data.get("class_section_id"),
                "session_year_id": data.get("session_year_id"),
                "date": data.get("date"),
                "locked": bool(data.get("locked", 1)),
                "reason": data.get("reason") or data.get("remark"),
            },
            locked_by=str(auth.user.id),
            branch_id=branch.branch_id,
        )
    )


@router.get("/{resource}", responses=core_out.json_response(core_out.AcademicListOut))
def index(
    resource: str,
    auth: Annotated[AuthContext, Depends(require_school_admin)],
    db: Annotated[Session, Depends(central_db)],
    q: str = "",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
    medium_id: int | None = Query(default=None, ge=1),
    class_id: int | None = Query(default=None, ge=1),
    subject_id: int | None = Query(default=None, ge=1),
    teacher_id: int | None = Query(default=None, ge=1),
    class_section_id: int | None = Query(default=None, ge=1),
    session_year_id: int | None = Query(default=None, ge=1),
    section_id: int | None = Query(default=None, ge=1),
    session_id: int | None = Query(default=None, ge=1),
    student_id: int | None = Query(default=None, ge=1),
    from_date: Date | None = Query(default=None, description="Attendance only"),
    to_date: Date | None = Query(default=None, description="Attendance only"),
    date_from: Date | None = Query(default=None, description="Alias for from_date"),
    date_to: Date | None = Query(default=None, description="Alias for to_date"),
):
    _allow(auth, db, resource, write=False)
    school_id = _school_id(auth)

    def load():
        if resource == "students":
            return academics.list_students(db, school_id, q, page, page_size)
        if resource in {"teachers", "parents"}:
            return academics.list_people(db, school_id, resource, q, page, page_size)
        if resource == "classes":
            return academics.list_classes(db, school_id, q, page, page_size, medium_id=medium_id)
        if resource == "sections":
            return academics.list_sections(
                db, school_id, q, page, page_size, class_id=class_id
            )
        if resource == "subjects":
            return academics.list_subjects(
                db, school_id, q, page, page_size, medium_id=medium_id, class_id=class_id
            )
        if resource == "mediums":
            return academics.list_named(
                db, Medium, school_id, q, page, page_size, lambda row: {"id": row.id, "name": row.name}
            )
        if resource == "sessions":
            return academics.list_sessions(db, school_id, q, page, page_size)
        if resource == "class-sections":
            # Optional branch filter when X-Branch-Id resolved by caller body; list stays
            # school-wide unless branch_id query added later. Prefer people/fees routes.
            return academics.list_class_sections(
                db, school_id, page, page_size, class_id=class_id, medium_id=medium_id
            )
        if resource == "class-subjects":
            return academics.list_class_subjects(
                db, school_id, page, page_size, class_id=class_id, subject_id=subject_id
            )
        if resource == "teacher-assignments":
            return academics.list_teacher_assignments(
                db,
                school_id,
                page,
                page_size,
                teacher_id=teacher_id,
                subject_id=subject_id,
                class_id=class_id,
                section_id=section_id,
                class_section_id=class_section_id,
                session_id=session_id,
                session_year_id=session_year_id,
            )
        if resource == "attendances":
            return attendance.list_attendances(
                db,
                school_id,
                page,
                page_size,
                class_section_id=class_section_id,
                class_id=class_id,
                session_year_id=session_year_id if session_year_id is not None else session_id,
                student_id=student_id,
                from_date=from_date or date_from,
                to_date=to_date or date_to,
            )
        if resource == "exams":
            return academics.list_named(
                db,
                Exam,
                school_id,
                q,
                page,
                page_size,
                lambda row: {
                    "id": row.id,
                    "name": row.name,
                    "class_id": row.class_id,
                    "publish": row.publish,
                },
            )
        if resource == "fees":
            return academics.list_named(
                db,
                Fee,
                school_id,
                q,
                page,
                page_size,
                lambda row: {
                    "id": row.id,
                    "name": row.name,
                    "due_date": row.due_date.isoformat(),
                    "due_charges": row.due_charges,
                },
            )
        if resource == "expenses":
            return academics.list_named(
                db,
                Expense,
                school_id,
                "",
                page,
                page_size,
                lambda row: {
                    "id": row.id,
                    "name": row.title,
                    "title": row.title,
                    "amount": row.amount,
                    "date": row.date.isoformat(),
                },
            )
        if resource == "notices":
            return academics.list_named(
                db,
                Announcement,
                school_id,
                q,
                page,
                page_size,
                lambda row: {
                    "id": row.id,
                    "name": row.title,
                    "title": row.title,
                    "description": row.description,
                },
            )
        if resource == "leaves":
            return academics.list_named(
                db,
                Leave,
                school_id,
                "",
                page,
                page_size,
                lambda row: academics._leave_dict(db, school_id, row),
            )
        raise academics.AcademicError(404, "Unknown school record")

    return _run(load)


@router.post("/{resource}", status_code=201, responses=core_out.json_response(core_out.AcademicResourceOut, status_code=201))
def create(
    resource: str,
    body: WriteBody,
    auth: Annotated[AuthContext, Depends(require_school_admin)],
    db: Annotated[Session, Depends(central_db)],
    branch: Annotated[BranchContext, Depends(get_branch_context)],
):
    _allow(auth, db, resource, write=True)
    school_id = _school_id(auth)
    data = academics.sanitize_write_body(body.model_dump(exclude_unset=True))
    encoded_attachments = data.pop("leave_attachments", None)
    if encoded_attachments is not None and resource != "leaves":
        raise HTTPException(status_code=422, detail="Supporting documents apply only to leave applications.")

    def save():
        if resource == "students":
            return academics.create_student(
                db, school_id, data, branch_id=branch.branch_id
            )
        if resource in {"teachers", "parents"}:
            return academics.create_person(db, school_id, resource, data)
        if resource == "mediums":
            return academics.create_medium(db, school_id, data["name"])
        if resource == "sessions":
            return academics.create_session(db, school_id, data)
        if resource == "sections":
            return academics.create_section(db, school_id, data["name"])
        if resource == "classes":
            return academics.create_class(db, school_id, data)
        if resource == "class-sections":
            return academics.create_class_section(
                db, school_id, data, branch_id=branch.branch_id
            )
        if resource == "class-subjects":
            return academics.create_class_subject(
                db, school_id, data, branch_id=branch.branch_id
            )
        if resource == "teacher-assignments":
            return academics.create_teacher_assignment(
                db, school_id, data, branch_id=branch.branch_id
            )
        if resource == "subjects":
            return academics.create_subject(db, school_id, data)
        if resource == "attendances":
            return academics.create_attendance(
                db, school_id, data, branch_id=branch.branch_id
            )
        if resource == "exams":
            return academics.create_exam(
                db, school_id, data, branch_id=branch.branch_id
            )
        if resource == "fees":
            return academics.create_fee(
                db, school_id, data, branch_id=branch.branch_id
            )
        if resource == "expenses":
            return academics.create_expense(
                db, school_id, data, branch_id=branch.branch_id
            )
        if resource == "notices":
            return academics.create_announcement(
                db, school_id, data, branch_id=branch.branch_id
            )
        if resource == "leaves":
            from app.services.v1.leave_attachments import decode_files

            return academics.create_leave(
                db,
                school_id,
                data,
                branch_id=branch.branch_id,
                attachments=decode_files(encoded_attachments),
            )
        raise academics.AcademicError(404, "Unknown school record")

    return _run(save)


@router.patch("/{resource}/{row_id}", responses=core_out.json_response(core_out.AcademicResourceOut))
def update(
    resource: str,
    row_id: int,
    body: WriteBody,
    auth: Annotated[AuthContext, Depends(require_school_admin)],
    db: Annotated[Session, Depends(central_db)],
):
    _allow(auth, db, resource, write=True)
    school_id = _school_id(auth)
    data = academics.sanitize_write_body(body.model_dump(exclude_unset=True))
    encoded_attachments = data.pop("leave_attachments", None)
    if encoded_attachments is not None and resource != "leaves":
        raise HTTPException(status_code=422, detail="Supporting documents apply only to leave applications.")

    def change():
        if resource == "students":
            return academics.update_student(db, school_id, row_id, data)
        if resource == "classes":
            return academics.update_class(db, school_id, row_id, data)
        if resource == "sections":
            # Academics PATCH accepts name only; class_id changes use direct section routes.
            return academics.update_section(
                db, school_id, row_id, {k: v for k, v in data.items() if k == "name"}
            )
        if resource == "subjects":
            return academics.update_subject(db, school_id, row_id, data)
        if resource == "class-sections":
            return academics.update_class_section(db, school_id, row_id, data)
        if resource == "class-subjects":
            return academics.update_class_subject(db, school_id, row_id, data)
        if resource == "teacher-assignments":
            return academics.update_teacher_assignment(db, school_id, row_id, data)
        if resource == "sessions":
            return academics.update_session(db, school_id, row_id, data)
        if resource == "leaves":
            if encoded_attachments is None:
                return academics.update_leave(db, school_id, row_id, data)
            from app.services.v1.leave_attachments import decode_files

            return academics.update_leave(
                db, school_id, row_id, data, attachments=decode_files(encoded_attachments)
            )
        if resource == "attendances":
            return attendance.correct_attendance(
                db, school_id, row_id, body.model_dump(exclude_unset=True), actor=auth.user
            )
        models = {
            "mediums": Medium,
            "exams": Exam,
            "fees": Fee,
            "expenses": Expense,
            "notices": Announcement,
        }
        model = models.get(resource)
        if model is None:
            raise academics.AcademicError(404, "This record cannot be edited here")
        row = academics._owned(db, model, row_id, school_id)
        academics.check_references(db, school_id, row, data)
        for key, value in data.items():
            if key in {"id", "school_id"} or not hasattr(row, key):
                continue
            if key == "title" and hasattr(row, "title"):
                row.title = value
            else:
                setattr(row, key, value.strip() if isinstance(value, str) else value)
        if hasattr(row, "updated_at"):
            row.updated_at = academics._now()
        academics._commit(db)
        return {
            "id": row.id,
            "name": getattr(row, "name", None) or getattr(row, "title", None) or getattr(row, "reason", ""),
        }

    return _run(change)


@router.delete("/{resource}/{row_id}", responses=core_out.json_response(core_out.SoftDeletedOut))
def remove(
    resource: str,
    row_id: int,
    auth: Annotated[AuthContext, Depends(require_school_admin)],
    db: Annotated[Session, Depends(central_db)],
):
    _allow(auth, db, resource, write=True)
    school_id = _school_id(auth)
    models = {
        "classes": SchoolClass,
        "sections": Section,
        "subjects": Subject,
        "mediums": Medium,
        "sessions": SessionYear,
        "class-sections": ClassSection,
        "class-subjects": ClassSubject,
        "teacher-assignments": TeacherAssignment,
        "exams": Exam,
        "fees": Fee,
        "expenses": Expense,
        "notices": Announcement,
        "leaves": Leave,
    }

    def drop():
        if resource == "students":
            academics.delete_student(db, school_id, row_id)
            return {"deleted": True}
        if resource == "sessions":
            academics.assert_academic_delete_allowed(db, school_id, resource, row_id)
            academics.soft_delete_session(db, school_id, row_id)
            return {"deleted": True}
        if resource == "teacher-assignments":
            return academics.soft_delete_teacher_assignment(db, school_id, row_id)
        model = models.get(resource)
        if model is None:
            raise academics.AcademicError(404, "This record cannot be deleted here")
        academics.assert_academic_delete_allowed(db, school_id, resource, row_id)
        academics.soft_delete(db, model, school_id, row_id)
        return {"deleted": True}

    return _run(drop)
