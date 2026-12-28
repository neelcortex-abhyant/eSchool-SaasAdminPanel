"""Retention cleanup in ops/hostdzire/backup-instituteera.sh.

Sources the script (which then defines functions only) and runs
``prune_expired_backups`` against a temporary directory. Nothing real is touched.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "ops" / "hostdzire" / "backup-instituteera.sh"
BASH = shutil.which("bash")

pytestmark = pytest.mark.skipif(BASH is None, reason="bash not available")


def _make(path: Path, days_old: int) -> None:
    path.write_text("x", encoding="utf-8")
    import os
    import time

    timestamp = time.time() - days_old * 86400
    os.utime(path, (timestamp, timestamp))


def _prune(tmp_path: Path, target: Path, pattern: str, days: int = 14) -> str:
    # The checkout may have CRLF endings; the server copy is LF.
    lf = tmp_path / "backup.sh"
    lf.write_bytes(SCRIPT.read_bytes().replace(b"\r\n", b"\n"))
    res = subprocess.run(
        [BASH, "-c", 'set -euo pipefail; source "$1"; prune_expired_backups "$2" "$3" "$4"',
         "_", str(lf), str(target), pattern, str(days)],
        capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"},
    )
    assert res.returncode == 0, res.stderr
    return res.stdout


def _names(d: Path) -> set[str]:
    return {p.name for p in d.iterdir()}


def test_expired_backup_removes_both_sidecars(tmp_path: Path) -> None:
    d = tmp_path / "neon"; d.mkdir()
    enc = d / "neon_20261101T021501Z.dump.enc"
    _make(enc, 20)
    _make(Path(f"{enc}.sha256"), 20)
    # Cipher sidecar written later by a verify run: newer than the backup.
    _make(Path(f"{enc}.cipher.sha256"), 1)
    out = _prune(tmp_path, d, "neon_*.dump.enc")
    assert _names(d) == set()
    assert "pruned neon_20261101T021501Z.dump.enc" in out


def test_kept_backup_keeps_sidecars_even_if_sidecar_is_old(tmp_path: Path) -> None:
    d = tmp_path / "neon"; d.mkdir()
    enc = d / "neon_20261215T021501Z.dump.enc"
    _make(enc, 3)
    _make(Path(f"{enc}.sha256"), 30)
    _make(Path(f"{enc}.cipher.sha256"), 30)
    _prune(tmp_path, d, "neon_*.dump.enc")
    assert _names(d) == {enc.name, f"{enc.name}.sha256", f"{enc.name}.cipher.sha256"}


def test_orphan_sidecar_is_not_removed(tmp_path: Path) -> None:
    d = tmp_path / "neon"; d.mkdir()
    orphan = d / "neon_20261001T021501Z.dump.enc.cipher.sha256"
    _make(orphan, 60)
    _prune(tmp_path, d, "neon_*.dump.enc")
    assert _names(d) == {orphan.name}


def test_mixed_set_and_backup_without_cipher_sidecar(tmp_path: Path) -> None:
    d = tmp_path / "neon"; d.mkdir()
    old = d / "neon_20261120T021501Z.dump.enc"
    new = d / "neon_20261217T021501Z.dump.enc"
    _make(old, 15)
    _make(Path(f"{old}.sha256"), 15)  # legacy backup: no cipher sidecar
    _make(new, 1)
    _make(Path(f"{new}.sha256"), 1)
    _make(Path(f"{new}.cipher.sha256"), 1)
    _prune(tmp_path, d, "neon_*.dump.enc")
    assert _names(d) == {new.name, f"{new.name}.sha256", f"{new.name}.cipher.sha256"}


def test_files_pattern_and_unrelated_files(tmp_path: Path) -> None:
    d = tmp_path / "files"; d.mkdir()
    enc = d / "files_20261101T021501Z.tar.gz.enc"
    _make(enc, 20)
    _make(Path(f"{enc}.cipher.sha256"), 20)
    other = d / "notes.txt"
    _make(other, 90)
    _prune(tmp_path, d, "files_*.tar.gz.enc")
    assert _names(d) == {"notes.txt"}


def test_retention_boundary_keeps_day_14(tmp_path: Path) -> None:
    d = tmp_path / "neon"; d.mkdir()
    enc = d / "neon_20261204T021501Z.dump.enc"
    _make(enc, 14)  # find -mtime +14 means strictly more than 14 full days
    _make(Path(f"{enc}.cipher.sha256"), 14)
    _prune(tmp_path, d, "neon_*.dump.enc")
    assert _names(d) == {enc.name, f"{enc.name}.cipher.sha256"}


def test_script_sourcing_has_no_side_effects(tmp_path: Path) -> None:
    lf = tmp_path / "backup.sh"
    lf.write_bytes(SCRIPT.read_bytes().replace(b"\r\n", b"\n"))
    res = subprocess.run([BASH, "-c", 'source "$1"; type -t prune_expired_backups', "_", str(lf)],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip() == "function"
    assert res.stderr == ""
