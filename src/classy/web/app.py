"""Small internal web UI (spec "Interface web"; D-05). English. Server-rendered forms, no JavaScript.

Every route is declared once in ROUTES with its access: "public" or "session" (ia.md: one list, one test).
"""

from __future__ import annotations

import hmac
import logging
import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from classy import __version__
from classy.config import Settings
from classy.db import Database
from classy.domain.categories import Catalog
from classy.kura import KuraError
from classy.runner import RunBusy, Runner
from classy.web import auth

log = logging.getLogger("classy.web")

HERE = Path(__file__).parent
MOTIVE_TEXT = {
    "low_confidence": "Low confidence",
    "less_sensitive": "Proposal less sensitive than current",
    "split": "Mixed content: note to split",
    "human_disagrees": "Differs from your classification",
    "too_large": "Note too large to read",
}


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    access: str  # "public" or "session"


ROUTES: tuple[Route, ...] = (
    Route("GET", "/healthz", "public"),
    Route("GET", "/login", "public"),
    Route("POST", "/login", "public"),
    Route("POST", "/logout", "session"),
    Route("GET", "/", "session"),
    Route("GET", "/review", "session"),
    Route("GET", "/disagreements", "session"),
    Route("POST", "/classify", "session"),
    Route("GET", "/runs", "session"),
    Route("POST", "/runs", "session"),
    Route("GET", "/admin", "session"),
)
PUBLIC = {(r.method, r.path) for r in ROUTES if r.access == "public"}


@dataclass
class Status:
    """What the Administration page shows about Kura and Ollama (callables: checked on display)."""

    kura_version: Callable[[], str | None]
    ollama_version: Callable[[], str | None]
    next_run: Callable[[], str | None]


def create_app(settings: Settings, db: Database, runner: Runner, status: Status) -> FastAPI:
    app = FastAPI(title="Classy", docs_url=None, redoc_url=None, openapi_url=None)
    templates = Jinja2Templates(directory=str(HERE / "templates"))
    templates.env.globals.update(version=__version__, motive_text=MOTIVE_TEXT)
    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")

    @app.middleware("http")
    async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        key = (request.method, request.url.path)
        if not request.url.path.startswith("/static/") and key not in PUBLIC:
            if not request.session.get("user"):
                if request.method == "GET":
                    return RedirectResponse("/login", status_code=303)
                return Response("Login required", status_code=401)
            if request.method == "POST":
                # Raw body: Starlette replays it to the route (request.form() here would consume it).
                fields = parse_qs((await request.body()).decode("utf-8", "replace"))
                sent = (fields.get("csrf") or [""])[0]
                if not hmac.compare_digest(sent, str(request.session.get("csrf", ""))):
                    return Response("Invalid form token: reload the page", status_code=403)
        resp = await call_next(request)
        resp.headers.update(
            {
                "Content-Security-Policy": "default-src 'self'; script-src 'none'; style-src 'self'; img-src 'self';"
                " form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "same-origin",
                "Cache-Control": "no-store",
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
        https_only=settings.secure_cookies,
    )

    def page(request: Request, name: str, **ctx: Any) -> HTMLResponse:
        counts = db.status_counts()
        flash = request.session.pop("flash", None)
        return templates.TemplateResponse(
            request,
            name,
            {
                "csrf": request.session.get("csrf", ""),
                "counts": counts,
                "flash": flash,
                "busy": runner.busy,
                "current_run": runner.current_run,
                "progress": runner.progress,
                **ctx,
            },
        )

    def flash(request: Request, kind: str, text: str) -> None:
        request.session["flash"] = {"kind": kind, "text": text}

    # -- public -----------------------------------------------------------------------------
    @app.get("/healthz")
    def healthz() -> JSONResponse:
        return JSONResponse({"status": "ok", "version": __version__})

    @app.get("/login", response_class=HTMLResponse)
    def login_form(request: Request) -> HTMLResponse:
        return page(request, "login.html", has_password=auth.has_password(db), error=None)

    @app.post("/login", response_model=None)
    def login(request: Request, password: str = Form("")) -> Response:
        if not auth.has_password(db):
            return page(request, "login.html", has_password=False, error=None)
        if not auth.check_password(db, password):
            time.sleep(1.0)  # slows guessing; argon2 does the rest
            log.warning("login failed")
            return page(request, "login.html", has_password=True, error="Wrong password.")
        request.session.clear()
        request.session.update(user="admin", csrf=secrets.token_urlsafe(32))
        return RedirectResponse("/review", status_code=303)

    # -- session ----------------------------------------------------------------------------
    @app.post("/logout")
    def logout(request: Request) -> RedirectResponse:
        request.session.clear()
        return RedirectResponse("/login", status_code=303)

    @app.get("/")
    def home() -> RedirectResponse:
        return RedirectResponse("/review", status_code=303)

    @app.get("/review", response_class=HTMLResponse)
    def review(request: Request) -> HTMLResponse:
        return page(
            request,
            "review.html",
            rows=db.notes_by_status("review"),
            errors=db.notes_by_status("error"),
            categories=Catalog(db.catalog()).active,
            threshold=settings.threshold,
        )

    @app.get("/disagreements", response_class=HTMLResponse)
    def disagreements(request: Request) -> HTMLResponse:
        return page(
            request,
            "disagreements.html",
            rows=db.notes_by_status("disagreement"),
            categories=Catalog(db.catalog()).active,
        )

    @app.post("/classify")
    def classify(
        request: Request,
        path: str = Form(...),
        action: str = Form(...),
        category: str = Form(""),
        back: str = Form("/review"),
    ) -> RedirectResponse:
        back = back if back in ("/review", "/disagreements") else "/review"
        row = db.get_note(path)
        catalog = Catalog(db.catalog())
        target = {"accept": row.proposed if row else None, "keep": row.kura_category if row else None}.get(
            action, category
        )
        cat = catalog.get(target)
        if row is None or cat is None or cat.replaced_by:
            flash(request, "error", "Unknown note or category: reload the page.")
            return RedirectResponse(back, status_code=303)
        try:
            runner.human_classify(path, cat.name)
            flash(request, "ok", f"{path} → {cat.name} (your classification).")
        except KuraError as e:
            if e.code == "conflict":
                flash(request, "error", f"{path} changed in the vault: it will be classified again at the next run.")
            else:
                flash(request, "error", f"Kura refused ({e.code}).")
            log.warning("human classification refused", extra={"path": path, "code": e.code})
        except Exception as e:
            flash(request, "error", "Kura unreachable: try again later.")
            log.warning("human classification failed", extra={"path": path, "error": type(e).__name__})
        return RedirectResponse(back, status_code=303)

    @app.get("/runs", response_class=HTMLResponse)
    def runs(request: Request) -> HTMLResponse:
        return page(
            request,
            "runs.html",
            runs=db.runs(30),
            next_run=status.next_run(),
            categories=db.category_counts(),
        )

    @app.post("/runs")
    def start_run(request: Request, kind: str = Form(...)) -> RedirectResponse:
        if kind not in ("manual", "reclassify_all"):
            flash(request, "error", "Unknown run kind.")
            return RedirectResponse("/runs", status_code=303)
        try:
            run_id = runner.start(kind)
            flash(request, "ok", f"Run #{run_id} started.")
        except RunBusy:
            flash(request, "error", "A run is already in progress.")
        return RedirectResponse("/runs", status_code=303)

    @app.get("/admin", response_class=HTMLResponse)
    def admin(request: Request) -> HTMLResponse:
        conf = {
            "Kura URL": settings.kura_url or "(not set)",
            "Kura token": "set" if settings.kura_token else "(not set)",
            "Kura CA file": settings.kura_ca_file or "(system CAs)",
            "Ollama URL": settings.ollama_url,
            "Model": settings.model,
            "Passes (N)": settings.passes,
            "Temperature": settings.temperature,
            "num_ctx": settings.num_ctx,
            "keep_alive": settings.keep_alive,
            "Confidence threshold": settings.threshold,
            "Fallback category": settings.fallback_category or "(most sensitive)",
            "Schedule (cron)": f"{settings.cron} ({settings.tz})",
            "Alerts": "Telegram" if settings.telegram_bot_token else "(none: logged only)",
            "Graylog": f"{settings.gelf_host}:{settings.gelf_port}" if settings.gelf_host else "(off)",
        }
        return page(
            request,
            "admin.html",
            conf=conf,
            kura=status.kura_version(),
            ollama=status.ollama_version(),
            categories=db.catalog(),
        )

    return app
