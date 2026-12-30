"""An "Are you human?" page for the visitors of a FastAPI or Starlette site who look like scrapers, and only for them.

    from fastapi_scraper_check import ScraperCheck
    ScraperCheck(app, site_key=..., secret_key=..., lists_file=...)

All rules are in the package scraper-check. This is only what FastAPI needs on top.
"""
from __future__ import annotations

from typing import Any

from scraper_check_core import ScraperCheck as Core
from scraper_check_core.asgi import request_from, send_answer
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles

__version__ = "0.1.0"
__all__ = ["ScraperCheck", "current_check"]

ASKING = "fastapi_scraper_check.asking"
_POLICIES = (b"content-security-policy", b"content-security-policy-report-only")


def current_check(app: Any) -> Core:
    """The check of this app: for robots_lines(), explain() and so on. In a page: current_check(request.app)."""
    return app.state.scraper_check  # type: ignore[no-any-return]


def _signed_in(request: Request) -> bool:
    """The usual answer to "is this somebody signed in?", for a site with Starlette's AuthenticationMiddleware."""
    return bool(getattr(request.scope.get("user"), "is_authenticated", False))


class ScraperCheck:
    """ScraperCheck(app, site_key="...", ...), anywhere before the app starts."""

    def __init__(self, app: Starlette, **settings: Any) -> None:
        if hasattr(app.state, "scraper_check"):
            raise RuntimeError("This app has a ScraperCheck already.")
        if app.middleware_stack is not None:
            raise RuntimeError("The app is running already. Call ScraperCheck(app, ...) where you make it.")
        settings.setdefault("signed_in", _signed_in)
        app.state.scraper_check = check = Core(**settings)
        files: list[str] = []
        # The last one before your pages, wherever this is called: so sessions and sign-ins are known by then.
        app.user_middleware.append(Middleware(_Look, check=check, files=files))
        build = app.build_middleware_stack

        def build_with_policies() -> Any:       # as the app starts, when it has all its routes
            files.extend(_not_pages(app))
            return _Policies(build(), check)

        app.build_middleware_stack = build_with_policies    # type: ignore[method-assign]


def _not_pages(app: Any) -> list[str]:
    """The folders of files the app serves, and FastAPI's own description of an API."""
    found = [route.path + "/" for route in app.routes
             if isinstance(route, Mount) and route.path and isinstance(route.app, StaticFiles) and not route.app.html]
    return found + [url for url in [getattr(app, "openapi_url", None)] if url]


class _Look:
    def __init__(self, app: Any, check: Core, files: list[str]) -> None:
        self._app, self._check, self._files = app, check, files

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        answer = None
        if scope["type"] == "http" and not self._is_file(scope):
            answer = await self._check.acheck(request_from(scope, receive, native=Request(scope)))
        if answer is None:
            await self._app(scope, receive, send)
            return
        if answer.asking:
            scope[ASKING] = True
        await send_answer(answer, send)

    def _is_file(self, scope: Any) -> bool:
        root, path = scope.get("root_path", ""), scope["path"]
        if root and path.startswith(root):
            path = path[len(root):]
        return any(path.startswith(start) for start in self._files)


class _Policies:
    """Lets the check's box through a Content-Security-Policy, whichever middleware wrote it."""

    def __init__(self, app: Any, check: Core) -> None:
        self._app, self._check = app, check

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        async def changed(message: Any) -> None:
            if message["type"] == "http.response.start" and ASKING in scope:
                headers = [(name, self._let_in(value) if name.lower() in _POLICIES else value) for name, value in message["headers"]]
                message = {**message, "headers": headers}
            await send(message)

        await self._app(scope, receive, changed)

    def _let_in(self, policy: bytes) -> bytes:
        return self._check.csp(policy.decode("latin-1")).encode("latin-1")
