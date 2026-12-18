"""Staff app: login -> home screen response shapes.

Regression: GET /api/staff/features-permission returned ``features`` as a list
of names (or null). The Staff app parses it with
``Map<String, String>.from(data['features'] ?? {})`` and checks module ids as
keys, so the home screen failed with
"type 'List<dynamic>' is not a subtype of type 'Map<dynamic, dynamic>'".

Each check mirrors the Dart parser of the call the home screen makes
(eschool-saas-staff: userDetailsRepository, statisticsRepository,
teacherRepository, leaveRepository, settingsRepository, UserDetails.fromJson).
Throwaway SQLite database only.
"""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.api.deps import central_db
from app.api.student_reads import FEATURE_IDS, ROLE_FEATURES
from app.core.security import hash_password
from app.main import app
from app.models.tables import SessionYear
from tests_offline import test_mobile_staff_gaps as fx

PASSWORD = "Probe-Pass-1"

# Staff app module ids (lib/utils/systemModulesAndPermissions.dart).
APP_MODULE_IDS = {1, 2, 3, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 20, 21, 22, 24}


@pytest.fixture(autouse=True)
def _settings(monkeypatch):
    yield from fx._reset_settings.__wrapped__(monkeypatch)


@pytest.fixture()
def db():
    yield from fx.db.__wrapped__()


def _client_for(db, role: str) -> tuple[TestClient, dict]:
    school = fx._school(db, "STAFFAPP", "staffapp@example.test")
    school.installed = 1
    db.add(SessionYear(name="2026", default=1, start_date=date(2026, 1, 1),
                       end_date=date(2026, 12, 31), school_id=school.id))
    db.commit()
    user = fx._user(db, school, "member@example.test", role)
    if role not in ("Teacher", "Staff", "Driver"):
        fx._staff(db, school, user)
    user.password = hash_password(PASSWORD)
    db.commit()
    app.dependency_overrides[central_db] = lambda: db
    return TestClient(app), {"school_code": "STAFFAPP", "email": "member@example.test"}


def _login(client: TestClient, creds: dict) -> dict:
    res = client.post("/api/teacher/login", data={**creds, "password": PASSWORD})
    body = res.json()
    assert res.status_code == 200 and body["error"] is False, body.get("message")
    return body


def _get(client: TestClient, path: str, token: str) -> dict:
    res = client.get(path, headers={"Authorization": f"Bearer {token}", "school-code": "STAFFAPP"})
    assert res.status_code == 200
    body = res.json()
    assert body["error"] is False, (path, body.get("message"))
    return body


def _assert_user_details(data: dict) -> None:
    # UserDetails.fromJson: Map.from(school/teacher/staff ?? {}), roles items Map.from.
    for key in ("school", "teacher", "staff"):
        assert data.get(key) is None or isinstance(data[key], dict), key
    assert isinstance(data.get("roles") or [], list)
    assert all(isinstance(r, dict) for r in data.get("roles") or [])


@pytest.fixture(autouse=True)
def _clear_overrides():
    yield
    app.dependency_overrides.pop(central_db, None)


@pytest.mark.parametrize("role", ["Teacher", "School Admin", "Staff", "Driver"])
def test_features_permission_matches_staff_app_parser(db, role):
    client, creds = _client_for(db, role)
    token = _login(client, creds)["token"]
    data = _get(client, "/api/staff/features-permission", token)["data"]

    # Map<String, String>.from(data['features'] ?? {})
    assert isinstance(data["features"], dict)
    assert all(isinstance(k, str) and isinstance(v, str) for k, v in data["features"].items())
    # isModuleEnabled(moduleId) checks the keys.
    assert {int(k) for k in data["features"]} <= APP_MODULE_IDS
    expected = {str(FEATURE_IDS[n]) for n in ROLE_FEATURES[role]}
    assert set(data["features"]) == expected
    # (data['permissions'] ?? []) as List, items toString()
    assert isinstance(data["permissions"], list)


def test_role_without_features_gets_empty_object_not_null_or_list(db):
    client, creds = _client_for(db, "Accountant")
    token = _login(client, creds)["token"]
    data = _get(client, "/api/staff/features-permission", token)["data"]
    assert data["features"] == {}
    assert isinstance(data["permissions"], list)


def test_every_role_feature_has_a_laravel_feature_id():
    for role, names in ROLE_FEATURES.items():
        for name in names:
            assert name in FEATURE_IDS, (role, name)
            assert FEATURE_IDS[name] in APP_MODULE_IDS, (role, name)


@pytest.mark.parametrize("role", ["Teacher", "School Admin"])
def test_login_to_home_screen_flow_shapes(db, role):
    client, creds = _client_for(db, role)
    body = _login(client, creds)
    token = body["token"]
    assert isinstance(token, str) and token
    _assert_user_details(body["data"])

    _assert_user_details(_get(client, "/api/profile", token)["data"])

    stats = _get(client, "/api/staff/counter", token)["data"]
    assert isinstance(stats, dict)  # result['data']['students'] ...

    for path in ("/api/staff/teachers", "/api/leaves?type=0", "/api/holidays"):
        items = _get(client, path, token)["data"]
        assert isinstance(items, list), path  # (result['data'] ?? []) as List
        assert all(isinstance(i, dict) for i in items), path  # Map.from(item)

    settings = _get(client, "/api/school-settings", token)["data"]
    assert isinstance(settings, dict)

    perms = _get(client, "/api/staff/features-permission", token)["data"]
    assert isinstance(perms["features"], dict)


def test_logout_then_login_again_returns_same_shapes(db):
    client, creds = _client_for(db, "Teacher")
    token = _login(client, creds)["token"]
    out = client.post("/api/logout", headers={"Authorization": f"Bearer {token}", "school-code": "STAFFAPP"})
    assert out.status_code == 200 and out.json()["error"] is False
    old = client.get("/api/staff/features-permission",
                     headers={"Authorization": f"Bearer {token}", "school-code": "STAFFAPP"}).json()
    assert old["error"] is True  # revoked token no longer works
    token2 = _login(client, creds)["token"]
    assert token2 != token
    data = _get(client, "/api/staff/features-permission", token2)["data"]
    assert isinstance(data["features"], dict)
