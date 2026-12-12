"""Safety guards of the per-process test database helpers (no database needed).

Run with ``--noconftest``: these tests never connect to Postgres, and every
SQL path is replaced by a stub that fails the test if it is reached.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from tests import pg_test_utils as ptu

FAKE_BASE = "postgresql+psycopg://u:p@db.example.invalid:5432/eschool_saas_test"


@pytest.fixture()
def no_sql(monkeypatch):
    calls = []
    monkeypatch.setattr(ptu, "_run_admin_sql", lambda url, fn: calls.append(url))
    return calls


# ---- F7: drop guard -------------------------------------------------------

@pytest.mark.parametrize(
    "name",
    [
        "eschool_saas_test",            # shared base test DB
        "neondb",                       # Neon default
        "postgres",
        "eschool_saas",                 # live-style name
        "eschool_saas_prod_s1_abcd_abcdef",
        "other_test_s123_abcd_abcdef",  # right shape, wrong prefix
        "xeschool_saas_test_s1_abcd_abcdef",
        "eschool_saas_test_s1_abcd_abcdef_x",
        "eschool_saas_test_s_abcd_abcdef",
        "eschool_saas_test_s1_ABCD_abcdef",
        "eschool_saas_test_s1_abcd_abcdef\"; DROP DATABASE neondb; --",
        "",
    ],
)
def test_drop_refuses_non_session_names_before_any_sql(name, no_sql):
    url = FAKE_BASE.rsplit("/", 1)[0] + "/" + name if name else FAKE_BASE.rsplit("/", 1)[0] + "/"
    with pytest.raises(RuntimeError, match="Refusing to drop"):
        ptu.drop_postgres_database(url)
    assert no_sql == []


def test_drop_accepts_only_exact_session_name(no_sql):
    ptu.drop_postgres_database(FAKE_BASE.replace("eschool_saas_test", "eschool_saas_test_s4242_ab12_c0ffee"))
    assert len(no_sql) == 1
    assert ptu.is_session_database_name("eschool_saas_test_s4242_ab12_c0ffee")
    assert not ptu.is_session_database_name("eschool_saas_test")


def test_stale_cleanup_only_drops_dead_same_host_session_dbs(monkeypatch):
    tag = ptu._host_tag()
    other = "0000" if tag != "0000" else "ffff"
    existing = [
        f"eschool_saas_test_s111_{tag}_aaaaaa",    # dead, ours -> drop
        f"eschool_saas_test_s222_{tag}_bbbbbb",    # alive, ours -> keep
        f"eschool_saas_test_s333_{other}_cccccc",  # other machine -> keep
        "eschool_saas_test",                       # base -> keep
        "eschool_saas_test_s6312_546b40",          # legacy format -> keep
    ]

    class Conn:
        def execute(self, *_a, **_k):
            class R:
                def all(self_inner):
                    return [(n,) for n in existing]
            return R()

    monkeypatch.setattr(ptu, "_run_admin_sql", lambda url, fn: fn(Conn()))
    monkeypatch.setattr(ptu, "_pid_alive", lambda pid: pid == 222)
    dropped_urls = []
    monkeypatch.setattr(ptu, "drop_postgres_database", lambda url: dropped_urls.append(url))
    assert ptu.drop_stale_session_databases(FAKE_BASE) == [f"eschool_saas_test_s111_{tag}_aaaaaa"]
    assert len(dropped_urls) == 1


# ---- F5: explicit TEST_DATABASE_URL --------------------------------------

def test_session_url_requires_explicit_test_database_url(monkeypatch, no_sql):
    monkeypatch.delenv(ptu._SESSION_ENV, raising=False)
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    monkeypatch.setenv("NEON_DATABASE_URL", FAKE_BASE.replace("eschool_saas_test", "eschool_saas"))
    monkeypatch.setattr(ptu, "_load_dotenv_values", lambda: {"NEON_DATABASE_URL": "x"})
    with pytest.raises(RuntimeError, match="TEST_DATABASE_URL is required"):
        ptu.session_test_database_url()
    assert no_sql == []  # nothing created or dropped
    assert ptu._SESSION_ENV not in os.environ


def test_session_url_uses_fixed_prefix_on_test_host(monkeypatch):
    monkeypatch.delenv(ptu._SESSION_ENV, raising=False)
    monkeypatch.setenv("TEST_DATABASE_URL", FAKE_BASE.replace("eschool_saas_test", "custom_ci_test"))
    monkeypatch.setattr(ptu, "drop_stale_session_databases", lambda base: [])
    created = []
    monkeypatch.setattr(ptu, "ensure_postgres_database", lambda url: created.append(url))
    monkeypatch.setattr(ptu.atexit, "register", lambda *a, **k: None)
    url = ptu.session_test_database_url()
    name = url.rsplit("/", 1)[1].split("?")[0]
    assert ptu.is_session_database_name(name)
    assert "db.example.invalid" in url
    assert created == [url]


# ---- F6: process liveness -------------------------------------------------

def test_own_process_is_alive():
    assert ptu._pid_alive(os.getpid()) is True


def test_exited_process_is_dead():
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    assert ptu._pid_alive(proc.pid) is False


class _FakeKernel32:
    def __init__(self, handle, last_error, exit_ok=True, exit_code=259):
        self._handle, self._err, self._exit_ok, self._code = handle, last_error, exit_ok, exit_code
        self.closed = False

    def OpenProcess(self, *_a):
        return self._handle

    def last_error(self):
        return self._err

    def GetExitCodeProcess(self, _h, code_ref):
        code_ref._obj.value = self._code
        return self._exit_ok

    def CloseHandle(self, _h):
        self.closed = True


@pytest.mark.skipif(os.name != "nt", reason="Windows liveness path")
def test_windows_access_denied_counts_as_alive():
    assert ptu._win_pid_alive(1234, kernel32=_FakeKernel32(0, ptu._WIN_ERROR_ACCESS_DENIED)) is True


@pytest.mark.skipif(os.name != "nt", reason="Windows liveness path")
def test_windows_only_invalid_parameter_counts_as_dead():
    assert ptu._win_pid_alive(1234, kernel32=_FakeKernel32(0, ptu._WIN_ERROR_INVALID_PARAMETER)) is False
    assert ptu._win_pid_alive(1234, kernel32=_FakeKernel32(0, 999)) is True  # unknown error -> alive


@pytest.mark.skipif(os.name != "nt", reason="Windows liveness path")
def test_windows_exit_code_and_query_failure():
    k = _FakeKernel32(77, 0, exit_code=0)
    assert ptu._win_pid_alive(1234, kernel32=k) is False and k.closed
    assert ptu._win_pid_alive(1234, kernel32=_FakeKernel32(77, 0, exit_ok=False)) is True


# ---- Live-endpoint separation ---------------------------------------------

LIVE_POOLER = "postgresql+psycopg://u:p@ep-live-thing-abc123-pooler.c-4.ap-southeast-1.aws.neon.tech/eschool_saas_v1"
LIVE_DIRECT_TEST = "postgresql+psycopg://u:p@ep-live-thing-abc123.c-4.ap-southeast-1.aws.neon.tech/eschool_saas_test"
OTHER_BRANCH = "postgresql+psycopg://u:p@ep-test-branch-xyz789-pooler.c-4.ap-southeast-1.aws.neon.tech/eschool_saas_test"


@pytest.mark.parametrize("test_url", [LIVE_DIRECT_TEST, LIVE_POOLER.replace("eschool_saas_v1", "eschool_saas_test")])
def test_test_url_on_live_endpoint_is_refused(monkeypatch, no_sql, test_url):
    monkeypatch.delenv(ptu._SESSION_ENV, raising=False)
    monkeypatch.setenv("NEON_DATABASE_URL", LIVE_POOLER)
    monkeypatch.setenv("TEST_DATABASE_URL", test_url)
    with pytest.raises(RuntimeError, match="same database server/endpoint"):
        ptu.session_test_database_url()
    assert no_sql == []


def test_test_url_on_separate_endpoint_is_allowed(monkeypatch):
    monkeypatch.setenv("NEON_DATABASE_URL", LIVE_POOLER)
    ptu.assert_test_host_separate_from_live(OTHER_BRANCH)  # no error
