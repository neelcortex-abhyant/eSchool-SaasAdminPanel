"""DB-free: School Admin password routes are registered (no duplicate services)."""

from __future__ import annotations

from fastapi.routing import APIRoute

from app.main import app


def test_auth_password_routes_registered_once():
    paths = {
        (route.path, tuple(sorted(route.methods or [])))
        for route in app.routes
        if isinstance(route, APIRoute)
    }
    assert ("/api/v1/auth/forgot-password", ("POST",)) in paths
    assert ("/api/v1/auth/reset-password", ("POST",)) in paths
    assert ("/api/v1/auth/change-password", ("POST",)) in paths
    # School Admins change their own password through /auth only. The two routes below set a
    # student's or parent's app password.
    school_admin_password = sorted(
        (route.path, tuple(sorted(route.methods or [])))
        for route in app.routes
        if isinstance(route, APIRoute) and "school-admin" in route.path and "password" in route.path
    )
    assert school_admin_password == [
        ("/api/v1/school-admin/parents/{parent_id}/reset-password", ("POST",)),
        ("/api/v1/school-admin/students/{student_id}/reset-password", ("POST",)),
    ]
