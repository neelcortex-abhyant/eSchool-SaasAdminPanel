"""Shared pytest helpers for isolated PostgreSQL (never the live app DB)."""

from __future__ import annotations

import atexit
import hashlib
import os
import platform
import re
import secrets
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import create_engine, text

from app.core.db_urls import normalize_neon_database_url, replace_database_name, safe_url_target


def _load_dotenv_values() -> dict[str, str]:
    env_path = Path(__file__).resolve().parent.parent / ".env"
    values: dict[str, str] = {}
    if not env_path.exists():
        return values
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        values[key.strip()] = val.strip()
    return values


def resolve_test_database_url() -> str:
    """Return isolated Postgres URL for tests.

    Prefer TEST_DATABASE_URL. If unset, derive ``eschool_saas_test`` from
    NEON_DATABASE_URL on the same host (still isolated from the live app DB name).
    """
    dotenv = _load_dotenv_values()
    explicit = (os.environ.get("TEST_DATABASE_URL") or dotenv.get("TEST_DATABASE_URL") or "").strip()
    if explicit:
        url = normalize_neon_database_url(explicit)
    else:
        neon = (os.environ.get("NEON_DATABASE_URL") or dotenv.get("NEON_DATABASE_URL") or "").strip()
        if not neon:
            raise RuntimeError(
                "Set TEST_DATABASE_URL (or NEON_DATABASE_URL to derive eschool_saas_test). "
                "Do not run pytest against the live app database."
            )
        url = replace_database_name(neon, "eschool_saas_test")

    target = safe_url_target(url)
    live = safe_url_target(
        normalize_neon_database_url(
            (os.environ.get("NEON_DATABASE_URL") or dotenv.get("NEON_DATABASE_URL") or url)
        )
    )
    if target.get("database") and live.get("database") and target["database"] == live["database"]:
        # Only block when both resolve to the same DB name AND caller did not
        # explicitly set a different TEST URL pointing at a dedicated test DB.
        if not (os.environ.get("ALLOW_LIVE_DB_TESTS") == "1"):
            if (target.get("database") or "").endswith("_test"):
                pass
            else:
                raise RuntimeError(
                    f"Refusing to run tests against live database {target.get('database')!r}. "
                    "Set TEST_DATABASE_URL to an isolated Postgres database (name ending _test)."
                )
    return url


def _run_admin_sql(url: str, fn) -> None:
    """Run ``fn(conn)`` on the host's maintenance DB (postgres, else neondb)."""
    normalized = normalize_neon_database_url(url)
    try:
        admin = create_engine(
            replace_database_name(normalized, "postgres"), isolation_level="AUTOCOMMIT", pool_pre_ping=True
        )
        with admin.connect() as conn:
            fn(conn)
        admin.dispose()
    except Exception:
        # Neon may not allow connecting to "postgres"; try neondb.
        admin = create_engine(
            replace_database_name(normalized, "neondb"), isolation_level="AUTOCOMMIT", pool_pre_ping=True
        )
        with admin.connect() as conn:
            fn(conn)
        admin.dispose()


def ensure_postgres_database(url: str) -> None:
    """Create the target database on the Neon/Postgres host if missing."""
    db_name = safe_url_target(normalize_neon_database_url(url)).get("database")
    if not db_name:
        raise RuntimeError("TEST_DATABASE_URL missing database name")

    def create(conn) -> None:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": db_name}
        ).scalar()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{db_name}"'))

    _run_admin_sql(url, create)


def drop_postgres_database(url: str) -> None:
    """Drop a per-session test database (best effort, never the base/live DB)."""
    db_name = safe_url_target(normalize_neon_database_url(url)).get("database") or ""
    if not is_session_database_name(db_name):
        raise RuntimeError(f"Refusing to drop non-session database {db_name!r}")
    try:
        _run_admin_sql(
            url, lambda conn: conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'))
        )
    except Exception as exc:  # pragma: no cover - cleanup must not fail the run
        print(f"warning: could not drop test database {db_name}: {exc}")


_SESSION_ENV = "ESCHOOL_PYTEST_SESSION_DATABASE_URL"
# Session databases are ALWAYS named eschool_saas_test_s<pid>_<host4>_<hex6>,
# whatever the base TEST_DATABASE_URL name is, so the drop guard can demand
# this exact prefix. The base DB ``eschool_saas_test`` itself never matches.
SESSION_DB_PREFIX = "eschool_saas_test_s"
_SESSION_DB_RE = re.compile(re.escape(SESSION_DB_PREFIX) + r"([0-9]+)_([0-9a-f]{4})_[0-9a-f]{6}")


def is_session_database_name(name: str) -> bool:
    """True only for per-process test DB names; checked before any DROP SQL."""
    return bool(name) and _SESSION_DB_RE.fullmatch(name) is not None


def _host_tag() -> str:
    """Short, stable tag for this machine (keeps cleanup to our own databases)."""
    return hashlib.sha1(platform.node().encode("utf-8")).hexdigest()[:4]


_WIN_ERROR_ACCESS_DENIED = 5
_WIN_ERROR_INVALID_PARAMETER = 87  # no process with that id
_WIN_STILL_ACTIVE = 259


def _win_kernel32():
    import ctypes

    return ctypes.WinDLL("kernel32", use_last_error=True)


def _win_pid_alive(pid: int, kernel32=None) -> bool:
    """Windows liveness. Only a definite "no such process" counts as dead.

    Access denied (another user's / elevated process) is treated as ALIVE:
    lacking permission is never proof that a process has exited.
    """
    import ctypes

    k32 = kernel32 or _win_kernel32()
    handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        err = ctypes.get_last_error() if kernel32 is None else k32.last_error()
        return err != _WIN_ERROR_INVALID_PARAMETER  # access denied / unknown => alive
    try:
        code = ctypes.c_ulong()
        if not k32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True  # cannot tell => keep its database
        return code.value == _WIN_STILL_ACTIVE
    finally:
        k32.CloseHandle(handle)


def _pid_alive(pid: int) -> bool:
    """Conservative: returns False only when the process definitely does not exist.

    A reused pid reads as alive, which only means a stale DB is kept (safe).
    """
    if pid <= 0:
        return False
    if os.name == "nt":
        return _win_pid_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def drop_stale_session_databases(base_url: str) -> list[str]:
    """Drop session DBs left by killed runs on THIS machine (dead pid only).

    ``atexit`` does not run when pytest is killed, so those databases would
    otherwise accumulate. Databases of live runs, other machines, the base
    test DB and any non-session DB are never touched.
    """
    prefix = SESSION_DB_PREFIX
    tag = _host_tag()
    found: list[str] = []
    _run_admin_sql(
        base_url,
        lambda conn: found.extend(
            r[0]
            for r in conn.execute(
                text("SELECT datname FROM pg_database WHERE datname LIKE :p"), {"p": prefix + "%"}
            ).all()
        ),
    )
    dropped = []
    for name in found:
        m = _SESSION_DB_RE.fullmatch(name)
        if not m or m.group(2) != tag or _pid_alive(int(m.group(1))):
            continue
        drop_postgres_database(replace_database_name(base_url, name))
        dropped.append(name)
    return dropped


def _server_identity(url: str) -> str:
    """Host identity for comparison: Neon endpoint id (pooler/direct alike) or host."""
    host = (safe_url_target(normalize_neon_database_url(url)).get("host") or "").lower()
    first = host.split(".", 1)[0]
    if host.endswith(".neon.tech") and first.startswith("ep-"):
        return first.removesuffix("-pooler")
    return host


def assert_test_host_separate_from_live(test_url: str) -> None:
    """Refuse a TEST_DATABASE_URL on the same server/endpoint as the live DB.

    A different database name on the live Neon endpoint still shares its compute,
    connection limits and maintenance DB; tests create/drop databases there.
    """
    live = (os.environ.get("NEON_DATABASE_URL") or _load_dotenv_values().get("NEON_DATABASE_URL") or "").strip()
    if not live or live == os.environ.get(_SESSION_ENV):
        return
    if _server_identity(test_url) == _server_identity(live):
        raise RuntimeError(
            "TEST_DATABASE_URL points at the same database server/endpoint as NEON_DATABASE_URL. "
            "Use a separately hosted test database (e.g. a dedicated Neon branch or project)."
        )


def session_test_database_url() -> str:
    """Per-pytest-process database, so concurrent runs cannot wipe each other.

    Fixtures run ``DROP SCHEMA public CASCADE`` before tests; on one shared
    database a second pytest process destroys the first one's tables mid-test.
    Each process gets ``eschool_saas_test_s<pid>_<host>_<hex>`` on the TEST_DATABASE_URL host (created now, dropped at exit);
    every conftest in the same process reuses it via an env var.
    Set ``TEST_DATABASE_SHARED=1`` to use the shared base database instead.
    """
    cached = os.environ.get(_SESSION_ENV)
    if cached:
        return cached
    explicit = (os.environ.get("TEST_DATABASE_URL") or _load_dotenv_values().get("TEST_DATABASE_URL") or "").strip()
    if not explicit:
        # Never derive a create/drop target from NEON_DATABASE_URL alone: that
        # could point test DB creation at the production cluster.
        raise RuntimeError(
            "TEST_DATABASE_URL is required to run Postgres tests (set it in the environment "
            "or backend/.env to a dedicated test database host). Refusing to derive a test "
            "database from NEON_DATABASE_URL."
        )
    assert_test_host_separate_from_live(explicit)
    base = resolve_test_database_url()
    if os.environ.get("TEST_DATABASE_SHARED") == "1":
        url = base
    else:
        drop_stale_session_databases(base)
        name = f"{SESSION_DB_PREFIX}{os.getpid()}_{_host_tag()}_{secrets.token_hex(3)}"
        url = replace_database_name(base, name)
        ensure_postgres_database(url)
        atexit.register(drop_postgres_database, url)
    os.environ[_SESSION_ENV] = url
    return url


def reset_schema_with_reconnect(url: str, create_schema, reset_engines) -> None:
    """Wipe + recreate the test schema; retry ONCE if Neon drops the connection.

    Neon's pooler occasionally closes a fresh connection mid-DDL
    (``server closed the connection unexpectedly``). Only that connection-level
    error is retried, with new engines; anything else, or a second failure,
    is raised so real setup problems still fail the test.
    """
    from sqlalchemy.exc import OperationalError

    for attempt in (1, 2):
        try:
            wipe_public_schema(url)
            create_schema()
            return
        except OperationalError:
            if attempt == 2:
                raise
            reset_engines()


def wipe_public_schema(url: str) -> None:
    engine = create_engine(normalize_neon_database_url(url), pool_pre_ping=True)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
        conn.execute(text("GRANT ALL ON SCHEMA public TO public"))
    engine.dispose()
