"""CORS configuration (kept free of DB imports so it can be unit-tested).

Credentialed CORS (``allow_credentials=True``, needed for the ``eschool_session``
cookie) must only trust origins the operator listed explicitly:

- ``FRONTEND_ORIGIN``: comma-separated exact origins (unchanged).
- ``CORS_ORIGIN_REGEX``: optional, for preview deploys. Must be anchored
  (``^https://...$``) and may not use open wildcards such as ``.*`` / ``.+``,
  e.g. ``^https://deploy-preview-[0-9]+--mysite\\.netlify\\.app$``.

There is no built-in ``*.netlify.app`` trust: any Netlify user could otherwise
host a page that makes credentialed requests to this API.
"""

from __future__ import annotations

import logging
import re

logger = logging.getLogger("eschool")

CORS_ALLOW_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
CORS_ALLOW_HEADERS = [
    "Authorization",
    "Content-Type",
    "Accept",
    "school-code",
    "X-Tracking-Token",
    "X-Requested-With",
    "X-Request-ID",
    # Payroll process / payments send Idempotency-Key; without it the
    # browser preflight fails with 400 and the POST is never sent.
    "Idempotency-Key",
]
CORS_EXPOSE_HEADERS = ["X-Request-ID"]

_OPEN_WILDCARDS = (".*", ".+", "[^")


def safe_origin_regex(pattern: str | None) -> str | None:
    """Return the pattern if it is a safe, anchored https origin regex, else None."""
    raw = (pattern or "").strip()
    if not raw:
        return None
    problems = []
    if not raw.startswith("^https://"):
        problems.append("must start with ^https://")
    if not raw.endswith("$"):
        problems.append("must end with $")
    if any(w in raw for w in _OPEN_WILDCARDS):
        problems.append("must not contain open wildcards (.*, .+, [^)")
    try:
        re.compile(raw)
    except re.error:
        problems.append("is not a valid regular expression")
    if problems:
        logger.error("cors_origin_regex_ignored reason=%s", "; ".join(problems))
        return None
    return raw


def safe_origins(origins: list[str]) -> list[str]:
    """Exact origins only; ``*`` is dropped because credentials are allowed."""
    kept = [o for o in origins if o != "*"]
    if len(kept) != len(origins):
        logger.error("cors_wildcard_origin_ignored reason=credentials_enabled")
    return kept


def cors_middleware_kwargs(settings) -> dict:
    return {
        "allow_origins": safe_origins(settings.cors_origins),
        "allow_origin_regex": safe_origin_regex(getattr(settings, "cors_origin_regex", "")),
        "allow_credentials": True,
        "allow_methods": CORS_ALLOW_METHODS,
        "allow_headers": CORS_ALLOW_HEADERS,
        "expose_headers": CORS_EXPOSE_HEADERS,
    }
