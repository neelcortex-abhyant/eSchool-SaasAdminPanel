"""Super Admin platform backup / restore jobs.

When backup storage is configured, create writes a ``pg_dump`` custom-format
artifact and marks the row
``completed``. Restore never drops or reloads the live database — it records a
restore request when ``ALLOW_BACKUP_RESTORE`` is true and confirmation ==
``RESTORE``. The dump file can be downloaded for an operator-run restore.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.tables import PlatformBackup
from app.models.v1.user import User
from app.services.v1 import audit_service
from app.services.v1.school_academics import AcademicError, _commit, _envelope, _now, _page


def _iso(value) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _item(row: PlatformBackup) -> dict:
    """Metadata only — never include dump bytes."""
    return {
        "id": row.id,
        "created_by": row.created_by,
        "status": row.status,
        "size_bytes": row.size_bytes,
        "checksum": row.checksum,
        "storage_uri": row.storage_uri,
        "error_message": row.error_message,
        "expires_at": _iso(row.expires_at),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def _pg_dump_env(database_url: str) -> tuple[list[str], dict[str, str]]:
    raw = (database_url or "").strip()
    raw = raw.replace("postgresql+psycopg://", "postgresql://").replace("postgresql+psycopg2://", "postgresql://")
    parsed = urlparse(raw)
    if parsed.scheme not in {"postgresql", "postgres"} or not parsed.hostname:
        raise AcademicError(503, "Database URL is not a PostgreSQL URL")
    env = os.environ.copy()
    if parsed.password:
        env["PGPASSWORD"] = unquote(parsed.password)
    args = [
        "pg_dump",
        "--no-owner",
        "--format=custom",
        "--host",
        parsed.hostname,
        "--port",
        str(parsed.port or 5432),
        "--username",
        unquote(parsed.username or ""),
        "--dbname",
        unquote((parsed.path or "/").lstrip("/")),
    ]
    return args, env


def _run_pg_dump(database_url: str) -> bytes:
    if not shutil.which("pg_dump"):
        raise AcademicError(503, "pg_dump is not installed on this server")
    args, env = _pg_dump_env(database_url)
    try:
        result = subprocess.run(args, env=env, capture_output=True, timeout=600, check=False)
    except subprocess.TimeoutExpired as exc:
        raise AcademicError(503, "Database dump timed out") from exc
    if result.returncode != 0:
        raise AcademicError(503, "Database dump failed")
    if not result.stdout:
        raise AcademicError(503, "Database dump was empty")
    return result.stdout


def create_backup(db: Session, actor: User) -> dict:
    settings = get_settings()
    if not settings.backup_storage_configured:
        raise AcademicError(503, "Backup storage is not configured")

    now = _now()
    retention = max(1, int(settings.backup_retention_days or 30))
    expires_at = now + timedelta(days=retention)

    row = PlatformBackup(
        created_by=str(actor.id),
        status="pending",
        expires_at=expires_at,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    _commit(db)
    db.refresh(row)

    storage_root = Path(settings.backup_storage_path.strip())
    try:
        storage_root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        row.status = "failed"
        row.error_message = "Could not create backup storage directory"
        row.updated_at = _now()
        _commit(db)
        raise AcademicError(503, "Backup storage is not writable") from exc

    try:
        dump = _run_pg_dump(settings.neon_database_url)
        payload = dump
        suffix = ".dump"
        path = storage_root / f"platform_backup_{row.id}{suffix}"
        path.write_bytes(payload)
        checksum = hashlib.sha256(payload).hexdigest()
        row.status = "completed"
        row.size_bytes = len(payload)
        row.checksum = checksum
        row.storage_uri = str(path)
        row.error_message = None
        row.updated_at = _now()
        _commit(db)
    except AcademicError as exc:
        row.status = "failed"
        row.error_message = str(exc.detail)
        row.updated_at = _now()
        _commit(db)
        raise
    except OSError as exc:
        row.status = "failed"
        row.error_message = "Failed to write backup artifact"
        row.updated_at = _now()
        _commit(db)
        raise AcademicError(503, "Failed to write backup artifact") from exc

    db.refresh(row)
    audit_service.record_audit(
        db,
        actor=actor,
        action="backup.create",
        entity_type="platform_backup",
        entity_id=row.id,
        metadata={"status": row.status, "checksum": row.checksum},
    )
    return _item(row)


def backup_file(db: Session, backup_id: int) -> tuple[Path, str]:
    row = db.get(PlatformBackup, backup_id)
    if row is None:
        raise AcademicError(404, "Backup not found")
    if row.status != "completed" or not row.storage_uri:
        raise AcademicError(422, "This backup has no downloadable database copy")
    path = Path(row.storage_uri)
    if not path.is_file():
        raise AcademicError(404, "Backup file is missing")
    return path, path.name


def list_backups(db: Session, *, page: int = 1, page_size: int = 20) -> dict:
    page, page_size = _page(page, page_size)
    base = select(PlatformBackup)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.order_by(PlatformBackup.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return _envelope([_item(r) for r in rows], total, page, page_size)


def get_backup(db: Session, backup_id: int) -> dict:
    row = db.get(PlatformBackup, backup_id)
    if row is None:
        raise AcademicError(404, "Backup not found")
    return _item(row)


def request_restore(db: Session, actor: User, backup_id: int, confirmation: str) -> dict:
    settings = get_settings()
    if not settings.allow_backup_restore:
        raise AcademicError(403, "Backup restore is disabled")
    if (confirmation or "").strip() != "RESTORE":
        raise AcademicError(422, 'confirmation must be exactly "RESTORE"')

    row = db.get(PlatformBackup, backup_id)
    if row is None:
        raise AcademicError(404, "Backup not found")
    now = _now()
    if row.expires_at is not None and row.expires_at < now:
        raise AcademicError(422, "Backup has expired and cannot be restored")

    row.status = "restored_requested"
    row.updated_at = now
    _commit(db)
    db.refresh(row)
    audit_service.record_audit(
        db,
        actor=actor,
        action="backup.restore_requested",
        entity_type="platform_backup",
        entity_id=row.id,
        metadata={"status": row.status, "confirmation": "RESTORE"},
    )
    return {
        **_item(row),
        "message": (
            "Restore request recorded. The live database was not replaced. "
            "Download the dump and restore it on the database host."
        ),
    }
