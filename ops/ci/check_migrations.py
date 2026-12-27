"""Migration safety checks. Standard library only: runs in CI and on HostDzire.

    check_migrations.py graph backend/alembic/versions   one head, no gaps, prints it
    check_migrations.py sql plan.sql                     flags SQL that can lose data or break running code

Exit codes: 0 safe, 1 invalid history, 3 SQL needs separate approval.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

RISKY = (
    (r"\bDROP\s+(?!NOT\s+NULL\b|DEFAULT\b)\w+", "drops an object"),
    (r"\bTRUNCATE\b", "empties a table"),
    (r"\bDELETE\s+FROM\b", "deletes rows"),
    (r"\bUPDATE\s+(?:ONLY\s+)?[\w.\"]+(?:\s+(?:AS\s+)?\w+)?\s+SET\b", "rewrites rows"),
    (r"\bDO\s+UPDATE\s+SET\b", "rewrites rows"),
    (r"\bMERGE\s+INTO\b", "rewrites rows"),
    (r"\bALTER\s+(?:COLUMN\s+)?[\w\"]+\s+(?:SET\s+DATA\s+)?TYPE\b", "changes a column type"),
    (r"\bSET\s+NOT\s+NULL\b", "makes a column required"),
    (r"\bRENAME\b", "renames something running code uses"),
    (r"\bDO\s+\$", "runs a code block that cannot be checked"),
    (r"\bEXECUTE\b", "runs SQL that cannot be checked"),
)


def split_statements(sql: str) -> list[str]:
    """Split on semicolons, dropping comments and blanking string literals."""
    out: list[str] = []
    buf: list[str] = []
    i = 0
    while i < len(sql):
        if sql.startswith("--", i):
            end = sql.find("\n", i)
            i = len(sql) if end < 0 else end
        elif sql.startswith("/*", i):
            end = sql.find("*/", i)
            i = len(sql) if end < 0 else end + 2
            buf.append(" ")
        elif sql[i] == "'":
            i += 1
            while i < len(sql):
                if sql.startswith("''", i):
                    i += 2
                elif sql[i] == "'":
                    break
                else:
                    i += 1
            i += 1
            buf.append("''")
        elif tag := re.match(r"\$\w*\$", sql[i:]):
            end = sql.find(tag.group(), i + len(tag.group()))
            i = len(sql) if end < 0 else end + len(tag.group())
            buf.append("$$")
        elif sql[i] == ";":
            out.append("".join(buf))
            buf = []
            i += 1
        else:
            buf.append(sql[i])
            i += 1
    out.append("".join(buf))
    return [" ".join(s.split()) for s in out if s.strip()]


def scan_sql(sql: str) -> list[tuple[str, str]]:
    findings = []
    for statement in split_statements(sql):
        # Alembic's own bookkeeping row.
        if re.match(r"(UPDATE|DELETE FROM|INSERT INTO) alembic_version\b", statement, re.I):
            continue
        for pattern, reason in RISKY:
            if re.search(pattern, statement, re.I):
                findings.append((reason, statement))
        for column in re.findall(r"\bADD\s+COLUMN\b[^,]*", statement, re.I):
            if re.search(r"\bNOT\s+NULL\b", column, re.I) and not re.search(r"\bDEFAULT\b", column, re.I):
                findings.append(("adds a required column without a default", statement))
    return findings


def read_revisions(folder: Path) -> dict[str, tuple[str, ...]]:
    revisions: dict[str, tuple[str, ...]] = {}
    for path in sorted(folder.glob("*.py")):
        values = {}
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
            for target in targets:
                if isinstance(target, ast.Name) and target.id in ("revision", "down_revision"):
                    values[target.id] = ast.literal_eval(node.value)
        if "revision" not in values:
            continue
        if values["revision"] in revisions:
            raise ValueError(f"revision {values['revision']} is defined twice")
        down = values.get("down_revision")
        revisions[values["revision"]] = () if down is None else (down,) if isinstance(down, str) else tuple(down)
    return revisions


def single_head(revisions: dict[str, tuple[str, ...]]) -> str:
    parents = {p for downs in revisions.values() for p in downs}
    missing = parents - revisions.keys()
    if missing:
        raise ValueError(f"missing revisions: {sorted(missing)}")
    heads = sorted(revisions.keys() - parents)
    if len(heads) != 1:
        raise ValueError(f"expected one head, found {heads}")
    return heads[0]


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("graph", "sql"):
        print(__doc__, file=sys.stderr)
        return 2
    path = Path(argv[1])
    if argv[0] == "graph":
        try:
            revisions = read_revisions(path)
            print(f"HEAD={single_head(revisions)} COUNT={len(revisions)}")
        except ValueError as exc:
            print(f"INVALID: {exc}", file=sys.stderr)
            return 1
        return 0
    findings = scan_sql(path.read_text(encoding="utf-8"))
    for reason, statement in findings:
        print(f"RISKY ({reason}): {statement[:300]}")
    return 3 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
