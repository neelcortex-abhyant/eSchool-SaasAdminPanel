"""Offline coverage for Flutter Student/Parent stub-gap closures."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from types import SimpleNamespace

from fastapi.routing import APIRoute

from app.main import app
from app.services import mobile_flutter_compat as flutter
from app.services.mobile_flutter_compat import (
    _child_fee_details_item,
    _exam_online_item,
    _leave_item,
    leave_settings_flutter,
    parent_gateway_pay_unavailable,
)


def _paths() -> set[tuple[str, tuple[str, ...]]]:
    return {
        (route.path, tuple(sorted(route.methods or [])))
        for route in app.routes
        if isinstance(route, APIRoute)
    }


REQUIRED_METHODS = [
    ("/api/parent/fees", "GET"),
    ("/api/parent/fees-paid-list", "GET"),
    ("/api/parent/fees/fees-transactions", "GET"),
    ("/api/parent/fees/receipt", "GET"),
    ("/api/parent/fees/compulsory/pay", "POST"),
    ("/api/parent/fees/manual/compulsory/pay", "POST"),
    ("/api/parent/student/leave", "GET"),
    ("/api/parent/student/leave", "POST"),
    ("/api/parent/student/leave/cancel", "POST"),
    ("/api/student/get-online-exam-questions", "GET"),
    ("/api/student/submit-online-exam-answers", "POST"),
    ("/api/student/get-online-exam-result-list", "GET"),
    ("/api/student/get-online-exam-result", "GET"),
    ("/api/student/select-subjects", "POST"),
    ("/api/student/delete-assignment-submission", "POST"),
    ("/api/student/get-assignments-report", "GET"),
    ("/api/student/report", "GET"),
    ("/api/student-exan-result-pdf", "GET"),
    ("/api/student/id-card", "GET"),
    ("/api/certificate/assign", "POST"),
    ("/api/certificate/generate", "POST"),
    ("/api/users", "GET"),
    ("/api/users/chat/history", "GET"),
    ("/api/message", "GET"),
    ("/api/message", "POST"),
    ("/api/message/read", "POST"),
    ("/api/delete/message", "POST"),
    ("/api/pickup-points", "GET"),
    ("/api/transport/dashboard", "GET"),
    ("/api/transport/dashboard", "POST"),
    ("/api/transportation/live-route", "GET"),
    ("/api/transportation/live-route", "POST"),
    ("/api/semester", "GET"),
    ("/api/student/diary-categories", "GET"),
    ("/api/parent/diary-categories", "GET"),
    ("/api/parent/get-online-exam-list", "GET"),
]


def test_flutter_gap_routes_registered():
    methods_by_path: dict[str, set[str]] = {}
    for path, methods in _paths():
        methods_by_path.setdefault(path, set()).update(methods)
    missing = [
        (path, method)
        for path, method in REQUIRED_METHODS
        if method not in methods_by_path.get(path, set())
    ]
    assert missing == [], f"Missing Flutter compat routes: {missing}"


def test_gateway_pay_is_honest_unavailable():
    resp = parent_gateway_pay_unavailable()
    assert resp["error"] is True
    assert resp["code"] == 422
    assert "gateway" in resp["message"].lower()


def test_leave_item_shape():
    row = SimpleNamespace(
        id=9,
        from_date=date(2026, 1, 1),
        to_date=date(2026, 1, 3),
        reason="Sick",
        status=0,
        created_at=datetime(2026, 1, 1, 10, 0, 0),
    )
    item = _leave_item(row, child_id=12)
    assert item["id"] == 9
    assert item["child_id"] == 12
    assert item["total_days"] == 3.0
    assert item["org_from_date"] == "2026-01-01"
    assert item["status"] == 0


def test_leave_settings_flutter_shape_without_db_row(monkeypatch):
    class _FakeScalars:
        def __init__(self, rows):
            self._rows = rows

        def __iter__(self):
            return iter(self._rows)

    class _FakeDB:
        def scalar(self, *_a, **_k):
            return None

        def scalars(self, *_a, **_k):
            return _FakeScalars([])

    resp = leave_settings_flutter(_FakeDB(), school_id=1)
    assert resp["error"] is False
    data = resp["data"]
    assert "leave_settings" in data
    assert "public_holidays" in data
    assert isinstance(data["leave_settings"], list)
    assert data["leave_settings"][0]["school_id"] == 1


def test_exam_online_item_maps_assessment(monkeypatch):
    class _FakeDB:
        def get(self, model, pk):
            if model.__name__ == "Subject":
                return SimpleNamespace(
                    id=5, name="Math", code="M", bg_color="#fff", image="", medium_id=1, type="Theory", school_id=1
                )
            if model.__name__ == "ClassSection":
                return SimpleNamespace(id=2, class_id=2)
            return None

        def scalar(self, *_a, **_k):
            return SimpleNamespace(id=77)

    assessment = SimpleNamespace(
        id=15,
        school_id=1,
        class_section_id=2,
        subject_id=5,
        title="Unit Test",
        duration_minutes=30,
        available_from=datetime(2026, 3, 1, 9, 0, 0),
        available_until=datetime(2026, 3, 1, 12, 0, 0),
        session_year_id=2,
        total_marks=20,
        status="published",
    )
    student = SimpleNamespace(class_section_id=2)
    item = _exam_online_item(_FakeDB(), assessment, student)
    assert item["id"] == 15
    assert item["exam_key"] == 15
    assert item["class_subject"]["subject"]["name"] == "Math"
    assert item["title"] == "Unit Test"


def test_child_fee_details_uses_assignment_amounts(monkeypatch):
    amounts = {
        "total": 1000,
        "concession": 100,
        "payable": 900,
        "paid": 200,
        "balance": 700,
    }
    monkeypatch.setattr(
        flutter.erp_fees,
        "assignment_amounts",
        lambda *_a, **_k: {k: flutter.erp_fees.inr_quantize(v) for k, v in amounts.items()},
    )
    monkeypatch.setattr(flutter.erp_fees, "_active_installments", lambda *_a, **_k: [])
    monkeypatch.setattr(
        flutter.erp_fees, "_installment_allocated", lambda *_a, **_k: flutter.erp_fees.inr_quantize(0)
    )

    class _FakeScalars:
        def __init__(self, rows):
            self._rows = rows

        def __iter__(self):
            return iter(self._rows)

    class _FakeDB:
        def get(self, model, pk):
            name = getattr(model, "__name__", "")
            if name == "FeeStructure":
                return SimpleNamespace(
                    id=3, name="Tuition", session_year_id=2, class_id=2
                )
            if name == "SessionYear":
                return SimpleNamespace(id=2, name="2026-27")
            if name == "SchoolClass":
                return SimpleNamespace(id=2, name="Class 5")
            if name == "FeeType":
                return SimpleNamespace(id=1, name="Tuition", description="")
            return None

        def scalars(self, *_a, **_k):
            # First call structure amounts, second payments
            if not hasattr(self, "_n"):
                self._n = 0
            self._n += 1
            if self._n == 1:
                return _FakeScalars(
                    [
                        SimpleNamespace(
                            id=1, structure_id=3, fee_type_id=1, amount=1000
                        )
                    ]
                )
            return _FakeScalars([])

    assignment = SimpleNamespace(id=8, structure_id=3, student_id=12)
    item = _child_fee_details_item(_FakeDB(), 1, assignment)
    assert item["id"] == 8
    assert item["name"] == "Tuition"
    assert item["pending_amount"] == 700.0
    assert item["total_paid_amount"] == 200.0
    assert item["status"] == "Unpaid"
    assert item["compulsory_fees"][0]["fees_type"]["name"] == "Tuition"
