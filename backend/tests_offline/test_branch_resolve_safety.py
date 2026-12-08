"""Offline: multi-branch resolution must not invent a default branch."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.services.v1.school_branches import BranchError, resolve_required_branch_id


def test_explicit_branch_must_belong_to_school():
    db = MagicMock()
    db.get.return_value = SimpleNamespace(
        id=9, school_id=2, deleted_at=None, status=1, is_default=0
    )
    with pytest.raises(BranchError) as exc:
        resolve_required_branch_id(db, school_id=1, branch_id=9)
    assert exc.value.status_code == 422


def test_multi_active_branches_require_explicit_id(monkeypatch):
    db = MagicMock()
    b1 = SimpleNamespace(id=1, school_id=1, deleted_at=None, status=1, is_default=1)
    b2 = SimpleNamespace(id=2, school_id=1, deleted_at=None, status=1, is_default=0)

    def _active(_db, school_id):
        assert school_id == 1
        return [b1, b2]

    monkeypatch.setattr(
        "app.services.v1.school_branches._active_branches", _active
    )
    with pytest.raises(BranchError) as exc:
        resolve_required_branch_id(db, school_id=1, branch_id=None)
    assert "multiple branches" in exc.value.detail.lower()


def test_single_active_branch_autofills(monkeypatch):
    db = MagicMock()
    b1 = SimpleNamespace(id=7, school_id=1, deleted_at=None, status=1, is_default=1)

    monkeypatch.setattr(
        "app.services.v1.school_branches._active_branches",
        lambda _db, _sid: [b1],
    )
    assert resolve_required_branch_id(db, school_id=1, branch_id=None) == 7
