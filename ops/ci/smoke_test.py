"""Checks a running School ERP through its public address, as a browser or app would reach it.

    smoke_test.py health https://163.227.192.33 <full sha>  every few minutes: no sign-in
    smoke_test.py live https://163.227.192.33 <full sha>    after a release: also signs in and out
    smoke_test.py qa   http://nginx           <full sha>    QA: also school isolation and logo storage

Accounts come from the environment and are never printed: SMOKE_EMAIL and SMOKE_PASSWORD for live,
QA_PASSWORD for qa (accounts from seed_qa.py). Standard library only.
"""

from __future__ import annotations

import base64
import json
import os
import re
import sys
import urllib.error
import urllib.request

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


class Failed(Exception):
    pass


class Site:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")

    def request(self, path: str, *, method: str = "GET", token: str = "", body: bytes | None = None,
                content_type: str = "application/json") -> tuple[int, bytes, str]:
        headers = {"User-Agent": "school-erp-smoke-test"}
        if body is not None:
            headers["Content-Type"] = content_type
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = urllib.request.Request(self.base + path, data=body, headers=headers, method=method)
        try:
            # Certificates are verified, including that this one is valid for the IP address.
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, response.read(), response.headers.get("Content-Type", "")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), exc.headers.get("Content-Type", "")
        except OSError as exc:
            raise Failed(f"{path}: {exc}") from exc

    def json(self, path: str, *, expect: int = 200, data: dict | None = None, **kwargs) -> dict:
        if data is not None:
            kwargs.update(method=kwargs.get("method", "POST"), body=json.dumps(data).encode())
        status, raw, _ = self.request(path, **kwargs)
        if status != expect:
            raise Failed(f"{path}: HTTP {status}, expected {expect}")
        try:
            return json.loads(raw or b"{}")
        except ValueError as exc:
            raise Failed(f"{path}: not JSON") from exc

    def login(self, email: str, password: str) -> str:
        return self.json("/api/v1/auth/login", data={"email": email, "password": password})["access_token"]


def check_release(site: Site, sha: str) -> None:
    for name, path in (("backend", "/health"), ("frontend", "/api/frontend-version")):
        running = site.json(path).get("release_git_sha")
        if running != sha:
            raise Failed(f"{name} runs {running}, expected {sha}")
        print(f"ok {name} runs {sha}")
    ready = site.json("/health/ready")
    if ready.get("database") != "ok":
        raise Failed("database is not ready")
    print("ok database")


def check_frontend(site: Site) -> None:
    status, page, kind = site.request("/login")
    if status != 200 or "text/html" not in kind:
        raise Failed(f"/login: HTTP {status} {kind}")
    script = re.search(rb'src="(/_next/static/[^"]+\.js)', page)
    if not script:
        raise Failed("/login has no scripts")
    status, _, _ = site.request(script.group(1).decode())
    if status != 200:
        raise Failed(f"frontend script: HTTP {status}")
    # Signed out, the dashboard must send people to sign in on this address, not on the container's.
    try:
        with urllib.request.urlopen(site.base + "/dashboard", timeout=30) as response:
            landed = response.url
    except OSError as exc:
        raise Failed(f"/dashboard redirect: {exc}") from exc
    if not landed.startswith(site.base + "/login"):
        raise Failed(f"/dashboard sends signed-out visitors to {landed}")
    print("ok login page, scripts and redirect")


def check_login(site: Site, email: str, password: str) -> None:
    token = site.login(email, password)
    if not site.json("/api/v1/auth/me", token=token).get("email"):
        raise Failed("/auth/me returned no user")
    site.json("/api/v1/auth/logout", method="POST", token=token, expect=204)
    site.json("/api/v1/auth/me", token=token, expect=401)
    print("ok sign in, profile and sign out")


def check_isolation(site: Site, password: str) -> None:
    site.json("/api/v1/auth/login", data={"email": "admin-a@qa.example.com", "password": "wrong-password"}, expect=401)
    site.json("/api/v1/school-admin/classes", expect=401)
    first = site.login("admin-a@qa.example.com", password)
    second = site.login("admin-b@qa.example.com", password)
    classes = site.json("/api/v1/school-admin/classes", token=first)["items"]
    if not classes:
        raise Failed("school A has no seeded class")
    class_path = f"/api/v1/school-admin/classes/{classes[0]['id']}"
    site.json(class_path, token=first)
    site.json(class_path, token=second, expect=404)
    if site.json("/api/v1/school-admin/classes", token=second)["items"]:
        raise Failed("school B can list another school's classes")
    # A school admin must not reach the platform level.
    site.json("/api/v1/super-admin/schools", token=first, expect=403)
    print("ok schools are isolated")


def check_student(site: Site) -> None:
    # The student web is a separate container under /student. Any response below 500 proves the
    # container and this host's routing are up; the QA/live flows pin its exact image digest.
    status, _raw, _content_type = site.request("/student/")
    if status >= 500:
        raise Failed(f"/student/: HTTP {status}")


def check_logo(site: Site) -> None:
    boundary = "smoke"
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="logo.png"\r\n'
        "Content-Type: image/png\r\n\r\n"
    ).encode() + PNG + f"\r\n--{boundary}--\r\n".encode()
    path = site.json("/api/school-logos", method="POST", body=body, expect=201,
                     content_type=f"multipart/form-data; boundary={boundary}")["logo"]
    status, stored, _ = site.request(path)
    if status != 200 or stored != PNG:
        raise Failed("the uploaded logo cannot be read back")
    print("ok logo upload")


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[0] not in ("health", "live", "qa") or not re.fullmatch(r"[0-9a-f]{40}", argv[2]):
        print(__doc__, file=sys.stderr)
        return 2
    mode, base, sha = argv
    site = Site(base)
    try:
        check_release(site, sha)
        check_frontend(site)
        if os.environ.get("STUDENT_IMAGE"):
            check_student(site)
        if mode == "live":
            check_login(site, os.environ["SMOKE_EMAIL"], os.environ["SMOKE_PASSWORD"])
        elif mode == "qa":
            password = os.environ["QA_PASSWORD"]
            check_login(site, "super@qa.example.com", password)
            check_login(site, "admin-a@qa.example.com", password)
            check_isolation(site, password)
            check_logo(site)
    except Failed as exc:
        print(f"FAILED {exc}", file=sys.stderr)
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
