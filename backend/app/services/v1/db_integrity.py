"""Map SQLAlchemy IntegrityError to safe API errors (never leak SQL/constraints).

Production enforces branch_id NOT NULL on Inventory B tables (Alembic 0046).
Unique violations remain 409 duplicates; NOT NULL / FK / other integrity failures
are logged and returned as a generic save error so clients are not told a
false "already exists".
"""

from __future__ import annotations

import logging
from typing import NoReturn

from sqlalchemy.exc import IntegrityError

logger = logging.getLogger(__name__)

# PostgreSQL SQLSTATEs (also used by psycopg).
_UNIQUE = "23505"
_NOT_NULL = "23502"
_FOREIGN = "23503"
_CHECK = "23514"


def _sqlstate(exc: IntegrityError) -> str | None:
    orig = getattr(exc, "orig", None)
    if orig is None:
        return None
    state = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if state:
        return str(state)
    # Fallback: class name heuristics when dialect wrappers differ.
    name = type(orig).__name__
    if "Unique" in name:
        return _UNIQUE
    if "NotNull" in name:
        return _NOT_NULL
    if "ForeignKey" in name:
        return _FOREIGN
    return None


def raise_mapped_integrity_error(
    exc: IntegrityError,
    *,
    duplicate_detail: str = "A record with these details already exists",
    save_detail: str = "Unable to save this record",
    error_factory=None,
) -> NoReturn:
    """Rollback already done by caller. Map integrity failure to an app error."""
    state = _sqlstate(exc)
    if state == _UNIQUE:
        err = (
            error_factory(409, duplicate_detail)
            if error_factory
            else _Httpish(409, duplicate_detail)
        )
        raise err from None
    logger.exception(
        "database_integrity_error sqlstate=%s kind=%s",
        state or "unknown",
        {
            _NOT_NULL: "not_null",
            _FOREIGN: "foreign_key",
            _CHECK: "check",
        }.get(state or "", "other"),
    )
    err = error_factory(500, save_detail) if error_factory else _Httpish(500, save_detail)
    raise err from None


class _Httpish(Exception):
    """Fallback when caller has no AcademicError type."""

    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)
