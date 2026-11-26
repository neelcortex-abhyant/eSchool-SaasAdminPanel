"""Offline coverage for admin-web API gaps closed 2026-11-26."""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import central_db
from app.api.v1.deps import AuthContext, get_branch_context, require_school_permission
from app.core.config import get_settings
from app.main import app
from app.models.tables import (
    Base,
    FeeConcession,
    FeeStructure,
    FeeType,
    School,
    Student,
    StudentTransportAssignment,
    TransportRoute,
    TransportStop,
    User,
)
from app.models.v1.roles import ROLE_SCHOOL_ADMIN
from app.services.v1 import school_academic_mgmt as mgmt
from app.services.v1 import school_domain as domain_svc
from app.services.v1.school_branches import BranchContext


@pytest.fixture(autouse=True)
def _reset_settings(monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("APP_DEBUG", "true")
    monkeypatch.setenv("SCHOOL_BASE_DOMAIN", "schoolsarthi.com")
    monkeypatch.setenv("SESSION_SECRET", "test-production-session-secret-32b")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _sqlite_functions(dbapi_conn, _):  # noqa: ANN001
        dbapi_conn.create_function(
            "btrim", 1, lambda s: s.strip() if isinstance(s, str) else s, deterministic=True
        )

    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _seed_school(db):
    school = School(
        name="Gap School",
        address="1 Test Lane",
        support_phone="",
        support_email="",
        tagline="",
        logo="",
        status=1,
        code="GAP01",
        domain="gap.schoolsarthi.com",
        domain_type="default",
        domain_verified=1,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db.add(school)
    db.commit()
    db.refresh(school)
    return school


def test_demo_request_persists(db):
    from app.services.v1 import demo_requests as demo_svc

    out = demo_svc.create_demo_request(
        db,
        {
            "name": "Ada Lovelace",
            "school_name": "Analytical Engine School",
            "email": "ada@example.com",
            "phone": "+91 98765 43210",
            "city": "Pune",
            "students": 120,
            "message": "Please schedule a demo.",
        },
    )
    assert out["status"] == "new"
    assert out["id"] > 0


def test_demo_request_route_registered():
    client = TestClient(app)
    # Unauthenticated public route exists (validation may 422 without body).
    response = client.post("/api/v1/public/demo-requests", json={})
    assert response.status_code in (201, 422)


def test_domain_settings_and_custom_domain_clear(db, monkeypatch):
    monkeypatch.setenv("SCHOOL_BASE_DOMAIN", "schoolsarthi.com")
    get_settings.cache_clear()
    school = _seed_school(db)
    settings = domain_svc.get_domain_settings(db, school.id)
    assert settings["slug"] == "gap"
    assert settings["domain_type"] == "default"
    assert settings["default_url"] == "https://gap.schoolsarthi.com"

    updated = domain_svc.set_custom_domain(db, school.id, "portal.gapschool.edu")
    assert updated["domain_type"] == "custom"
    assert updated["custom_domain"] == "portal.gapschool.edu"
    assert updated["domain_status"] == "pending"
    assert updated["verification"]["txt_value"].startswith("eschool-verify-")

    cleared = domain_svc.set_custom_domain(db, school.id, None)
    assert cleared["domain_type"] == "default"
    assert cleared["custom_domain"] is None


def test_certificate_placeholder_fill():
    filled = mgmt._fill_certificate_body(
        "This certifies that {student_name} of {{school_name}} passed.",
        {"student_name": "Riya Sharma", "school_name": "Gap School"},
    )
    assert filled == "This certifies that Riya Sharma of Gap School passed."


def test_update_transport_stop(db):
    school = _seed_school(db)
    route = TransportRoute(
        school_id=school.id,
        name="Route A",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db.add(route)
    db.commit()
    db.refresh(route)
    stop = TransportStop(
        school_id=school.id,
        route_id=route.id,
        name="Stop 1",
        stop_order=1,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db.add(stop)
    db.commit()
    db.refresh(stop)
    patched = mgmt.update_transport_stop(
        db, school.id, stop.id, {"name": "Main Gate", "stop_order": 2}
    )
    assert patched["name"] == "Main Gate"
    assert patched["stop_order"] == 2


def test_openapi_includes_new_routes():
    client = TestClient(app)
    # local env leaves docs open
    paths = set(client.get("/openapi.json").json()["paths"])
    assert "/api/v1/public/demo-requests" in paths
    assert "/api/v1/school-admin/domain" in paths
    assert "/api/v1/school-admin/domain/verify" in paths
    assert "/api/v1/school-admin/fee-concessions/{row_id}" in paths
    assert "/api/v1/school-admin/transport-stops/{row_id}" in paths
    assert "/api/v1/school-admin/student-transport-assignments/{row_id}" in paths
