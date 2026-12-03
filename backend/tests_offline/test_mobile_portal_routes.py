"""Offline: mobile portal routes override stubs; login helpers behave correctly."""

from __future__ import annotations

from fastapi.routing import APIRoute

from app.main import app
from app.services.mobile_auth import is_valid_school_code, normalize_school_code


def _paths() -> set[tuple[str, tuple[str, ...]]]:
    return {
        (route.path, tuple(sorted(route.methods or [])))
        for route in app.routes
        if isinstance(route, APIRoute)
    }


def test_student_forgot_password_route_registered():
    assert ("/api/student/forgot-password", ("POST",)) in _paths()


def test_student_lessons_and_exam_marks_registered():
    paths = _paths()
    assert ("/api/student/lessons", ("GET",)) in paths
    assert ("/api/student/exam-marks", ("GET",)) in paths
    assert ("/api/student/class-subjects", ("GET",)) in paths
    assert ("/api/student/get-online-exam-list", ("GET",)) in paths
    assert ("/api/student/submit-assignment", ("POST",)) in paths


def test_parent_portal_routes_registered():
    paths = _paths()
    assert ("/api/parent/timetable", ("GET",)) in paths
    assert ("/api/parent/assignments", ("GET",)) in paths
    assert ("/api/parent/lessons", ("GET",)) in paths
    assert ("/api/parent/exam-marks", ("GET",)) in paths
    assert ("/api/parent/get-child-profile-data", ("GET",)) in paths
    assert ("/api/teachers", ("GET",)) in paths
    assert ("/api/leave-settings", ("GET",)) in paths


def test_school_code_helpers():
    assert normalize_school_code(" demo-a ") == "DEMO-A"
    assert is_valid_school_code("DEMO_A-1")
    assert not is_valid_school_code("DEMO!")
