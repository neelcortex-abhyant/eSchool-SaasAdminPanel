"""Offline: IntegrityError mapping must not label NOT NULL as duplicate."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app.services.v1.db_integrity import raise_mapped_integrity_error
from app.services.v1.school_academics import AcademicError


def _ie(sqlstate: str) -> IntegrityError:
    orig = SimpleNamespace(sqlstate=sqlstate, pgcode=sqlstate)
    return IntegrityError("stmt", {}, orig)


def test_unique_maps_to_409_duplicate():
    with pytest.raises(AcademicError) as exc:
        raise_mapped_integrity_error(
            _ie("23505"),
            error_factory=lambda status, detail: AcademicError(status, detail),
        )
    assert exc.value.status_code == 409
    assert "already exists" in exc.value.detail.lower()


@pytest.mark.parametrize("state", ["23502", "23503", "23514", "99999"])
def test_non_unique_maps_to_500_not_duplicate(state):
    with pytest.raises(AcademicError) as exc:
        raise_mapped_integrity_error(
            _ie(state),
            error_factory=lambda status, detail: AcademicError(status, detail),
        )
    assert exc.value.status_code == 500
    assert "already exists" not in exc.value.detail.lower()
    assert "unable to save" in exc.value.detail.lower()
