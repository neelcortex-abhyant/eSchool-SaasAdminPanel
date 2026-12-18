from __future__ import annotations

import json
import re
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.responses import (
    INACTIVATED_USER,
    INVALID_LOGIN,
    VALIDATION_ERROR,
    fail,
    ok,
)
from app.core.security import hash_token, new_plain_token, utcnow, verify_password
from app.models.tables import (
    USER_MODEL,
    ClassSection,
    ModelHasRole,
    PersonalAccessToken,
    Role,
    School,
    SchoolClass,
    Section,
    SessionYear,
    Student,
    User,
)

# Matches school-create normalization charset (letters, digits, hyphen, underscore).
_SCHOOL_CODE_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def normalize_school_code(code: str) -> str:
    """Strip whitespace and uppercase — same shape as school creation storage."""
    return code.strip().upper()


def is_valid_school_code(code: str) -> bool:
    """True when code is non-empty and only contains A-Z, 0-9, -, _."""
    return bool(code) and _SCHOOL_CODE_RE.fullmatch(code) is not None


def user_roles(db: Session, user_id: int) -> set[str]:
    rows = db.execute(
        select(Role.name)
        .join(ModelHasRole, ModelHasRole.role_id == Role.id)
        .where(ModelHasRole.model_id == user_id, ModelHasRole.model_type == USER_MODEL)
    ).all()
    return {row[0] for row in rows}


# Roles that belong to the student/parent app, never the staff app or admin panel.
NON_STAFF_ROLES = frozenset({"Student", "Parent", "Guardian"})


def is_staff(roles: set[str]) -> bool:
    """Teacher, School Admin, Driver or custom staff role, read from model_has_roles.

    A School Admin who is also a guardian keeps staff access. An account with no
    role at all is not staff.
    """
    if not roles:
        return False
    return "School Admin" in roles or not roles.intersection(NON_STAFF_ROLES)


def find_school(central: Session, code: str) -> School | None:
    return central.scalar(select(School).where(School.code == code, School.deleted_at.is_(None)))


def issue_token(db: Session, user: User) -> str:
    plain = new_plain_token()
    row = PersonalAccessToken(
        tokenable_type=USER_MODEL,
        tokenable_id=user.id,
        name=user.first_name,
        token=hash_token(plain),
        abilities=json.dumps(["*"]),
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return f"{row.id}|{plain}"


def revoke_legacy_user_tokens(db: Session, user_id: int) -> int:
    """Delete personal_access_tokens for a legacy user (defense-in-depth on deactivate).

    ``require_tenant_user`` already rejects ``User.status != 1``; this clears
    issued Bearer tokens so deactivated teachers/staff cannot keep using them.
    Does not commit — caller owns the transaction.
    """
    rows = (
        db.query(PersonalAccessToken)
        .filter(
            PersonalAccessToken.tokenable_type == USER_MODEL,
            PersonalAccessToken.tokenable_id == user_id,
        )
        .all()
    )
    count = len(rows)
    for row in rows:
        db.delete(row)
    return count


def find_token_user(db: Session, bearer: str | None) -> User | None:
    if not bearer or "|" not in bearer:
        return None
    token_id, plain = bearer.split("|", 1)
    if not token_id.isdigit():
        return None
    row = db.get(PersonalAccessToken, int(token_id))
    if row is None or row.token != hash_token(plain):
        return None
    if row.expires_at and row.expires_at < utcnow():
        return None
    row.last_used_at = utcnow()
    db.commit()
    return db.get(User, row.tokenable_id)


def _dt(value) -> Any:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _school_payload(school: School) -> dict:
    return {
        "id": school.id,
        "name": school.name,
        "address": school.address,
        "support_phone": school.support_phone,
        "support_email": school.support_email,
        "tagline": school.tagline,
        "logo": school.logo,
        "status": school.status,
        "code": school.code,
        "domain": school.domain,
    }


def _class_section_payload(db: Session, class_section_id: int) -> Optional[dict]:
    cs = db.get(ClassSection, class_section_id)
    if cs is None:
        return {"id": class_section_id}
    school_class = db.get(SchoolClass, cs.class_id)
    section = db.get(Section, cs.section_id)
    class_name = school_class.name if school_class is not None else ""
    section_name = section.name if section is not None else ""
    # Flutter home header uses class_section.full_name (not nested class/section).
    if class_name and section_name:
        full_name = f"{class_name} - {section_name}"
    else:
        full_name = class_name or section_name or ""
    return {
        "id": cs.id,
        "class_id": cs.class_id,
        "section_id": cs.section_id,
        "medium_id": cs.medium_id,
        "school_id": cs.school_id,
        "name": full_name,
        "full_name": full_name,
        "class": None if school_class is None else {"id": school_class.id, "name": school_class.name},
        "section": None if section is None else {"id": section.id, "name": section.name},
    }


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


def student_user_resource(
    db: Session,
    user: User,
    student: Student,
    school: School,
    extra_data: Optional[dict] = None,
) -> dict:
    """Mirrors Laravel UserDataResource for Student role."""
    extra = extra_data or {}
    return {
        "id": user.id,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "country_code": user.country_code,
        "mobile": user.mobile,
        "roll_number": student.roll_number,
        "admission_no": student.admission_no,
        "admission_date": _dt(student.admission_date),
        "gender": user.gender,
        "image": user.image,
        "dob": _dt(user.dob),
        "current_address": user.current_address,
        "permanent_address": user.permanent_address,
        "occupation": user.occupation,
        "status": user.status,
        "fcm_id": extra.get("fcm_id"),
        "web_fcm": extra.get("web_fcm"),
        "device_type": extra.get("device_type"),
        "school_id": user.school_id,
        "session_year_id": student.session_year_id,
        "email_verified_at": _dt(user.email_verified_at),
        "created_at": _dt(user.created_at),
        "updated_at": _dt(user.updated_at),
        "class_section": _class_section_payload(db, student.class_section_id),
        "guardian": _guardian_payload(db, student.guardian_id),
        "school": _school_payload(school),
    }


def guardian_user_resource(
    db: Session,
    user: User,
    school: School,
    children: list[Student],
    extra_data: Optional[dict] = None,
) -> dict:
    """Mirrors Laravel UserDataResource for Guardian role with complete children."""
    extra = extra_data or {}
    child_payloads = []
    for child in children:
        child_user = db.get(User, child.user_id)
        if child_user is None:
            continue
        child_payloads.append(student_user_resource(db, child_user, child, school, extra_data={}))
    return {
        "id": user.id,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "country_code": user.country_code,
        "mobile": user.mobile,
        "gender": user.gender,
        "image": user.image,
        "dob": _dt(user.dob),
        "current_address": user.current_address,
        "permanent_address": user.permanent_address,
        "occupation": user.occupation,
        "status": user.status,
        "fcm_id": extra.get("fcm_id"),
        "web_fcm": extra.get("web_fcm"),
        "device_type": extra.get("device_type"),
        "email_verified_at": _dt(user.email_verified_at),
        "created_at": _dt(user.created_at),
        "updated_at": _dt(user.updated_at),
        "children": child_payloads,
        "school": _school_payload(school),
    }


def staff_user_resource(
    db: Session,
    user: User,
    school: School,
    extra_data: Optional[dict] = None,
) -> dict:
    """Staff/teacher/driver login graph (role-aware; salary nesting filled as data arrives)."""
    extra = extra_data or {}
    roles = sorted(user_roles(db, user.id))
    return {
        "id": user.id,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "country_code": user.country_code,
        "mobile": user.mobile,
        "gender": user.gender,
        "image": user.image,
        "dob": _dt(user.dob),
        "current_address": user.current_address,
        "permanent_address": user.permanent_address,
        "occupation": user.occupation,
        "status": user.status,
        "fcm_id": extra.get("fcm_id"),
        "web_fcm": extra.get("web_fcm"),
        "device_type": extra.get("device_type"),
        "school_id": user.school_id,
        "email_verified_at": _dt(user.email_verified_at),
        "created_at": _dt(user.created_at),
        "updated_at": _dt(user.updated_at),
        "roles": [{"name": name} for name in roles],
        "school": _school_payload(school),
        "teacher": None,
        "staff": None,
    }


def default_session_year(db: Session, school_id: int) -> SessionYear | None:
    return db.scalar(
        select(SessionYear).where(
            SessionYear.school_id == school_id,
            SessionYear.default == 1,
            SessionYear.deleted_at.is_(None),
        )
    )


def _student_for_user(school_db: Session, school_id: int, user_id: int) -> Student | None:
    return school_db.scalar(
        select(Student).where(
            Student.user_id == user_id,
            Student.school_id == school_id,
            Student.deleted_at.is_(None),
        )
    )


def _resolve_student_login_identity(
    school_db: Session, school: School, gr_number: str
) -> tuple[User | None, Student | None]:
    """Resolve student login identity.

    Prefer ``Student.admission_no`` (Admission / GR Number) within the school.
    Fall back to legacy ``User.email == identifier`` when admission lookup misses.
    """
    identifier = (gr_number or "").strip()
    if not identifier:
        return None, None

    student = school_db.scalar(
        select(Student).where(
            func.lower(func.btrim(Student.admission_no)) == identifier.lower(),
            Student.school_id == school.id,
            Student.deleted_at.is_(None),
        )
    )
    if student is not None:
        user = school_db.get(User, student.user_id)
        if user is not None and user.school_id == school.id:
            return user, student

    user = school_db.scalar(
        select(User).where(User.email == identifier, User.school_id == school.id)
    )
    if user is None:
        return None, None
    return user, _student_for_user(school_db, school.id, user.id)


def login_student(
    central: Session,
    school_db: Session,
    school: School,
    gr_number: str,
    password: str,
    fcm_id: str | None,
) -> dict:
    user, student = _resolve_student_login_identity(school_db, school, gr_number)
    if user is None or student is None or not verify_password(password, user.password):
        return fail("Invalid Login Credentials", code=INVALID_LOGIN)
    if user.deleted_at is not None:
        return fail("your_account_has_been_deactivated_please_contact_admin", code=INACTIVATED_USER)
    if user.status != 1:
        return fail("Invalid Login Credentials", code=INVALID_LOGIN)
    # Only a school with a default (current) session year restricts login to
    # that year's students. A school without one (admin cleared or deleted the
    # default) does not filter by session, as parent login and the student
    # portal reads already behave; rejecting there locked every student out.
    session_year = default_session_year(school_db, school.id)
    if session_year is not None and student.session_year_id != session_year.id:
        return fail("Invalid Login Credentials", code=INVALID_LOGIN)
    if school.status == 0:
        return fail("Your account has been deactivated", code=INVALID_LOGIN)
    if fcm_id:
        user.fcm_id = fcm_id
        school_db.commit()
    token = issue_token(school_db, user)
    extra = {"fcm_id": fcm_id, "web_fcm": None, "device_type": None}
    data = student_user_resource(school_db, user, student, school, extra_data=extra)
    return ok("User logged-in!", data, token=token)


def _parent_linked_children(school_db: Session, school: School, guardian: User) -> list[Student]:
    """Children linked via student_guardians or legacy students.guardian_id."""
    from app.models.tables import StudentGuardian

    via_table = list(
        school_db.scalars(
            select(Student)
            .join(StudentGuardian, StudentGuardian.student_id == Student.id)
            .where(
                StudentGuardian.guardian_user_id == guardian.id,
                StudentGuardian.deleted_at.is_(None),
                Student.school_id == school.id,
                Student.deleted_at.is_(None),
            )
        )
    )
    if via_table:
        return via_table
    return list(
        school_db.scalars(
            select(Student).where(
                Student.guardian_id == guardian.id,
                Student.school_id == school.id,
                Student.deleted_at.is_(None),
            )
        )
    )


def login_parent(school_db: Session, school: School, email: str, password: str, fcm_id: str | None) -> dict:
    """Parent/Guardian login — identifier is email (never GR/admission number)."""
    identifier = (email or "").strip()
    user = school_db.scalar(
        select(User).where(
            func.lower(User.email) == identifier.lower(),
            User.school_id == school.id,
        )
    )
    if user is None or not verify_password(password, user.password) or user.deleted_at is not None:
        return fail("Invalid Login Credentials", code=INVALID_LOGIN)
    roles = user_roles(school_db, user.id)
    if "Guardian" not in roles and "Parent" not in roles:
        return fail("Invalid Login Credentials", code=INVALID_LOGIN)
    if user.status != 1:
        return fail("your_account_has_been_deactivated_please_contact_admin", code=INACTIVATED_USER)
    if school.status == 0:
        return fail("Your account has been deactivated", code=INVALID_LOGIN)
    session_year = default_session_year(school_db, school.id)
    children = _parent_linked_children(school_db, school, user)
    active = []
    for child in children:
        if session_year is not None and child.session_year_id != session_year.id:
            continue
        child_user = school_db.get(User, child.user_id)
        if child_user and child_user.status == 1 and child_user.deleted_at is None:
            if child_user.school_id is not None and child_user.school_id != school.id:
                continue
            active.append(child)
    if not active:
        return fail("You currently don't have any active children.", code=INVALID_LOGIN)
    if fcm_id:
        user.fcm_id = fcm_id
        school_db.commit()
    token = issue_token(school_db, user)
    extra = {"fcm_id": fcm_id, "web_fcm": None, "device_type": None}
    data = guardian_user_resource(school_db, user, school, active, extra_data=extra)
    return ok("User logged-in!", data, token=token)


def login_teacher(school_db: Session, school: School, email: str, password: str, fcm_id: str | None) -> dict:
    user = school_db.scalar(select(User).where(User.email == email, User.school_id == school.id))
    if user is None or not verify_password(password, user.password):
        return fail("Invalid Login Credentials", code=INVALID_LOGIN)
    # Role is checked only after the password, with the same message, so this
    # endpoint does not reveal which emails belong to students or parents.
    if not is_staff(user_roles(school_db, user.id)):
        return fail("Invalid Login Credentials", code=INVALID_LOGIN)
    if user.deleted_at is not None or school.status == 0 or user.status == 0:
        return fail("your_account_has_been_deactivated_please_contact_admin", code=INACTIVATED_USER)
    if fcm_id:
        user.fcm_id = fcm_id
        school_db.commit()
    token = issue_token(school_db, user)
    extra = {"fcm_id": fcm_id, "web_fcm": None, "device_type": None}
    return ok("User logged-in!", staff_user_resource(school_db, user, school, extra_data=extra), token=token)


def revoke_token(db: Session, bearer: str | None) -> dict:
    if not bearer or "|" not in bearer:
        return fail("Unauthenticated.", code=401)
    token_id, plain = bearer.split("|", 1)
    row = db.get(PersonalAccessToken, int(token_id)) if token_id.isdigit() else None
    if row is None or row.token != hash_token(plain):
        return fail("Unauthenticated.", code=401)
    db.delete(row)
    db.commit()
    return ok("Logout Successfully")


def logout_user(
    db: Session,
    bearer: str | None,
    fcm_id: str | None = None,
    device_id: str | None = None,
    web_fcm: str | None = None,
) -> dict:
    user = find_token_user(db, bearer)
    if user is None:
        return fail("Unauthenticated.", code=401)
    if fcm_id or device_id or web_fcm or user.fcm_id:
        user.fcm_id = ""
        db.commit()
    return revoke_token(db, bearer)


def validation_error(message: str) -> dict:
    return fail(message, code=VALIDATION_ERROR)
