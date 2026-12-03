"""Audit: admission password + admin reset never expose plaintext / silent overwrites."""

from __future__ import annotations

import inspect

from app.services.v1 import school_academic_mgmt as mgmt
from app.services.v1 import school_people as people


def test_create_student_hashes_random_password_source():
    source = inspect.getsource(people.create_student)
    assert "hash_password" in source
    assert "secrets.token_urlsafe" in source
    # Must not return or log the raw password from create_student.
    assert "return" in source
    assert "plain_password" not in source
    assert "initial_password" not in source


def test_reset_student_password_requires_admin_supplied_secret():
    source = inspect.getsource(mgmt.reset_student_password)
    assert "hash_password(password)" in source
    assert "body.get(\"password\")" in source
    assert "at least 8" in source
    # Reset only updates when admin provides password — no random silent rotate.
    assert "token_urlsafe" not in source
