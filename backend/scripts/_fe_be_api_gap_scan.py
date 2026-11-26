"""Read-only FE vs BE path inventory (no admin-web writes)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FE = ROOT / "admin-web"
BE = ROOT / "backend" / "app"

FE_PAT = re.compile(
    r"""["'`](/?(?:api/v1/)?(?:school-admin|super-admin|auth|public|schools|payments|users)[^"'`\s?]*)"""
)
ROUTE_PAT = re.compile(
    r"""@router\.(get|post|put|patch|delete)\(\s*["']([^"']+)["']""",
    re.I,
)
PREFIX_PAT = re.compile(r"""APIRouter\(\s*prefix\s*=\s*["']([^"']+)["']""")


def fe_paths() -> set[str]:
    found: set[str] = set()
    for p in FE.rglob("*"):
        if p.suffix not in {".ts", ".tsx", ".js", ".jsx"}:
            continue
        if "node_modules" in p.parts or ".next" in p.parts:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        for m in FE_PAT.findall(text):
            s = m.strip().rstrip("/")
            if s.startswith("/api/v1"):
                s = s[len("/api/v1") :] or "/"
            if not s.startswith("/"):
                s = "/" + s
            # drop obvious template fragments that aren't routes
            if "${" in s or "{" in s:
                # keep parameterized patterns normalized
                s = re.sub(r"\$\{[^}]+\}", "{id}", s)
                s = re.sub(r"\{[^}]+\}", "{id}", s)
            found.add(s)
    return found


def be_routes() -> dict[str, set[str]]:
    """Map full path -> methods."""
    out: dict[str, set[str]] = {}
    for p in BE.rglob("*.py"):
        text = p.read_text(encoding="utf-8", errors="ignore")
        # collect nearest prefix before each route is hard; approximate via file-level prefixes
        prefixes = PREFIX_PAT.findall(text)
        file_prefix = prefixes[-1] if prefixes else ""
        # also check included routers with module-level prefix in school_admin.py style
        for method, path in ROUTE_PAT.findall(text):
            full = (file_prefix.rstrip("/") + "/" + path.lstrip("/")).rstrip("/") or "/"
            if not full.startswith("/"):
                full = "/" + full
            # school_admin routers often have no APIRouter prefix; mounted under /school-admin
            out.setdefault(full, set()).add(method.lower())
    return out


def normalize_be_for_compare(routes: dict[str, set[str]]) -> set[str]:
    """Expand known mount prefixes for routers without their own prefix."""
    known_mounts = {
        "/school-admin",
        "/super-admin",
        "/auth",
        "/users",
        "/public",
        "/schools",
        "/payments",
    }
    expanded: set[str] = set()
    for path in routes:
        expanded.add(path)
        # If path looks like a leaf under school-admin resources without prefix
        if not any(path.startswith(m) for m in known_mounts):
            # many school_admin_* files use paths like /students without prefix
            if path.startswith("/") and path.count("/") >= 1:
                expanded.add("/school-admin" + path)
                expanded.add("/super-admin" + path)
    return expanded


def main() -> int:
    if not FE.exists():
        print("NO_ADMIN_WEB", file=sys.stderr)
        return 2
    fe = fe_paths()
    be = be_routes()
    be_paths = normalize_be_for_compare(be)

    # High-signal known FE requirements to check explicitly
    critical = [
        "/public/demo-requests",
        "/school-admin/domain",
        "/school-admin/domain/verify",
        "/schools/subdomain-availability",
        "/public/schools/by-host",
        "/public/schools/by-code",
        "/school-admin/fee-concessions/{id}",
        "/school-admin/transport-stops/{id}",
        "/school-admin/student-transport-assignments/{id}",
        "/school-admin/certificates/{id}/pdf",
        "/school-admin/salary-components",
        "/school-admin/messaging/policy",
        "/school-admin/leave-settings",
        "/school-admin/leave-types",
        "/auth/login",
        "/auth/me",
        "/users/me",
    ]

    print("FE_UNIQUE_PATH_STRINGS", len(fe))
    print("BE_ROUTE_DEFS", len(be))
    print("--- CRITICAL CHECK ---")
    for c in critical:
        # fuzzy: strip {id}
        c_norm = c.replace("{id}", "")
        hit = any(
            c == b
            or c.replace("{id}", "{row_id}") == b
            or c.replace("{id}", "{student_id}") == b
            or (c_norm.rstrip("/") and b.startswith(c_norm.rstrip("/")))
            for b in be_paths
        )
        # also search raw route defs
        raw_hit = any(c.split("/")[-1].replace("{id}", "") in r or c in r for r in be)
        print(("OK" if hit or raw_hit else "MISSING"), c)

    # FE paths that look concrete and have no BE counterpart
    missing = []
    for f in sorted(fe):
        if any(x in f for x in ("/sample", "example", "mock")):
            continue
        candidates = {
            f,
            f.replace("/{id}", ""),
            re.sub(r"/\{id\}", "", f),
        }
        # BE often uses {row_id}
        ok = False
        for c in candidates:
            if c in be_paths:
                ok = True
                break
            # prefix match for collection routes
            for b in be_paths:
                if b == c or b.startswith(c + "/") or c.startswith(b + "/"):
                    ok = True
                    break
            if ok:
                break
        if not ok:
            missing.append(f)

    print("--- FE PATHS WITH NO OBVIOUS BE MATCH (heuristic) ---")
    print("COUNT", len(missing))
    for m in missing[:120]:
        print(m)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
