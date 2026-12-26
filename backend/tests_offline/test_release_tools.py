"""Release tools under ops/: SQL safety rules, and the HostDzire wrapper against fake docker/curl."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash")

_spec = importlib.util.spec_from_file_location("check_migrations", ROOT / "ops" / "ci" / "check_migrations.py")
check_migrations = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_migrations)


@pytest.mark.parametrize("statement", [
    "DROP TABLE students",
    "ALTER TABLE students DROP COLUMN email",
    "ALTER TABLE students DROP CONSTRAINT uq_x",
    "TRUNCATE fees",
    "DELETE FROM students WHERE id = 1",
    "WITH old AS (SELECT 1) DELETE FROM students",
    "UPDATE students SET name = 'x'",
    "UPDATE public.students AS s SET name = 'x'",
    "INSERT INTO a VALUES (1) ON CONFLICT (id) DO UPDATE SET b = 2",
    "ALTER TABLE students ALTER COLUMN age TYPE BIGINT",
    "ALTER TABLE students ALTER COLUMN age SET NOT NULL",
    "ALTER TABLE students ADD COLUMN code VARCHAR(10) NOT NULL",
    "ALTER TABLE students RENAME COLUMN a TO b",
    "DO $$ BEGIN PERFORM 1; END $$",
])
def test_risky_sql_is_flagged(statement):
    assert check_migrations.scan_sql(statement + ";")


@pytest.mark.parametrize("statement", [
    "CREATE TABLE t (id BIGINT NOT NULL, note TEXT, FOREIGN KEY(id) REFERENCES a (id) ON DELETE CASCADE)",
    "CREATE INDEX ix ON t (id)",
    "ALTER TABLE t ADD COLUMN code VARCHAR(10)",
    "ALTER TABLE t ADD COLUMN flag INTEGER DEFAULT '0' NOT NULL",
    "ALTER TABLE t ALTER COLUMN code DROP NOT NULL",
    "UPDATE alembic_version SET version_num='b' WHERE alembic_version.version_num = 'a'",
    "COMMENT ON TABLE t IS 'DROP TABLE; DELETE FROM x'",
    "-- DROP TABLE t\nSELECT 1",
])
def test_additive_sql_is_allowed(statement):
    assert check_migrations.scan_sql(statement + ";") == []


def test_repository_has_one_head():
    revisions = check_migrations.read_revisions(ROOT / "backend" / "alembic" / "versions")
    assert check_migrations.single_head(revisions) == "20261217_0050"


def test_two_heads_and_gaps_are_rejected():
    with pytest.raises(ValueError, match="one head"):
        check_migrations.single_head({"a": (), "b": ("a",), "c": ("a",)})
    with pytest.raises(ValueError, match="missing"):
        check_migrations.single_head({"b": ("a",)})


OLD, NEW = "a" * 40, "b" * 40
BACKEND = "ghcr.io/neelcortex-abhyant/school-erp-backend@sha256:" + "1" * 64
FRONTEND = "ghcr.io/neelcortex-abhyant/school-erp-frontend@sha256:" + "2" * 64

DOCKER = r"""#!/usr/bin/env bash
echo "$*" >>"$FAKE/docker.log"
case "$*" in
  "image inspect -f {{index"*) cat "$FAKE/label" ;;
  "inspect -f {{.Image}} instituteera-api") echo sha256:old ;;
  "rm -f school-erp-web") rm -f "$FAKE/web" ;;
  compose*)
    env_file=$3
    sha=$(sed -n 's/^RELEASE_SHA=//p' "$env_file")
    case "$*" in
      *" up "*) echo "$sha" >"$FAKE/api"; case "$*" in *" web") echo "$sha" >"$FAKE/web" ;; esac ;;
      *" current") echo "$(cat "$FAKE/revision") (head)" ;;
      *" heads") echo "$(cat "$FAKE/head") (head)" ;;
      *" --sql") cat "$FAKE/sql" ;;
      *" upgrade "*) cp "$FAKE/head" "$FAKE/revision" ;;
    esac ;;
esac
exit 0
"""

CURL = r"""#!/usr/bin/env bash
url=${@: -1}
sha=$(cat "$FAKE/api")
[[ ! -f $FAKE/broken || $(cat "$FAKE/broken") != "$sha" ]] || exit 22
case $url in
  */health) echo "{\"status\":\"ok\",\"release_git_sha\":\"$sha\"}" ;;
  */api/frontend-version) echo "{\"status\":\"ok\",\"release_git_sha\":\"$(cat "$FAKE/web")\"}" ;;
esac
"""


class Server:
    def __init__(self, tmp: Path) -> None:
        self.root = tmp / "root"
        self.fake = tmp / "fake"
        self.state = self.root / "var/lib/school-erp-release"
        bin_dir = tmp / "bin"
        for folder in (self.fake, bin_dir, self.root / "opt/instituteera/compose", self.root / "opt/instituteera/release-tools",
                       self.root / "etc/school-erp", self.root / "var/lib/instituteera/backups/neon"):
            folder.mkdir(parents=True)
        python = Path(sys.executable).as_posix()
        for name, body in (("docker", DOCKER), ("curl", CURL), ("flock", "#!/usr/bin/env bash\nexit 0\n"),
                           ("python3", f'#!/usr/bin/env bash\nexec "{python}" "$@"\n')):
            self.write(bin_dir / name, body)
            (bin_dir / name).chmod(0o755)
        self.write(self.root / "etc/school-erp/release.conf", "HEALTH_TRIES=1\nHEALTH_WAIT=0\nMIN_FREE_MB=1\n")
        for source, target in (("ops/hostdzire/release-wrapper.sh", tmp / "wrapper.sh"),
                               ("ops/ci/check_migrations.py", self.root / "opt/instituteera/release-tools/check_migrations.py")):
            self.write(target, (ROOT / source).read_text(encoding="utf-8"))
        self.script = tmp / "wrapper.sh"
        self.bin = bin_dir
        self.set(api=OLD, label=NEW, revision="r1", head="r1", sql="CREATE TABLE t (id INT);")

    @staticmethod
    def write(path: Path, text: str) -> None:
        path.write_bytes(text.replace("\r\n", "\n").encode())

    def set(self, **files: str) -> None:
        for name, text in files.items():
            self.write(self.fake / name, text + "\n")

    def get(self, name: str) -> str:
        path = self.fake / name
        return path.read_text().strip() if path.exists() else ""

    def run(self, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
        environ = {**os.environ, "FAKE": self.fake.as_posix(),
                   "SCHOOL_ERP_TEST_ROOT": self.root.as_posix(), **(env or {})}
        # Set inside bash: Git Bash puts its own curl ahead of an inherited PATH.
        start = 'PATH="$PWD:$PATH" exec bash "$@"'
        return subprocess.run([BASH, "-c", start, "_", self.script.as_posix(), *args], cwd=self.bin,
                              capture_output=True, text=True, env=environ, timeout=120)

    def verified_backup(self, age: int = 0, offsite: str = "ok") -> None:
        import time

        self.write(self.state / "verified-backup", f"NAME=neon_x.dump.enc\nAT={int(time.time()) - age}\nOFFSITE={offsite}\n")


@pytest.fixture()
def server(tmp_path):
    if BASH is None:
        pytest.skip("bash not available")
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("the wrapper ignores its test root for root")
    return Server(tmp_path)


def test_deploy_then_rollback(server):
    result = server.run("deploy", NEW, BACKEND, FRONTEND)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (server.get("api"), server.get("web")) == (NEW, NEW)

    result = server.run("rollback")
    assert result.returncode == 0, result.stdout + result.stderr
    # The first release replaced a backend-only setup, so going back removes the frontend container.
    assert (server.get("api"), server.get("web")) == (OLD, "")
    assert f"RESTORED_SHA={OLD}" in result.stdout


def test_failed_release_restores_the_previous_one(server):
    server.set(broken=NEW)
    result = server.run("deploy", NEW, BACKEND, FRONTEND)
    assert result.returncode == 30, result.stdout + result.stderr
    assert server.get("api") == OLD
    assert not (server.state / "current.env").exists()


@pytest.mark.parametrize("change, message", [
    ({"label": OLD}, "was built from"),
    ({"head": "r2"}, "run Database-Migration first"),
])
def test_unsafe_release_is_blocked_before_any_change(server, change, message):
    server.set(**change)
    result = server.run("deploy", NEW, BACKEND, FRONTEND)
    assert result.returncode == 20
    assert message in result.stdout
    assert server.get("api") == OLD
    assert " up " not in server.get("docker.log")


@pytest.mark.parametrize("args", [
    ("deploy", NEW, "docker.io/evil/image@sha256:" + "1" * 64, FRONTEND),
    ("deploy", NEW, "ghcr.io/neelcortex-abhyant/school-erp-backend:latest", FRONTEND),
    ("deploy", "main", BACKEND, FRONTEND),
    ("verify-backup", "../../etc/shadow"),
    ("exec", "bash"),
    (),
])
def test_unexpected_requests_are_refused(server, args):
    assert server.run(*args).returncode == 2
    assert server.get("docker.log") == ""


@pytest.mark.parametrize("request_line", ["", "bash", "status; id", "status $(id)", "status\nid", "status `id`", "status | sh"])
def test_ssh_command_cannot_be_escaped(server, request_line):
    # Without the test root this is the deploy account's path; the fake sudo shows what would run as root.
    Server.write(server.bin / "sudo", '#!/usr/bin/env bash\nprintf "[%s]" "$@"\n')
    (server.bin / "sudo").chmod(0o755)
    result = server.run(env={"SCHOOL_ERP_TEST_ROOT": "", "SSH_ORIGINAL_COMMAND": request_line})
    if request_line == "bash":  # Well-formed, so it reaches the wrapper, which refuses unknown commands.
        assert result.stdout == "[-n][/usr/local/sbin/school-erp-release][bash]"
    else:
        assert result.returncode == 2


def _plan(server) -> dict[str, str]:
    result = server.run("migrate-plan", NEW, BACKEND)
    assert result.returncode == 0, result.stdout + result.stderr
    return dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line and " " not in line)


def test_migration_needs_a_fresh_offsite_backup(server):
    server.set(head="r2")
    plan = _plan(server)
    assert (plan["PENDING"], plan["RISKY"]) == ("1", "0")
    args = ("migrate", NEW, BACKEND, "r1", "r2", plan["SQL_SHA256"])

    assert "verified backup first" in server.run(*args).stdout
    server.verified_backup(age=8000)
    assert "take a new one" in server.run(*args).stdout
    server.verified_backup(offsite="disabled")
    assert "no offsite copy" in server.run(*args).stdout
    assert server.get("revision") == "r1"

    server.verified_backup()
    result = server.run(*args)
    assert result.returncode == 0, result.stdout + result.stderr
    assert server.get("revision") == "r2"


def test_changed_or_risky_plan_is_blocked(server):
    server.set(head="r2")
    server.verified_backup() if server.state.exists() else None
    approved = _plan(server)["SQL_SHA256"]
    server.verified_backup()
    server.set(sql="DROP TABLE t;")
    assert "changed since it was approved" in server.run("migrate", NEW, BACKEND, "r1", "r2", approved).stdout

    plan = _plan(server)
    assert plan["RISKY"] == "1"
    args = ("migrate", NEW, BACKEND, "r1", "r2", plan["SQL_SHA256"])
    assert "separate approval" in server.run(*args).stdout
    assert server.get("revision") == "r1"
    assert server.run(*args, "allow-risky").returncode == 0


def test_unreachable_backend_blocks_the_first_release(server):
    # Without knowing what runs now, a failed release could not be undone.
    server.set(broken=OLD)
    result = server.run("deploy", NEW, BACKEND, FRONTEND)
    assert result.returncode == 20
    assert "does not report its commit" in result.stdout
    assert " up " not in server.get("docker.log")


def test_database_comparison_accepts_only_the_cast_rewrite():
    spec = importlib.util.spec_from_file_location("compare_databases", ROOT / "ops/hostdzire/compare_databases.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    source = "CHECK (((s)::text = ANY ((ARRAY['a'::character varying, 'b'::character varying])::text[])))"
    restored = "CHECK (((s)::text = ANY (ARRAY[('a'::character varying)::text, ('b'::character varying)::text])))"
    assert module.same_rule(source) == module.same_rule(restored)
    for changed in (restored.replace("'b'", "'c'"), restored.replace("ANY", "ALL"), restored.replace(", ('b'::character varying)::text", "")):
        assert module.same_rule(source) != module.same_rule(changed)
