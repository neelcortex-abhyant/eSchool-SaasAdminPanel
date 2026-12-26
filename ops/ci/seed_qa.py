"""Fills an empty QA database with two made-up schools, through the public API.

    QA_PASSWORD=... seed_qa.py http://nginx

Creates super@, admin-a@ and admin-b@qa.example.com, and one class in school A. It can only work on
an empty database: the backend refuses to register a super admin once one exists.
"""

from __future__ import annotations

import os
import sys

from smoke_test import Failed, Site


def main() -> int:
    site = Site(sys.argv[1])
    password = os.environ["QA_PASSWORD"]
    try:
        if site.json("/health").get("env") == "production":
            raise Failed("this is a production backend")
        token = site.json("/api/v1/super-admin/register", expect=201, data={
            "email": "super@qa.example.com", "password": password, "first_name": "Quality", "last_name": "Super",
        })["access_token"]
        for letter in ("a", "b"):
            school = site.json("/api/v1/super-admin/schools", expect=201, token=token, data={
                "name": f"QA School {letter.upper()}", "code": f"QA{letter.upper()}",
            })["id"]
            site.json(f"/api/v1/super-admin/schools/{school}/provision", method="POST", token=token)
            site.json(f"/api/v1/super-admin/schools/{school}/admins", expect=201, token=token, data={
                "email": f"admin-{letter}@qa.example.com", "password": password,
                "first_name": "Quality", "last_name": f"Admin {letter.upper()}",
            })
        admin = site.login("admin-a@qa.example.com", password)
        medium = site.json("/api/v1/school-admin/academics/mediums", expect=201, token=admin, data={"name": "English"})["id"]
        site.json("/api/v1/school-admin/classes", expect=201, token=admin, data={"name": "QA Class 1", "medium_id": medium})
    except Failed as exc:
        print(f"SEED FAILED {exc}", file=sys.stderr)
        return 1
    print("seeded two schools")
    return 0


if __name__ == "__main__":
    sys.exit(main())
