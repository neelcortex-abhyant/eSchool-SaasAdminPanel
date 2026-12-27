"""ops/hostdzire/frontend-release.sh against fake docker and curl."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash")
OLD, NEW = "a" * 40, "b" * 40
ADMIN = "ghcr.io/neelcortex-abhyant/school-erp-frontend@sha256:"
STUDENT = "ghcr.io/neelcortex-abhyant/school-erp-student-web@sha256:"
LOGIN = "robot\nsecret-token\n"

# An image's digest starts with the first letter of the commit it was "built" from.
DOCKER = r"""#!/usr/bin/env bash
echo "$*" >>"$FAKE/docker.log"
case "$*" in
  login*) cat >/dev/null; [[ ! -f $FAKE/no-login ]] ;;
  "image inspect"*) image=${@: -1}; digest=${image#*sha256:}; printf "%.0s${digest:0:1}" $(seq 40); echo ;;
  compose*" up "*)
    image=${ADMIN_WEB_IMAGE:-$STUDENT_WEB_IMAGE}; digest=${image#*sha256:}
    printf "%.0s${digest:0:1}" $(seq 40) >"$FAKE/${@: -1}" ;;
  compose*" rm "*) rm -f "$FAKE/${@: -1}" ;;
esac
"""
CURL = r"""#!/usr/bin/env bash
url=${@: -1}
app=admin-web; [[ $url != *:3001/* ]] || app=student-web
[[ -f $FAKE/$app ]] || exit 7
sha=$(cat "$FAKE/$app")
[[ ! -f $FAKE/broken || $(cat "$FAKE/broken") != "$sha" ]] || exit 22
[[ $url != */api/frontend-version ]] || echo "{\"status\":\"ok\",\"release_git_sha\":\"$sha\"}"
"""


class Server:
    def __init__(self, tmp: Path) -> None:
        self.fake, self.bin, self.root = tmp / "fake", tmp / "bin", tmp / "root"
        for folder in (self.fake, self.bin, self.root):
            folder.mkdir()
        for name, body in (("docker", DOCKER), ("curl", CURL), ("flock", "#!/usr/bin/env bash\n")):
            self.write(self.bin / name, body)
        self.script = tmp / "release.sh"
        self.write(self.script, (ROOT / "ops/hostdzire/frontend-release.sh").read_text(encoding="utf-8"))

    @staticmethod
    def write(path: Path, text: str) -> None:
        path.write_bytes(text.replace("\r\n", "\n").encode())
        path.chmod(0o755)

    def get(self, name: str) -> str:
        path = self.fake / name
        return path.read_text().strip() if path.exists() else ""

    def run(self, *args: str, stdin: str = LOGIN, **env: str) -> subprocess.CompletedProcess:
        environ = {**os.environ, "FAKE": self.fake.as_posix(), "SCHOOL_ERP_TEST_ROOT": self.root.as_posix(),
                   "SCHOOL_ERP_TEST_TRIES": "1", "SCHOOL_ERP_TEST_WAIT": "0", **env}
        # Set inside bash: Git Bash puts its own curl ahead of an inherited PATH.
        return subprocess.run([BASH, "-c", 'PATH="$PWD:$PATH" exec bash "$@"', "_", self.script.as_posix(), *args],
                              cwd=self.bin, input=stdin.encode(), capture_output=True, env=environ, timeout=120)


@pytest.fixture()
def server(tmp_path):
    if BASH is None:
        pytest.skip("bash not available")
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("the script ignores its test root for root")
    return Server(tmp_path)


def digest(repo: str, sha: str) -> str:
    return repo + sha[0] * 64


def test_deploy_one_frontend_then_roll_back(server):
    assert server.run("deploy", "student-web", OLD, digest(STUDENT, OLD)).returncode == 0
    for sha in (OLD, NEW, NEW):  # Repeating a release keeps the version to go back to.
        result = server.run("deploy", "admin-web", sha, digest(ADMIN, sha))
        assert result.returncode == 0, result.stdout + result.stderr
    assert (server.get("admin-web"), server.get("student-web")) == (NEW, OLD)
    assert server.run("rollback", "admin-web").returncode == 0
    assert (server.get("admin-web"), server.get("student-web")) == (OLD, OLD)
    assert "instituteera-api" not in server.get("docker.log")


def test_failed_first_release_leaves_nothing_running(server):
    (server.fake / "broken").write_text(NEW)
    assert server.run("deploy", "admin-web", NEW, digest(ADMIN, NEW)).returncode == 30
    assert server.get("admin-web") == ""


def test_failed_release_restores_the_previous_one(server):
    server.run("deploy", "admin-web", OLD, digest(ADMIN, OLD))
    (server.fake / "broken").write_text(NEW)
    assert server.run("deploy", "admin-web", NEW, digest(ADMIN, NEW)).returncode == 30
    assert server.get("admin-web") == OLD


def test_blocked_before_any_change(server):
    assert server.run("deploy", "admin-web", NEW, digest(ADMIN, OLD)).returncode == 20  # built from another commit
    assert server.run("deploy", "admin-web", NEW, digest(ADMIN, NEW), stdin="").returncode == 20
    (server.fake / "no-login").touch()
    assert server.run("deploy", "admin-web", NEW, digest(ADMIN, NEW)).returncode == 20
    assert server.run("rollback", "admin-web").returncode == 20
    assert " up " not in server.get("docker.log")


def test_token_is_never_logged(server):
    result = server.run("deploy", "admin-web", NEW, digest(ADMIN, NEW))
    log = (server.root / "var/lib/school-erp-frontends/releases.log").read_text()
    assert "secret-token" not in result.stdout.decode() + result.stderr.decode() + log + server.get("docker.log")


@pytest.mark.parametrize("args", [
    (), ("exec", "bash"), ("deploy", "api", NEW, digest(ADMIN, NEW)), ("deploy", "admin-web", "main", digest(ADMIN, NEW)),
    ("deploy", "admin-web", NEW, digest(STUDENT, NEW)),
    ("deploy", "admin-web", NEW, "ghcr.io/neelcortex-abhyant/school-erp-frontend:latest"), ("rollback", "../x"),
])
def test_unexpected_requests_are_refused(server, args):
    assert server.run(*args).returncode == 2
    assert server.get("docker.log") == ""


@pytest.mark.parametrize("line", ["", "status; id", "status $(id)", "status\nid", "status `id`", "status | sh"])
def test_ssh_command_cannot_be_escaped(server, line):
    Server.write(server.bin / "sudo", '#!/usr/bin/env bash\nprintf "[%s]" "$@"\n')
    result = server.run(SCHOOL_ERP_TEST_ROOT="", SSH_ORIGINAL_COMMAND=line)
    assert result.returncode == 2 and b"[-n]" not in result.stdout
