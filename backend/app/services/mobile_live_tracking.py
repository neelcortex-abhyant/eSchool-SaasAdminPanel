"""Signed live-tracking links and student-web tracking payloads.

Tokens are HMAC-signed and expire. They do not need a new table. A revoked
session secret invalidates outstanding links.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi.responses import JSONResponse
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.responses import fail, ok
from app.models.tables import (
    School,
    Staff,
    Student,
    TransportRoute,
    TransportStop,
    TransportVehicle,
    User,
)
from app.services.mobile_auth import user_roles
from app.services.mobile_portal import guardian_children, resolve_child_for_guardian, student_for_user
from app.services.v1.school_erp_transport import student_bus_status

TRACKING_MAX_AGE_SECONDS = 6 * 3600
POLL_INTERVAL_SEC = 8
LIVE_SECONDS = 90
DELAYED_SECONDS = 180


def tracking_serializer() -> URLSafeTimedSerializer:
    secret = get_settings().effective_session_secret
    if not secret:
        raise RuntimeError("SESSION_SECRET is not configured")
    return URLSafeTimedSerializer(secret, salt="eschool-live-tracking")


def student_web_origin() -> str:
    origins = get_settings().cors_origins
    for origin in origins:
        lowered = origin.lower()
        if "3001" in lowered or "student" in lowered:
            return origin.rstrip("/")
    if origins:
        return origins[0].rstrip("/")
    return "https://instituteera.com"


def mint_tracking_link(db: Session, school: School, user: User, requested_user_id: int | None) -> dict:
    student = resolve_tracking_student(db, school, user, requested_user_id)
    if student is None:
        return fail("Unauthorized Access", code=403)
    token = tracking_serializer().dumps(
        {"school_id": school.id, "student_id": student.id, "user_id": student.user_id}
    )
    live = student_bus_status(db, school.id, student.id)
    trip = live.get("active_trip") or live.get("trip") or {}
    expires = datetime.now(timezone.utc) + timedelta(seconds=TRACKING_MAX_AGE_SECONDS)
    return ok(
        "Tracking link created",
        {
            "url": f"{student_web_origin()}/live-tracking#tk={token}",
            "token": token,
            "trip_id": trip.get("id") or 0,
            "poll_interval_sec": POLL_INTERVAL_SEC,
            "expires_at": expires.isoformat(),
        },
    )


def resolve_tracking_student(
    db: Session, school: School, user: User, requested_user_id: int | None
) -> Student | None:
    roles = user_roles(db, user.id)
    if "Guardian" in roles or "Parent" in roles:
        if requested_user_id is None:
            children = guardian_children(db, user, school.id)
            return children[0] if len(children) == 1 else None
        return resolve_child_for_guardian(db, user, school, int(requested_user_id))
    student = student_for_user(db, user, school.id)
    if student is None:
        return None
    if requested_user_id is not None and int(requested_user_id) not in {
        int(student.id),
        int(student.user_id),
        int(user.id),
    }:
        return None
    return student


def student_live_tracking(db: Session, school: School, user: User, requested_user_id: int | None) -> dict:
    student = resolve_tracking_student(db, school, user, requested_user_id)
    if student is None:
        return fail("Unauthorized Access", code=403)
    return ok("Data Fetched Successfully", passenger_live_payload(db, school, student))


def tracking_session(db: Session, token: str | None):
    if not token:
        return JSONResponse({"error": True, "message": "Tracking token is required", "code": 401}, status_code=401)
    try:
        payload = tracking_serializer().loads(token, max_age=TRACKING_MAX_AGE_SECONDS)
    except SignatureExpired:
        return JSONResponse({"error": True, "message": "Tracking link expired", "code": 410}, status_code=410)
    except (BadSignature, RuntimeError, TypeError, ValueError):
        return JSONResponse({"error": True, "message": "Invalid tracking token", "code": 401}, status_code=401)
    if not isinstance(payload, dict):
        return JSONResponse({"error": True, "message": "Invalid tracking token", "code": 401}, status_code=401)
    school = db.get(School, int(payload.get("school_id") or 0))
    student = db.get(Student, int(payload.get("student_id") or 0))
    if (
        school is None
        or school.deleted_at is not None
        or student is None
        or student.deleted_at is not None
        or student.school_id != school.id
    ):
        return JSONResponse({"error": True, "message": "Invalid tracking token", "code": 401}, status_code=401)
    expires = datetime.now(timezone.utc) + timedelta(seconds=TRACKING_MAX_AGE_SECONDS)
    data = session_payload(db, school, student)
    data["expires_at"] = expires.isoformat()
    data["poll_interval_sec"] = POLL_INTERVAL_SEC
    return ok("Data Fetched Successfully", data)


def passenger_live_payload(db: Session, school: School, student: Student) -> dict:
    live = student_bus_status(db, school.id, student.id)
    assignment = live.get("assignment") or {}
    trip = live.get("active_trip")
    gps = live.get("latest_gps")
    route = db.get(TransportRoute, assignment.get("route_id")) if assignment.get("route_id") else None
    vehicle = db.get(TransportVehicle, (trip or {}).get("vehicle_id") or assignment.get("vehicle_id") or 0)
    driver = _staff_person(db, (trip or {}).get("driver_staff_id") or (vehicle.driver_staff_id if vehicle else None))
    location = _location_block(gps)
    tracking_status = location["tracking_status"] if location else "offline"
    return {
        "bus": None
        if vehicle is None
        else {"id": vehicle.id, "name": vehicle.name, "vehicle_number": vehicle.registration_no},
        "driver": driver,
        "route": None if route is None else {"id": route.id, "name": route.name},
        "trip": None
        if not trip
        else {
            "id": trip.get("id"),
            "type": "pickup",
            "status": "inprogress" if trip.get("status") == "in_progress" else trip.get("status"),
            "started_at": _clock(trip.get("started_at")),
        },
        "location": location,
        "tracking_status": tracking_status if trip else "offline",
        "poll_interval_sec": POLL_INTERVAL_SEC,
    }


def session_payload(db: Session, school: School, student: Student) -> dict:
    live = student_bus_status(db, school.id, student.id)
    passenger = passenger_live_payload(db, school, student)
    assignment = live.get("assignment") or {}
    trip = live.get("active_trip")
    user = db.get(User, student.user_id)
    stops = _route_stops(db, school.id, assignment.get("route_id"), assignment.get("stop_id"), trip)
    user_stop = next((stop for stop in stops if stop["is_user_stop"]), None)
    tracking_status = "no_trip"
    if trip:
        tracking_status = "live" if passenger.get("location") and passenger["location"]["tracking_status"] == "live" else "offline"
    elif assignment:
        tracking_status = "no_trip"
    return {
        "tracking_status": tracking_status,
        "student": {
            "id": student.id,
            "user_id": student.user_id,
            "name": _user_name(user),
        },
        "school": {
            "id": school.id,
            "name": school.name,
            "google_maps_api_key": "",
            "google_map_link": "",
        },
        "bus": passenger["bus"],
        "driver": passenger["driver"],
        "route": passenger["route"],
        "trip": None
        if not trip
        else {
            "id": trip.get("id"),
            "type": "pickup",
            "status": passenger["trip"]["status"] if passenger["trip"] else trip.get("status"),
            "date": (trip.get("scheduled_date") or "")[:10],
            "started_at": _clock(trip.get("started_at")),
            "shift_time": {"label": "", "from": "", "to": ""},
        },
        "location": passenger["location"],
        "last_reached_stop": None,
        "previous_location": "-",
        "next_location": user_stop["name"] if user_stop else "-",
        "user_stop": user_stop,
        "eta": None,
        "stops": stops,
    }


def _route_stops(
    db: Session,
    school_id: int,
    route_id: int | None,
    user_stop_id: int | None,
    trip: dict | None,
) -> list[dict]:
    if not route_id:
        return []
    rows = (
        db.query(TransportStop)
        .filter(
            TransportStop.school_id == school_id,
            TransportStop.route_id == route_id,
            TransportStop.deleted_at.is_(None),
        )
        .order_by(TransportStop.stop_order.asc(), TransportStop.id.asc())
        .all()
    )
    stops = []
    for row in rows:
        scheduled = row.pickup_time.isoformat() if row.pickup_time else ""
        stops.append(
            {
                "id": row.id,
                "name": row.name,
                "sequence": row.stop_order,
                "latitude": None,
                "longitude": None,
                "scheduled_time": scheduled,
                "estimated_time": scheduled,
                "actual_time": "Pending" if trip else "",
                "is_user_stop": user_stop_id is not None and row.id == user_stop_id,
            }
        )
    return stops


def _staff_person(db: Session, staff_id: int | None) -> dict | None:
    if not staff_id:
        return None
    staff = db.get(Staff, staff_id)
    if staff is None:
        return None
    user = db.get(User, staff.user_id)
    return {"id": staff.id, "name": _user_name(user)}


def _user_name(user: User | None) -> str:
    if user is None:
        return ""
    return f"{user.first_name} {user.last_name}".strip()


def _location_block(gps: dict | None) -> dict | None:
    if not gps or gps.get("lat") is None or gps.get("lng") is None:
        return None
    recorded = _parse_dt(gps.get("recorded_at"))
    age = 0
    if recorded is not None:
        age = max(0, int((datetime.utcnow() - recorded.replace(tzinfo=None)).total_seconds()))
    if age <= LIVE_SECONDS:
        status = "live"
    elif age <= DELAYED_SECONDS:
        status = "delayed"
    else:
        status = "offline"
    return {
        "latitude": float(gps["lat"]),
        "longitude": float(gps["lng"]),
        "updated_at": gps.get("recorded_at") or "",
        "age_sec": age,
        "is_stale": status != "live",
        "tracking_status": status,
    }


def _parse_dt(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if not value:
        return None
    text = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed


def _clock(value: Any) -> str:
    parsed = _parse_dt(value)
    if parsed is None:
        return str(value or "")
    return parsed.strftime("%H:%M:%S")
