"""Staff-app routes that were still contract stubs.

School isolation is enforced on every query. These handlers do not rewrite
historical class attendance.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.responses import VALIDATION_ERROR, fail, ok
from app.models.tables import (
    USER_MODEL,
    ExpenseCategory,
    Leave,
    ModelHasRole,
    Notification,
    Role,
    School,
    SchoolLeaveSetting,
    Staff,
    Student,
    TransportAttendanceEvent,
    TransportExpense,
    TransportGpsPoint,
    TransportTrip,
    TransportVehicle,
    User,
)
from app.services.mobile_auth import user_roles
from app.services.v1.school_academics import AcademicError
from app.services.v1.school_branches import resolve_required_branch_id
from app.services.v1.school_erp_transport import staff_for_user

_INDEXED = re.compile(r"^([A-Za-z0-9_]+)\[(\d+)\](?:\[([A-Za-z0-9_]+)\])?$")
# Dio ListFormat.multiCompatible emits roles[] and records[][user_id], not roles[0].
_EMPTY_BRACKETS = re.compile(r"^([A-Za-z0-9_]+)\[\](?:\[([A-Za-z0-9_]+)\])?$")


def _as_values(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    return [value]


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _dt(value: date | datetime | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return value.isoformat()


def _is_school_admin(db: Session, user: User) -> bool:
    return "School Admin" in user_roles(db, user.id)


def _int_list(body: dict[str, Any], key: str) -> list[int]:
    raw = body.get(key)
    values: list[Any] = []
    if isinstance(raw, list):
        values.extend(raw)
    elif isinstance(raw, str) and raw.strip().startswith("["):
        try:
            loaded = json.loads(raw)
        except json.JSONDecodeError:
            loaded = []
        if isinstance(loaded, list):
            values.extend(loaded)
        elif raw.strip():
            values.append(raw)
    elif raw not in (None, ""):
        values.append(raw)
    for form_key, form_value in body.items():
        match = _INDEXED.fullmatch(str(form_key))
        if match and match.group(1) == key and match.group(3) is None:
            values.append(form_value)
        empty = _EMPTY_BRACKETS.fullmatch(str(form_key))
        if empty and empty.group(1) == key and empty.group(2) is None:
            values.extend(_as_values(form_value))
    out: list[int] = []
    for item in values:
        try:
            out.append(int(item))
        except (TypeError, ValueError):
            continue
    return out


def _str_list(body: dict[str, Any], key: str) -> list[str]:
    raw = body.get(key)
    values: list[Any] = []
    if isinstance(raw, list):
        values.extend(raw)
    elif isinstance(raw, str) and raw.strip().startswith("["):
        try:
            loaded = json.loads(raw)
        except json.JSONDecodeError:
            loaded = []
        if isinstance(loaded, list):
            values.extend(loaded)
        elif raw.strip():
            values.append(raw)
    elif raw not in (None, ""):
        values.append(raw)
    for form_key, form_value in body.items():
        match = _INDEXED.fullmatch(str(form_key))
        if match and match.group(1) == key and match.group(3) is None:
            values.append(form_value)
        empty = _EMPTY_BRACKETS.fullmatch(str(form_key))
        if empty and empty.group(1) == key and empty.group(2) is None:
            values.extend(_as_values(form_value))
    return [str(item).strip() for item in values if str(item).strip()]


def _record_rows(body: dict[str, Any]) -> list[dict[str, Any]]:
    raw = body.get("records")
    if isinstance(raw, str) and raw.strip():
        try:
            loaded = json.loads(raw)
        except json.JSONDecodeError:
            loaded = None
        if isinstance(loaded, list):
            return [item for item in loaded if isinstance(item, dict)]
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    grouped: dict[int, dict[str, Any]] = {}
    for form_key, form_value in body.items():
        match = _INDEXED.fullmatch(str(form_key))
        if not match or match.group(1) != "records" or not match.group(3):
            continue
        grouped.setdefault(int(match.group(2)), {})[match.group(3)] = form_value
    if grouped:
        return [grouped[index] for index in sorted(grouped)]
    parallel: dict[str, list[Any]] = {}
    for form_key, form_value in body.items():
        match = _EMPTY_BRACKETS.fullmatch(str(form_key))
        if not match or match.group(1) != "records" or not match.group(2):
            continue
        parallel[match.group(2)] = _as_values(form_value)
    if not parallel:
        return []
    length = max(len(items) for items in parallel.values())
    rows: list[dict[str, Any]] = []
    for index in range(length):
        row: dict[str, Any] = {}
        for field, items in parallel.items():
            if index < len(items):
                row[field] = items[index]
        rows.append(row)
    return rows


def _leave_days(row: Leave) -> float:
    if row.from_date is None or row.to_date is None:
        return 0.0
    return float((row.to_date - row.from_date).days + 1)


def _user_brief(user: User | None) -> dict | None:
    if user is None:
        return None
    full = f"{user.first_name or ''} {user.last_name or ''}".strip()
    return {
        "id": user.id,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "full_name": full,
        "email": user.email,
        "mobile": user.mobile,
        "image": user.image or "",
    }


def _leave_files(db: Session, row: Leave) -> list:
    from app.services.v1.leave_attachments import mobile_files

    return mobile_files(db, row)


def _leave_item(db: Session, row: Leave) -> dict:
    user = db.get(User, row.user_id)
    if user is not None and user.school_id != row.school_id:
        user = None
    days = _leave_days(row)
    return {
        "id": row.id,
        "user_id": row.user_id,
        "reason": row.reason,
        "from_date": _dt(row.from_date),
        "to_date": _dt(row.to_date),
        "status": int(row.status or 0),
        "remarks": getattr(row, "remarks", None) or "",
        "school_id": row.school_id,
        "leave_master_id": row.leave_type_id,
        "created_at": _dt(row.created_at),
        "updated_at": _dt(row.updated_at),
        "days": days,
        "full_leave": days,
        "half_leave": 0,
        "total": days,
        "leave_detail": [],
        "file": _leave_files(db, row),
        "user": _user_brief(user),
    }


def _overlaps_month(row: Leave, month: int) -> bool:
    if row.from_date is None or row.to_date is None:
        return False
    return row.from_date.month <= month <= row.to_date.month or (
        row.from_date.month > row.to_date.month and (month >= row.from_date.month or month <= row.to_date.month)
    )


def list_leave_requests(db: Session, school: School, user: User) -> dict:
    if not _is_school_admin(db, user):
        return ok("Data Fetched Successfully", [])
    rows = list(
        db.scalars(
            select(Leave)
            .where(Leave.school_id == school.id, Leave.status == 0)
            .order_by(Leave.id.desc())
        )
    )
    return ok("Data Fetched Successfully", [_leave_item(db, row) for row in rows])


def decide_leave(db: Session, school: School, user: User, body: dict[str, Any]) -> dict:
    if not _is_school_admin(db, user):
        return fail("Unauthorized Access", code=403)
    try:
        leave_id = int(body.get("leave_id"))
        status = int(body.get("status"))
    except (TypeError, ValueError):
        return fail("The leave id and status are required.", code=VALIDATION_ERROR)
    if status not in (1, 2):
        return fail("Status must be 1 approved or 2 rejected.", code=VALIDATION_ERROR)
    row = db.get(Leave, leave_id)
    if row is None or row.school_id != school.id:
        return fail("Record not found", code=404)
    row.status = status
    remarks = body.get("remarks") if body.get("remarks") is not None else body.get("reason")
    if remarks is not None and hasattr(row, "remarks"):
        text = str(remarks).strip()[:255]
        row.remarks = text or None
    row.decided_by_user_id = user.id
    row.decided_at = _now()
    row.updated_at = _now()
    db.commit()
    db.refresh(row)
    return ok("Leave updated successfully", _leave_item(db, row))


def _monthly_allowance(db: Session, school_id: int) -> float:
    row = db.scalar(
        select(SchoolLeaveSetting).where(
            SchoolLeaveSetting.school_id == school_id,
            SchoolLeaveSetting.deleted_at.is_(None),
        )
    )
    if row is None or not row.policy_json:
        return 0.0
    try:
        policy = json.loads(row.policy_json)
    except json.JSONDecodeError:
        return 0.0
    if not isinstance(policy, dict):
        return 0.0
    raw = policy.get("monthly_allowed_leaves", policy.get("leaves", 0))
    try:
        return float(raw or 0)
    except (TypeError, ValueError):
        return 0.0


def user_leave_details(db: Session, school: School, actor: User, *, staff_id: int, session_year_id: int, month: int | None) -> dict:
    target = db.get(User, staff_id)
    if target is None or target.deleted_at is not None or target.school_id != school.id:
        return fail("Record not found", code=404)
    if target.id != actor.id and not _is_school_admin(db, actor):
        return fail("Unauthorized Access", code=403)
    rows = list(
        db.scalars(
            select(Leave).where(
                Leave.school_id == school.id,
                Leave.user_id == target.id,
                Leave.session_year_id == session_year_id,
            )
        )
    )
    if month is not None:
        rows = [row for row in rows if _overlaps_month(row, month)]
    taken = sum(_leave_days(row) for row in rows if int(row.status or 0) == 1)
    return ok(
        "Data Fetched Successfully",
        {
            "leave_details": [_leave_item(db, row) for row in rows],
            "taken_leaves": taken,
            "monthly_allowed_leaves": _monthly_allowance(db, school.id),
        },
    )


def send_staff_notification(db: Session, school: School, user: User, body: dict[str, Any]) -> dict:
    title = str(body.get("title") or "").strip()
    message = str(body.get("message") or "").strip()
    if not title or not message:
        return fail("Title and message are required.", code=VALIDATION_ERROR)
    user_ids = _int_list(body, "user_id")
    roles = _str_list(body, "roles")
    if user_ids:
        owned = set(
            db.scalars(
                select(User.id).where(
                    User.school_id == school.id,
                    User.deleted_at.is_(None),
                    User.id.in_(user_ids),
                )
            )
        )
        if owned != set(user_ids):
            return fail("One or more users are not in this school.", code=VALIDATION_ERROR)
    audience = {
        "type": str(body.get("type") or "users"),
        "user_ids": user_ids,
        "roles": roles,
    }
    now = _now()
    row = Notification(
        title=title[:255],
        body=message,
        status=1,
        school_id=school.id,
        created_by=str(user.id),
        audience_json=json.dumps(audience),
        delivery="queued",
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return ok("Notification sent successfully", {"id": row.id})


def delete_staff_notification(db: Session, school: School, user: User, body: dict[str, Any]) -> dict:
    try:
        notification_id = int(body.get("notification_id"))
    except (TypeError, ValueError):
        return fail("The notification id is required.", code=VALIDATION_ERROR)
    row = db.get(Notification, notification_id)
    if row is None or row.deleted_at is not None or row.school_id != school.id:
        return fail("Record not found", code=404)
    if not _is_school_admin(db, user) and str(row.created_by or "") != str(user.id):
        return fail("Unauthorized Access", code=403)
    row.deleted_at = _now()
    row.updated_at = _now()
    db.commit()
    return ok("Notification deleted successfully", {"id": row.id})


def users_by_role(db: Session, school: School, body: dict[str, Any]) -> dict:
    roles = _str_list(body, "roles")
    if not roles:
        return fail("At least one role is required.", code=VALIDATION_ERROR)
    try:
        page = max(1, int(body.get("page") or 1))
    except (TypeError, ValueError):
        page = 1
    page_size = 15
    search = str(body.get("search") or "").strip().lower()
    rows = list(
        db.scalars(
            select(User)
            .join(ModelHasRole, ModelHasRole.model_id == User.id)
            .join(Role, Role.id == ModelHasRole.role_id)
            .where(
                ModelHasRole.model_type == USER_MODEL,
                User.school_id == school.id,
                User.deleted_at.is_(None),
                Role.name.in_(roles),
                (Role.school_id == school.id) | (Role.school_id.is_(None)),
            )
            .distinct()
            .order_by(User.id.asc())
        )
    )
    if search:
        rows = [
            row
            for row in rows
            if search in f"{row.first_name} {row.last_name}".lower() or search in (row.email or "").lower()
        ]
    total = len(rows)
    last_page = max(1, (total + page_size - 1) // page_size)
    page_rows = rows[(page - 1) * page_size : page * page_size]
    data = []
    for row in page_rows:
        item = _user_brief(row) or {}
        item.update(
            {
                "gender": row.gender,
                "dob": _dt(row.dob),
                "current_address": row.current_address,
                "permanent_address": row.permanent_address,
                "occupation": row.occupation,
                "status": row.status,
                "school_id": row.school_id,
                "country_code": row.country_code,
                "full_name": item.get("full_name"),
                "roles": [{"id": None, "name": name} for name in sorted(user_roles(db, row.id))],
                "school": {"id": school.id, "name": school.name, "code": school.code},
            }
        )
        data.append(item)
    return ok(
        "Data Fetched Successfully",
        {"data": data, "current_page": page, "last_page": last_page, "total": total},
    )


def _parse_date(raw: Any) -> date | None:
    if raw is None or str(raw).strip() == "":
        return None
    text = str(raw).strip()[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def list_expense_categories(db: Session, school: School) -> dict:
    rows = list(
        db.scalars(
            select(ExpenseCategory)
            .where(ExpenseCategory.school_id == school.id, ExpenseCategory.deleted_at.is_(None))
            .order_by(ExpenseCategory.name.asc())
        )
    )
    return ok(
        "Data Fetched Successfully",
        [{"id": row.id, "name": row.name, "description": row.description or ""} for row in rows],
    )


def _expense_payload(row: TransportExpense) -> dict:
    return {
        "id": row.id,
        "vehicle_id": row.vehicle_id,
        "category_id": row.category_id,
        "title": row.title,
        "ref_no": row.ref_no,
        "amount": row.amount,
        "date": _dt(row.expense_date),
        "description": row.description or "",
        "staff_id": row.created_by_user_id,
    }


def create_transport_expense(db: Session, school: School, user: User, body: dict[str, Any]) -> dict:
    title = str(body.get("title") or "").strip()
    if not title:
        return fail("The title is required.", code=VALIDATION_ERROR)
    try:
        vehicle_id = int(body.get("vehicle_id"))
        category_id = int(body.get("category_id"))
        amount = float(body.get("amount"))
    except (TypeError, ValueError):
        return fail("Vehicle, category, and amount are required.", code=VALIDATION_ERROR)
    if amount < 0:
        return fail("Amount cannot be negative.", code=VALIDATION_ERROR)
    expense_date = _parse_date(body.get("date"))
    if expense_date is None:
        return fail("The date is required.", code=VALIDATION_ERROR)
    vehicle = db.get(TransportVehicle, vehicle_id)
    if vehicle is None or vehicle.deleted_at is not None or vehicle.school_id != school.id:
        return fail("Vehicle not found", code=404)
    category = db.get(ExpenseCategory, category_id)
    if category is None or category.deleted_at is not None or category.school_id != school.id:
        return fail("Category not found", code=404)
    try:
        branch_id = resolve_required_branch_id(db, school.id, vehicle.branch_id)
    except Exception as exc:
        return fail(str(getattr(exc, "detail", exc)), code=422)
    now = _now()
    row = TransportExpense(
        school_id=school.id,
        branch_id=branch_id,
        vehicle_id=vehicle.id,
        category_id=category.id,
        title=title[:255],
        ref_no=str(body.get("ref_no") or "")[:64],
        amount=amount,
        expense_date=expense_date,
        description=str(body.get("description") or "") or None,
        created_by_user_id=user.id,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return ok("Expense saved successfully", {"expense": _expense_payload(row)})


def list_transport_expenses(db: Session, school: School) -> dict:
    rows = list(
        db.scalars(
            select(TransportExpense)
            .where(TransportExpense.school_id == school.id, TransportExpense.deleted_at.is_(None))
            .order_by(TransportExpense.id.desc())
        )
    )
    return ok("Data Fetched Successfully", [{"expense": _expense_payload(row)} for row in rows])


def record_trip_location(db: Session, school: School, user: User, body: dict[str, Any]) -> dict:
    try:
        trip_id = int(body.get("trip_id"))
        lat = float(body.get("latitude"))
        lng = float(body.get("longitude"))
    except (TypeError, ValueError):
        return fail("Trip, latitude, and longitude are required.", code=VALIDATION_ERROR)
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return fail("Coordinates are out of range.", code=VALIDATION_ERROR)
    try:
        staff = staff_for_user(db, school.id, user)
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    trip = db.get(TransportTrip, trip_id)
    if trip is None or trip.deleted_at is not None or trip.school_id != school.id:
        return fail("Record not found", code=404)
    vehicle = db.get(TransportVehicle, trip.vehicle_id)
    assigned = {trip.driver_staff_id}
    if vehicle is not None and vehicle.school_id == school.id:
        assigned.update({vehicle.driver_staff_id, vehicle.helper_staff_id})
    if staff.id not in {item for item in assigned if item}:
        return fail("Not assigned to this trip", code=403)
    if trip.status != "in_progress":
        return fail("GPS accepted only for in-progress trips", code=422)
    now = _now()
    point = TransportGpsPoint(
        school_id=school.id,
        branch_id=trip.branch_id,
        trip_id=trip.id,
        vehicle_id=trip.vehicle_id,
        lat=lat,
        lng=lng,
        recorded_at=now,
        staff_id=staff.id,
        created_at=now,
        updated_at=now,
    )
    db.add(point)
    db.commit()
    return ok("Location saved", {"id": point.id, "trip_id": trip.id})


def create_transport_attendance(db: Session, school: School, user: User, body: dict[str, Any]) -> dict:
    try:
        trip_id = int(body.get("trip_id"))
        pickup_drop = int(body.get("pickup_drop"))
    except (TypeError, ValueError):
        return fail("Trip and pickup or drop are required.", code=VALIDATION_ERROR)
    if pickup_drop not in (0, 1):
        return fail("pickup_drop must be 0 or 1.", code=VALIDATION_ERROR)
    try:
        staff_for_user(db, school.id, user)
    except AcademicError as exc:
        return fail(exc.detail, code=exc.status_code)
    trip = db.get(TransportTrip, trip_id)
    if trip is None or trip.deleted_at is not None or trip.school_id != school.id:
        return fail("Record not found", code=404)
    if trip.status not in ("in_progress", "scheduled"):
        return fail("Attendance only for active trips", code=422)
    event_type = "board" if pickup_drop == 0 else "drop"
    saved = 0
    for record in _record_rows(body):
        status = str(record.get("status") or "").strip().lower()
        if status != "present":
            continue
        try:
            user_id = int(record.get("user_id"))
        except (TypeError, ValueError):
            return fail("Each attendance record needs a user id.", code=VALIDATION_ERROR)
        student = db.scalar(
            select(Student).where(
                Student.user_id == user_id,
                Student.school_id == school.id,
                Student.deleted_at.is_(None),
            )
        )
        if student is None:
            return fail("Student not found", code=404)
        existing = db.scalar(
            select(TransportAttendanceEvent).where(
                TransportAttendanceEvent.school_id == school.id,
                TransportAttendanceEvent.trip_id == trip.id,
                TransportAttendanceEvent.student_id == student.id,
                TransportAttendanceEvent.event_type == event_type,
                TransportAttendanceEvent.deleted_at.is_(None),
            )
        )
        if existing is not None:
            return fail("Duplicate attendance for this trip", code=409)
        now = _now()
        db.add(
            TransportAttendanceEvent(
                school_id=school.id,
                branch_id=trip.branch_id,
                trip_id=trip.id,
                student_id=student.id,
                event_type=event_type,
                recorded_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        saved += 1
    db.commit()
    return ok("Attendance saved", {"saved": saved})


def _commit_or_conflict(db: Session) -> dict | None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return fail("This value is already in use.", code=409)
    return None


def _require_school_admin(db: Session, user: User) -> dict | None:
    if not _is_school_admin(db, user):
        return fail("Unauthorized Access", code=403)
    return None


def _required_text(body: dict[str, Any], key: str, label: str, limit: int) -> tuple[str | None, dict | None]:
    value = str(body.get(key) or "").strip()
    if not value:
        return None, fail(f"{label} is required.", code=VALIDATION_ERROR)
    if len(value) > limit:
        return None, fail(f"{label} must be at most {limit} characters.", code=VALIDATION_ERROR)
    return value, None


def _optional_text(body: dict[str, Any], key: str, limit: int, label: str) -> tuple[str | None, dict | None]:
    if key not in body or body.get(key) is None:
        return None, None
    value = str(body.get(key)).strip()
    if len(value) > limit:
        return None, fail(f"{label} must be at most {limit} characters.", code=VALIDATION_ERROR)
    return value, None


def _profile_fields(body: dict[str, Any]) -> tuple[dict[str, Any] | None, dict | None]:
    fields: dict[str, Any] = {}
    for key, label, limit in (
        ("first_name", "First name", 128),
        ("last_name", "Last name", 128),
    ):
        value, error = _required_text(body, key, label, limit)
        if error:
            return None, error
        fields[key] = value
    email, error = _required_text(body, "email", "Email", 255)
    if error:
        return None, error
    if "@" not in email or email.startswith("@") or email.endswith("@"):
        return None, fail("Email is not valid.", code=VALIDATION_ERROR)
    fields["email"] = email.lower()
    mobile, error = _optional_text(body, "mobile", 255, "Mobile")
    if error:
        return None, error
    fields["mobile"] = mobile or None
    gender = str(body.get("gender") or "").strip().lower()
    if gender and gender not in {"male", "female"}:
        return None, fail("Gender must be male or female.", code=VALIDATION_ERROR)
    fields["gender"] = gender or None
    dob_raw = str(body.get("dob") or "").strip()
    if dob_raw:
        parsed = _parse_date(dob_raw)
        if parsed is None:
            return None, fail("Date of birth is not valid.", code=VALIDATION_ERROR)
        fields["dob"] = parsed
    else:
        fields["dob"] = None
    for key, label in (("current_address", "Current address"), ("permanent_address", "Permanent address")):
        value, error = _optional_text(body, key, 512, label)
        if error:
            return None, error
        fields[key] = value or None
    return fields, None


def _email_taken(db: Session, school_id: int, email: str, user_id: int) -> bool:
    existing = db.scalar(
        select(User.id).where(
            User.school_id == school_id,
            User.deleted_at.is_(None),
            User.id != user_id,
            func.lower(User.email) == email.lower(),
        )
    )
    return existing is not None


def _school_user(db: Session, school: School, user_id: int) -> User | None:
    user = db.get(User, user_id)
    if user is None or user.deleted_at is not None or user.school_id != school.id:
        return None
    return user


def _apply_profile(user: User, fields: dict[str, Any]) -> None:
    user.first_name = fields["first_name"]
    user.last_name = fields["last_name"]
    user.email = fields["email"]
    user.mobile = fields["mobile"]
    user.gender = fields["gender"]
    user.dob = fields["dob"]
    user.current_address = fields["current_address"]
    user.permanent_address = fields["permanent_address"]
    user.updated_at = _now()


def _public_user(user: User, extra: dict[str, Any] | None = None) -> dict:
    data = {
        "id": user.id,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "mobile": user.mobile or "",
        "gender": user.gender or "",
        "dob": _dt(user.dob),
        "current_address": user.current_address or "",
        "permanent_address": user.permanent_address or "",
    }
    if extra:
        data.update(extra)
    return data


def _parse_user_id(body: dict[str, Any]) -> tuple[int | None, dict | None]:
    try:
        user_id = int(body.get("user_id"))
    except (TypeError, ValueError):
        return None, fail("The user id is required.", code=VALIDATION_ERROR)
    if user_id <= 0:
        return None, fail("The user id is required.", code=VALIDATION_ERROR)
    return user_id, None


def update_managed_student(db: Session, school: School, actor: User, body: dict[str, Any]) -> dict:
    denied = _require_school_admin(db, actor)
    if denied:
        return denied
    user_id, error = _parse_user_id(body)
    if error:
        return error
    try:
        student_id = int(body.get("student_id"))
    except (TypeError, ValueError):
        return fail("The student id is required.", code=VALIDATION_ERROR)
    fields, error = _profile_fields(body)
    if error:
        return error
    admission_no, error = _required_text(body, "admission_no", "Admission number", 512)
    if error:
        return error
    roll_number = None
    if body.get("roll_number") not in (None, ""):
        try:
            roll_number = int(body.get("roll_number"))
        except (TypeError, ValueError):
            return fail("Roll number must be a whole number.", code=VALIDATION_ERROR)
        if roll_number < 0:
            return fail("Roll number must be a whole number.", code=VALIDATION_ERROR)
    user = _school_user(db, school, user_id)
    student = db.get(Student, student_id)
    if (
        user is None
        or student is None
        or student.deleted_at is not None
        or student.school_id != school.id
        or student.user_id != user.id
    ):
        return fail("Record not found", code=404)
    if _email_taken(db, school.id, fields["email"], user.id):
        return fail("A user with this email already exists in this school.", code=409)
    siblings = list(
        db.scalars(
            select(Student).where(
                Student.school_id == school.id,
                Student.branch_id == student.branch_id,
                Student.deleted_at.is_(None),
                Student.id != student.id,
            )
        )
    )
    wanted_admission = admission_no.lower()
    if any((row.admission_no or "").strip().lower() == wanted_admission for row in siblings):
        return fail("Admission number already exists in this school.", code=409)
    if roll_number is not None:
        clash = db.scalar(
            select(Student.id).where(
                Student.school_id == school.id,
                Student.session_year_id == student.session_year_id,
                Student.class_section_id == student.class_section_id,
                Student.roll_number == roll_number,
                Student.deleted_at.is_(None),
                Student.id != student.id,
            )
        )
        if clash is not None:
            return fail("Roll number already exists in this class.", code=409)
    _apply_profile(user, fields)
    student.admission_no = admission_no
    if roll_number is not None:
        student.roll_number = roll_number
    student.updated_at = _now()
    conflict = _commit_or_conflict(db)
    if conflict:
        return conflict
    db.refresh(user)
    db.refresh(student)
    return ok(
        "Updated successfully",
        _public_user(user, {"student_id": student.id, "admission_no": student.admission_no, "roll_number": student.roll_number}),
    )


def _staff_for_managed_user(db: Session, school: School, user_id: int) -> tuple[User | None, Staff | None]:
    user = _school_user(db, school, user_id)
    if user is None:
        return None, None
    staff = db.scalar(
        select(Staff).where(Staff.user_id == user.id, Staff.school_id == school.id)
    )
    return user, staff


def _apply_employee_id(db: Session, school: School, staff: Staff, body: dict[str, Any]) -> dict | None:
    if "employee_id" not in body:
        return None
    employee_id = str(body.get("employee_id") or "").strip() or None
    if employee_id is not None and len(employee_id) > 64:
        return fail("Employee ID must be at most 64 characters.", code=VALIDATION_ERROR)
    if employee_id is not None:
        clash = db.scalar(
            select(Staff.id).where(
                Staff.school_id == school.id,
                Staff.employee_id == employee_id,
                Staff.id != staff.id,
            )
        )
        if clash is not None:
            return fail("Employee ID already exists in this school.", code=409)
    staff.employee_id = employee_id
    return None


def update_managed_teacher(db: Session, school: School, actor: User, body: dict[str, Any]) -> dict:
    denied = _require_school_admin(db, actor)
    if denied:
        return denied
    user_id, error = _parse_user_id(body)
    if error:
        return error
    fields, error = _profile_fields(body)
    if error:
        return error
    user, staff = _staff_for_managed_user(db, school, user_id)
    if user is None or staff is None or "Teacher" not in user_roles(db, user.id):
        return fail("Record not found", code=404)
    if _email_taken(db, school.id, fields["email"], user.id):
        return fail("A user with this email already exists in this school.", code=409)
    employee_error = _apply_employee_id(db, school, staff, body)
    if employee_error:
        return employee_error
    _apply_profile(user, fields)
    conflict = _commit_or_conflict(db)
    if conflict:
        return conflict
    return ok("Updated successfully", _public_user(user, {"employee_id": staff.employee_id or ""}))


def update_managed_staff(db: Session, school: School, actor: User, body: dict[str, Any]) -> dict:
    denied = _require_school_admin(db, actor)
    if denied:
        return denied
    user_id, error = _parse_user_id(body)
    if error:
        return error
    fields, error = _profile_fields(body)
    if error:
        return error
    user, staff = _staff_for_managed_user(db, school, user_id)
    if user is None or staff is None:
        return fail("Record not found", code=404)
    if _email_taken(db, school.id, fields["email"], user.id):
        return fail("A user with this email already exists in this school.", code=409)
    employee_error = _apply_employee_id(db, school, staff, body)
    if employee_error:
        return employee_error
    _apply_profile(user, fields)
    conflict = _commit_or_conflict(db)
    if conflict:
        return conflict
    return ok("Updated successfully", _public_user(user, {"employee_id": staff.employee_id or ""}))
