from __future__ import annotations

from collections.abc import Generator
from typing import Any, Optional, Tuple

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from app.core.database import session_factory
from app.core.v1_database import get_v1_db
from sqlalchemy import select

from app.core.responses import INACTIVATED_USER, VALIDATION_ERROR, fail
from app.core.security import read_session
from app.models.tables import School, Staff, Student, User
from app.services.mobile_auth import find_school, find_token_user, is_staff, user_roles

# Teachers with these employment_status values may not use teacher teaching APIs.
_TEACHER_INACTIVE_EMPLOYMENT = frozenset({"resigned", "terminated"})


class ApiError(Exception):
    """Raised by dependencies to return a Laravel-shaped JSON envelope (HTTP 200)."""

    def __init__(self, payload: dict):
        self.payload = payload


# The shared Neon session (formerly the central MySQL database).
#
# It is the SAME callable as the v1 auth dependency on purpose. FastAPI caches a dependency
# once per request by its callable, so a route whose auth uses get_v1_db and whose handler
# uses central_db gets ONE session and holds ONE pooled connection. With two separate
# callables every request held two connections at once; 20 concurrent requests (e.g. the
# Add syllabus form loading each subject's classes) exhausted the pool, each waited for its
# second connection, and they failed with HTTP 500 after the 30 s pool timeout.
# See tests_offline/test_db_one_session_per_request.py.
central_db = get_v1_db


def open_named_db(_database_name: str | None = None) -> Session:
    """Compatibility shim.

    Historically opened a per-school MySQL database named ``database_name``.
    All schools now share one Neon database; isolation is via ``school_id``.
    Callers must still filter by school. The argument is ignored.
    """
    return session_factory()()


def school_is_ready(school: School | None) -> bool:
    return school is not None and school.deleted_at is None and school.installed == 1


def assert_user_in_school(user: User, school: School) -> bool:
    """Prevent cross-school access when the user is school-scoped."""
    if user.school_id is None:
        return True
    return user.school_id == school.id


def require_active_admin_school(db: Session, school_id: int) -> School:
    """Deny a school-scoped admin when the school is missing, deleted, suspended, or not installed.

    Applied on every request, so an existing token stops working while the
    school is suspended or deactivated, and works again after activation.
    Messages match require_school_admin on the v1 routes.
    """
    from fastapi import HTTPException

    from app.services.v1.school_service import INSTALLED_YES, STATUS_ACTIVE

    school = db.get(School, school_id)
    if school is None or school.deleted_at is not None:
        raise HTTPException(status_code=403, detail="School access is suspended")
    if school.status == STATUS_ACTIVE and school.installed == INSTALLED_YES:
        return school
    if school.status != STATUS_ACTIVE and school.installed != INSTALLED_YES:
        raise HTTPException(
            status_code=403,
            detail="This school is waiting for approval. You can sign in after it is activated.",
        )
    raise HTTPException(status_code=403, detail="School access is suspended")


def admin_context(
    request: Request,
    central: Session = Depends(central_db),
) -> Tuple[Session, Any, Optional[int]]:
    token = request.cookies.get("eschool_session")
    payload = read_session(token) if token else None
    if not payload:
        bearer = _bearer(request.headers.get("authorization"))
        if bearer:
            from app.services.v1 import auth_service

            try:
                v1_user, _session = auth_service.resolve_user_from_token(central, bearer)
            except auth_service.AuthError as exc:
                from fastapi import HTTPException

                raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
            from fastapi import HTTPException

            from app.models.v1.roles import ROLE_SCHOOL_ADMIN, ROLE_SUPER_ADMIN

            request.state.admin_db_owned = False
            request.state.admin_db = central
            # School admins are always scoped to the school on their account.
            # A school id in the request body cannot widen that scope.
            if v1_user.role == ROLE_SCHOOL_ADMIN:
                if v1_user.school_id is None:
                    raise HTTPException(status_code=403, detail="No school is assigned to this account")
                require_active_admin_school(central, v1_user.school_id)
                from app.services.v1.branch_scope import bind_branch_scope

                bind_branch_scope(central, v1_user, None)
                return central, v1_user, v1_user.school_id
            if v1_user.role != ROLE_SUPER_ADMIN:
                raise HTTPException(status_code=403, detail="This account cannot use the school admin API")
            return central, v1_user, None
        from fastapi import HTTPException

        raise HTTPException(status_code=401, detail="Unauthenticated")
    # Single Neon DB: always use the shared session. Cookie `db` is legacy metadata only.
    db = central
    user = db.get(User, payload.get("uid"))
    if user is None or user.deleted_at is not None or user.status != 1:
        from fastapi import HTTPException

        raise HTTPException(status_code=401, detail="Unauthenticated")
    # The signed cookie only carries a user id. Roles are read again on every
    # request so students and parents never get the school admin API.
    if user.school_id is not None and not is_staff(user_roles(db, user.id)):
        from fastapi import HTTPException

        raise HTTPException(status_code=403, detail="This account cannot use the school admin API")
    # If the cookie carries a school code, enforce school_id match for school admins.
    code = payload.get("code")
    if code:
        school = find_school(db, code)
        if school is None or not assert_user_in_school(user, school):
            from fastapi import HTTPException

            raise HTTPException(status_code=401, detail="Unauthenticated")
        if user.school_id is not None and user.school_id != school.id:
            from fastapi import HTTPException

            raise HTTPException(status_code=403, detail="Cross-school access denied")
    if user.school_id is not None:
        require_active_admin_school(db, user.school_id)
    request.state.admin_db_owned = False
    request.state.admin_db = db
    return db, user, user.school_id


def close_admin_db(request: Request) -> None:
    db = getattr(request.state, "admin_db", None)
    if getattr(request.state, "admin_db_owned", False) and db is not None:
        db.close()


def school_code_header(school_code: Optional[str] = Header(default=None, alias="school-code")) -> Optional[str]:
    return school_code


def _bearer(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return authorization.strip()


def require_tenant_user(
    school_code: Optional[str] = Header(default=None, alias="school-code"),
    authorization: Optional[str] = Header(default=None),
    central: Session = Depends(central_db),
) -> Generator[Tuple[Session, User, School], None, None]:
    """Resolve school-code + Bearer token to (db, user, school) on the shared Neon DB."""
    if not school_code:
        raise ApiError(fail("School Code is Required", code=VALIDATION_ERROR))
    school = find_school(central, school_code)
    if not school_is_ready(school):
        raise ApiError(fail("Invalid school code", code=VALIDATION_ERROR))
    assert school is not None
    # Same Neon session; do not open a second physical database.
    db = central
    user = find_token_user(db, _bearer(authorization))
    if user is None or user.deleted_at is not None:
        raise ApiError(fail("Unauthenticated.", code=401))
    # Mobile tokens are only issued to users of one school. A user without a
    # school must not pass for every school code.
    if user.school_id is None or user.school_id != school.id:
        raise ApiError(fail("Unauthenticated.", code=401))
    # Existing tokens stop working once the account or school is deactivated.
    if user.status != 1 or school.status == 0:
        raise ApiError(fail("your_account_has_been_deactivated_please_contact_admin", code=INACTIVATED_USER))
    yield db, user, school


def tenant_student(db: Session, user: User, school: School) -> Student | None:
    return db.scalar(
        select(Student).where(
            Student.user_id == user.id,
            Student.school_id == school.id,
            Student.deleted_at.is_(None),
        )
    )


def require_student_user(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
) -> Tuple[Session, User, School]:
    """Student app routes: the token user must have a student record in this school."""
    db, user, school = tenant
    if tenant_student(db, user, school) is None:
        raise ApiError(fail("Unauthorized Access"))
    return tenant


def require_guardian_user(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
) -> Tuple[Session, User, School]:
    """Parent app routes: the token user must hold Guardian or Parent role."""
    db, user, _school = tenant
    roles = user_roles(db, user.id)
    if "Guardian" not in roles and "Parent" not in roles:
        raise ApiError(fail("Unauthorized Access"))
    return tenant


def require_staff_user(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
) -> Tuple[Session, User, School]:
    """Staff app routes: teacher, school admin, driver or other staff role."""
    db, user, _school = tenant
    if not is_staff(user_roles(db, user.id)):
        raise ApiError(fail("Unauthorized Access"))
    return tenant


def require_teacher_user(
    tenant: Tuple[Session, User, School] = Depends(require_tenant_user),
) -> Tuple[Session, User, School]:
    """Teacher teaching APIs: Spatie Teacher role + Staff row; not resigned/terminated.

    Identity comes from the personal-access-token principal (``/api/teacher/login``).
    Does not grant school-admin panel permissions.
    """
    db, user, school = tenant
    if "Teacher" not in user_roles(db, user.id):
        raise ApiError(fail("Unauthorized Access"))
    staff = db.scalar(
        select(Staff).where(Staff.user_id == user.id, Staff.school_id == school.id)
    )
    if staff is None:
        raise ApiError(fail("Unauthorized Access"))
    status = (staff.employment_status or "active").strip().lower()
    if status in _TEACHER_INACTIVE_EMPLOYMENT:
        raise ApiError(fail("Unauthorized Access"))
    return tenant
