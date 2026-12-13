"""Web server (D-31): the JSON API /api/v1 and the built React front (web/), in one process and one image.

Every API route is declared once in ROUTES with its access: "public" or "session" (ia.md: one list, one test).
Requests that change something must be JSON and same-origin: with the SameSite=Strict session cookie,
a page of another site can neither send them nor read the answers (OWASP CSRF cheat sheet).
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from classy import __version__
from classy.config import Boot, Settings, SettingsStore
from classy.db import Database
from classy.runner import Runner
from classy.web import auth
from classy.web.api import ApiError, Status, build_router, error_response

__all__ = ["ROUTES", "Status", "create_app"]

log = logging.getLogger("classy.web")

HERE = Path(__file__).parent
ROOT = HERE.parents[2]
# Icons: images/ at the repository root (dev), copied into the package when the wheel is built.
IMAGES = next(p for p in (HERE / "images", ROOT / "images") if p.is_dir())
# The built front: web/dist in the repository (dev), copied into the package when the wheel is built.
DIST = next((p for p in (HERE / "dist", ROOT / "web" / "dist") if (p / "index.html").is_file()), None)
THEME_COOKIE = "classy_theme"
THEMES = ("light", "dark")
MUTATIONS = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    access: str  # "public" or "session"


ROUTES: tuple[Route, ...] = (
    Route("GET", "/healthz", "public"),
    Route("GET", "/api/v1/openapi.json", "session"),  # it carries the version: none before login
    Route("GET", "/api/v1/session", "public"),
    Route("POST", "/api/v1/session/setup", "public"),
    Route("POST", "/api/v1/session/login", "public"),
    Route("POST", "/api/v1/session/logout", "session"),
    Route("GET", "/api/v1/overview", "session"),
    Route("GET", "/api/v1/about", "session"),
    Route("GET", "/api/v1/changelog", "session"),
    Route("GET", "/api/v1/home", "session"),
    Route("GET", "/api/v1/notes", "session"),
    Route("POST", "/api/v1/notes/classify", "session"),
    Route("GET", "/api/v1/runs", "session"),
    Route("POST", "/api/v1/runs", "session"),
    Route("GET", "/api/v1/settings", "session"),
    Route("PUT", "/api/v1/settings", "session"),
    Route("GET", "/api/v1/settings/max-context", "session"),
    Route("POST", "/api/v1/settings/test-alert", "session"),
)
PUBLIC = {(r.method, r.path) for r in ROUTES if r.access == "public"}
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
)


def create_app(
    boot: Boot,
    db: Database,
    runner: Runner,
    status: Status,
    store: SettingsStore,
    on_saved: Callable[[Settings], None] = lambda s: None,
) -> FastAPI:
    app = FastAPI(
        title="Classy", version=__version__, docs_url=None, redoc_url=None, openapi_url="/api/v1/openapi.json"
    )
    app.mount("/images", StaticFiles(directory=str(IMAGES)), name="images")
    if DIST and (DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=str(DIST / "assets")), name="assets")

    @app.exception_handler(ApiError)
    async def api_error(request: Request, e: ApiError) -> JSONResponse:
        return error_response(e)

    @app.middleware("http")
    async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        path = request.url.path
        if path.startswith("/api/"):
            if request.method in MUTATIONS:
                if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
                    return error_response(ApiError(415, "json_only", "Send JSON (Content-Type: application/json)."))
                origin = request.headers.get("origin")
                if origin and urlsplit(origin).netloc != request.headers.get("host", ""):
                    return error_response(ApiError(403, "cross_origin", "Request from another site refused."))
            if (request.method, path) not in PUBLIC and not request.session.get("user"):
                return error_response(ApiError(401, "unauthenticated", "Log in first."))
        resp = await call_next(request)
        resp.headers.update(
            {
                "Content-Security-Policy": CSP,
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "same-origin",
                "Cache-Control": "public, max-age=31536000, immutable" if path.startswith("/assets/") else "no-store",
            }
        )
        return resp

    # Added last = runs first: the session is decoded before `guard` reads it.
    app.add_middleware(
        SessionMiddleware,
        secret_key=auth.session_secret(db),
        session_cookie="classy_session",
        max_age=12 * 3600,
        same_site="strict",
        https_only=boot.secure_cookies,
    )
    # D-27: first launch, no password yet: a one-time code, shown only in the container logs.
    app.state.setup_code = None if auth.has_password(db) else auth.new_setup_code()
    if app.state.setup_code:
        log.warning("first launch: open /setup with this code", extra={"setup_code": app.state.setup_code})

    def clear_code() -> None:
        app.state.setup_code = None

    app.include_router(build_router(db, runner, status, store, on_saved, lambda: app.state.setup_code, clear_code))

    @app.get("/healthz")
    def healthz() -> JSONResponse:
        return JSONResponse({"status": "ok"})  # no version before login (skill: footer)

    @app.get("/api/{rest:path}", include_in_schema=False)
    def api_unknown(rest: str) -> JSONResponse:
        return error_response(ApiError(404, "not_found", "Unknown API route."))

    @app.get("/{rest:path}", include_in_schema=False, response_model=None)
    def front(request: Request, rest: str) -> Response:
        """The React front for every page path; the theme cookie sets data-theme before any script runs."""
        if DIST is None:
            return HTMLResponse("<p>Front not built: run <code>make web</code>.</p>", status_code=503)
        file = (DIST / rest).resolve()
        if rest and file.is_file() and file.is_relative_to(DIST.resolve()):
            return Response(file.read_bytes(), media_type=_media_type(file))
        html = (DIST / "index.html").read_text(encoding="utf-8")
        theme = request.cookies.get(THEME_COOKIE, "")
        if theme in THEMES:
            html = html.replace('<html lang="en">', f'<html lang="en" data-theme="{theme}">', 1)
        return HTMLResponse(html)

    return app


def _media_type(file: Path) -> str:
    return {".svg": "image/svg+xml", ".ico": "image/x-icon", ".png": "image/png", ".txt": "text/plain"}.get(
        file.suffix, "application/octet-stream"
    )
