"""Payroll concurrency handling without a database (run with --noconftest).

The real DB-backed race test lives in tests/v1/test_school_admin_payroll_process.py.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app.services.v1 import school_erp_payroll as pr
from app.services.v1.school_academics import AcademicError


class FakeQuery:
    def __init__(self, result):
        self._result = result

    def filter(self, *_a, **_k):
        return self

    def first(self):
        return self._result


class FakeDB:
    def __init__(self, dialect="postgresql", key_run=None):
        self.dialect = dialect
        self.key_run = key_run
        self.executed = []
        self.rollbacks = 0

    def get_bind(self):
        return SimpleNamespace(dialect=SimpleNamespace(name=self.dialect))

    def execute(self, stmt, params=None):
        self.executed.append((str(stmt), params))

    def query(self, *_a):
        return FakeQuery(self.key_run)

    def rollback(self):
        self.rollbacks += 1


def _integrity():
    return IntegrityError("INSERT payroll_runs", {}, Exception("duplicate key"))


@pytest.fixture()
def conflict(monkeypatch):
    def raise_conflict(*_a, **_k):
        raise _integrity()

    monkeypatch.setattr(pr, "_process_payroll_locked", raise_conflict)
    monkeypatch.setattr(pr, "_process_result", lambda db, school_id, run: {"run_id": run.id, "replayed": True})


def test_lock_taken_per_school_and_month_on_postgres():
    db = FakeDB()
    pr._lock_payroll_period(db, 13, "2026-12")
    assert len(db.executed) == 1
    sql, params = db.executed[0]
    assert "pg_advisory_xact_lock" in sql
    assert params == {"k": "payroll_process:13:2026-12"}


def test_lock_skipped_on_non_postgres():
    db = FakeDB(dialect="sqlite")
    pr._lock_payroll_period(db, 13, "2026-12")
    assert db.executed == []


def test_conflict_same_key_same_month_replays_winner(conflict, monkeypatch):
    db = FakeDB(key_run=SimpleNamespace(id=7, period_label="2026-12"))
    out = pr.process_payroll(db, 13, {"month": "2026-12"}, idempotency_key="k1")
    assert out == {"run_id": 7, "replayed": True}
    assert db.rollbacks >= 1  # failed transaction rolled back before re-reading


def test_conflict_same_key_other_month_is_409(conflict):
    db = FakeDB(key_run=SimpleNamespace(id=7, period_label="2026-11"))
    with pytest.raises(AcademicError) as exc:
        pr.process_payroll(db, 13, {"month": "2026-12"}, idempotency_key="k1")
    assert exc.value.status_code == 409
    assert "already used for payroll 2026-11" in exc.value.detail


def test_conflict_different_key_same_month_is_409_not_500(conflict, monkeypatch):
    monkeypatch.setattr(pr, "_processed_run_for_period", lambda db, s, p: SimpleNamespace(id=9))
    db = FakeDB(key_run=None)
    with pytest.raises(AcademicError) as exc:
        pr.process_payroll(db, 13, {"month": "2026-12"}, idempotency_key="other")
    assert exc.value.status_code == 409
    assert exc.value.detail == "Payroll period already processed"


def test_conflict_without_visible_winner_is_409(conflict, monkeypatch):
    monkeypatch.setattr(pr, "_processed_run_for_period", lambda db, s, p: None)
    db = FakeDB()
    with pytest.raises(AcademicError) as exc:
        pr.process_payroll(db, 13, {"month": "2026-12"})
    assert exc.value.status_code == 409


def test_other_errors_roll_back_and_propagate(monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("calc failed")

    monkeypatch.setattr(pr, "_process_payroll_locked", boom)
    db = FakeDB()
    with pytest.raises(RuntimeError):
        pr.process_payroll(db, 13, {"month": "2026-12"})
    assert db.rollbacks == 1


def test_success_ends_transaction(monkeypatch):
    monkeypatch.setattr(pr, "_process_payroll_locked", lambda *a, **k: {"processed": 1})
    db = FakeDB()
    assert pr.process_payroll(db, 13, {"month": "2026-12"}) == {"processed": 1}
    assert db.rollbacks == 1  # releases the advisory lock on replay/no-op paths
