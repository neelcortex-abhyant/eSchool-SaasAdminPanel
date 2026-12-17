"""Collect every mounted API route, including nested include_router mounts.

FastAPI/Starlette store included routers as ``_IncludedRouter`` instead of
flattening them onto ``app.routes``. Route-registration tests must walk that
tree and join each include prefix, or they miss real endpoints.
"""

from __future__ import annotations

from fastapi.routing import APIRoute


def iter_api_routes(app):
    def walk(routes, prefix: str):
        for route in routes:
            if isinstance(route, APIRoute):
                path = route.path or ""
                if prefix and not (path == prefix or path.startswith(prefix + "/")):
                    full = prefix.rstrip("/") + (path if path.startswith("/") else f"/{path}")
                else:
                    full = path
                yield full, route
                continue
            if type(route).__name__ == "_IncludedRouter":
                ctx = route.include_context
                child = prefix.rstrip("/") + (ctx.prefix or "")
                yield from walk(ctx.included_router.routes, child)
                continue
            nested = getattr(route, "routes", None)
            if nested:
                yield from walk(nested, prefix)

    yield from walk(app.routes, "")


def api_route_paths(app) -> set[str]:
    return {path for path, _route in iter_api_routes(app)}


def api_route_methods(app) -> set[tuple[str, tuple[str, ...]]]:
    return {
        (path, tuple(sorted(route.methods or [])))
        for path, route in iter_api_routes(app)
    }
