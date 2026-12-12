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
from classy.config import (
    FIELDS,
    GROUPS,
    MAX_SCHEDULES,
    SECRETS,
    Boot,
    ConfigError,
    Settings,
    SettingsStore,
    parse_form,
    schedules_from_form,
)
from classy.db import Database
from classy.domain.categories import Catalog
from classy.kura import KuraError
from classy.llm import ModelInfo
from classy.runner import NotConfigured, RunBusy, Runner
from classy.web import auth, home
from classy.web import help as helptext

log = logging.getLogger("classy.web")

HERE = Path(__file__).parent
# Icons: images/ at the repository root (dev), copied into the package when the wheel is built.
IMAGES = next(p for p in (HERE / "images", HERE.parents[2] / "images") if p.is_dir())
MOTIVE_TEXT = {
    "low_confidence": "Low confidence",
    "less_sensitive": "Proposal less sensitive than current",
    "split": "Mixed content: note to split",
    "human_disagrees": "Differs from your classification",
    "too_large": "Note too large to read",
    "timeout": "Ollama did not answer in time (long note or slow model)",
}


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    access: str  # "public" or "session"


ROUTES: tuple[Route, ...] = (
    Route("GET", "/healthz", "public"),
    Route("GET", "/setup", "public"),
    Route("POST", "/setup", "public"),
    Route("POST", "/theme", "public"),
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
    Route("POST", "/admin", "session"),
    Route("POST", "/admin/test-alert", "session"),
)
PUBLIC = {(r.method, r.path) for r in ROUTES if r.access == "public"}


@dataclass
class Status:
    """What the Administration page shows about Kura and Ollama (callables: checked on display)."""

    kura_check: Callable[[], tuple[str | None, str | None]]  # (version, None) or (None, cause)
    ollama_version: Callable[[], str | None]
    next_run: Callable[[], str | None]
    ollama_models: Callable[[], list[ModelInfo]] = list
    send_test_alert: Callable[[Settings], None] = lambda s: None
    max_context: Callable[[str], int | None] = lambda model: None


def create_app(
    boot: Boot,
    db: Database,
    runner: Runner,
    status: Status,
    store: SettingsStore,
    on_saved: Callable[[Settings], None] = lambda s: None,
) -> FastAPI:
    app = FastAPI(title="Classy", docs_url=None, redoc_url=None, openapi_url=None)
    templates = Jinja2Templates(directory=str(HERE / "templates"))
    templates.env.globals.update(
        version=__version__, motive_text=MOTIVE_TEXT, help=helptext.render, intro=helptext.INTRO.get
    )
    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")
    app.mount("/images", StaticFiles(directory=str(IMAGES)), name="images")

    @app.middleware("http")
    async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        key = (request.method, request.url.path)
        if not request.url.path.startswith(("/static/", "/images/")) and key not in PUBLIC:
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
        https_only=boot.secure_cookies,
    )
    # D-27: first launch, no password yet: a one-time code, shown only in the container logs.
    app.state.setup_code = None if auth.has_password(db) else auth.new_setup_code()
    if app.state.setup_code:
        log.warning("first launch: open /setup with this code", extra={"setup_code": app.state.setup_code})

    def page(request: Request, name: str, code: int = 200, **ctx: Any) -> HTMLResponse:
        counts = db.status_counts()
        flash = request.session.pop("flash", None)
        return templates.TemplateResponse(
            request,
            name,
            status_code=code,
            context={
                "configured": store.get().configured,
                "theme": _theme(request),
                "path": request.url.path,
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

    def start_session(request: Request) -> RedirectResponse:
        request.session.clear()
        request.session.update(user="admin", csrf=secrets.token_urlsafe(32))
        return RedirectResponse("/" if store.get().configured else "/admin", status_code=303)

    @app.post("/theme")
    def theme(request: Request, back: str = Form("/")) -> RedirectResponse:
        """U1: auto → light → dark → auto; kept in a cookie that carries nothing sensitive."""
        nxt = THEMES[(THEMES.index(_theme(request)) + 1) % len(THEMES)]
        safe = back if back.startswith("/") and not back.startswith("//") else "/"
        resp = RedirectResponse(safe, status_code=303)
        resp.set_cookie(THEME_COOKIE, nxt, max_age=365 * 86400, samesite="strict", secure=boot.secure_cookies)
        return resp

    @app.get("/setup", response_model=None)
    def setup_form(request: Request) -> Response:
        if auth.has_password(db):
            return RedirectResponse("/login", status_code=303)
        return page(request, "setup.html", error=None, min_length=auth.MIN_LENGTH)

    @app.post("/setup", response_model=None)
    def setup(request: Request, code: str = Form(""), password: str = Form(""), again: str = Form("")) -> Response:
        """D-27: the first password, with the code from the logs. The code works once."""
        if auth.has_password(db) or not app.state.setup_code:
            return RedirectResponse("/login", status_code=303)
        if not auth.same_code(code, app.state.setup_code):
            time.sleep(1.0)  # slows guessing
            log.warning("setup code refused")
            error = "Wrong code: copy it from the container logs."
        elif password != again:
            error = "The two passwords differ."
        else:
            try:
                auth.set_password(db, password)
            except ValueError as e:
                error = f"Password: {e}."
            else:
                app.state.setup_code = None
                log.info("password set on the setup page")
                return start_session(request)
        return page(request, "setup.html", code=400, error=error, min_length=auth.MIN_LENGTH)

    @app.get("/login", response_model=None)
    def login_form(request: Request) -> Response:
        if not auth.has_password(db):
            return RedirectResponse("/setup", status_code=303)
        return page(request, "login.html", error=None)

    @app.post("/login", response_model=None)
    def login(request: Request, password: str = Form("")) -> Response:
        if not auth.has_password(db):
            return RedirectResponse("/setup", status_code=303)
        if not auth.check_password(db, password):
            time.sleep(1.0)  # slows guessing; argon2 does the rest
            log.warning("login failed")
            return page(request, "login.html", error="Wrong password.")
        return start_session(request)

    # -- session ----------------------------------------------------------------------------
    @app.post("/logout")
    def logout(request: Request) -> RedirectResponse:
        request.session.clear()
        return RedirectResponse("/login", status_code=303)

    @app.get("/", response_model=None)
    def home_page(request: Request) -> Response:
        if not store.get().configured:
            return RedirectResponse("/admin", status_code=303)
        return page(request, "home.html", home=home.build(db, db.catalog(), status.next_run()))

    @app.get("/review", response_class=HTMLResponse)
    def review(request: Request) -> HTMLResponse:
        return page(
            request,
            "review.html",
            rows=db.notes_by_status("review"),
            errors=db.notes_by_status("error"),
            categories=Catalog(db.catalog()).active,
            threshold=store.get().threshold,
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
        except NotConfigured:
            flash(request, "error", "Classy is not configured: set Kura in Administration.")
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
        except NotConfigured:
            flash(request, "error", "Classy is not configured: set Kura in Administration.")
        return RedirectResponse("/runs", status_code=303)

    def admin_page(request: Request, values: Settings, code: int = 200, error: str | None = None) -> HTMLResponse:
        kura = status.kura_check()
        models = status.ollama_models()
        return page(
            request,
            "admin.html",
            code=code,
            error=error,
            values=values,
            fields=FIELDS,
            groups=GROUPS,
            secrets=SECRETS,
            max_schedules=MAX_SCHEDULES,
            saved=store.get(),
            models=models,
            model_names=[m.name for m in models],
            max_ctx=status.max_context(values.model) if models else None,
            active_categories=[c.name for c in Catalog(db.catalog()).active],
            kura=kura[0],
            kura_cause=kura[1],
            ollama=status.ollama_version(),
            categories=db.catalog(),
        )

    @app.get("/admin", response_class=HTMLResponse)
    def admin(request: Request) -> HTMLResponse:
        return admin_page(request, store.get())

    @app.post("/admin", response_class=HTMLResponse)
    async def save_admin(request: Request) -> Response:
        """D-26: the settings form. Saved settings apply at the next run; logs and schedule at once."""
        form = {k: str(v) for k, v in (await request.form()).items()}
        current = store.get()
        try:
            new = parse_form(form, current)
            limit = status.max_context(new.model)
            if limit and new.num_ctx > limit:  # U6
                raise ConfigError(f"Context (num_ctx): at most {limit} for {new.model}")
        except ConfigError as e:
            typed = {f.name: form.get(f.name, "") for f in FIELDS if f.name not in SECRETS | {"schedules"}}
            shown = Settings(
                **{k: getattr(current, k) for k in SECRETS},
                **_keep_types(typed, current),
                schedules=schedules_from_form(form),
            )
            return admin_page(request, shown, code=400, error=str(e))
        changed = store.save(new)
        on_saved(new)
        log.info("settings saved", extra={"fields": ",".join(changed)})
        flash(request, "ok", "Settings saved: they apply from the next run." if changed else "Nothing changed.")
        return RedirectResponse("/admin", status_code=303)

    @app.post("/admin/test-alert")
    async def test_alert(request: Request) -> RedirectResponse:
        """U8: sent with the Telegram values of the form as shown, saved or not; nothing is saved."""
        form = {k: str(v) for k, v in (await request.form()).items()}
        try:
            s = parse_form(form, store.get())
        except ConfigError as e:
            flash(request, "error", f"Test alert not sent. {e}")
            return RedirectResponse("/admin", status_code=303)
        if not s.telegram_bot_token:
            flash(request, "error", "No Telegram bot set: the alert would only go to the logs.")
            return RedirectResponse("/admin", status_code=303)
        try:
            status.send_test_alert(s)
            flash(request, "ok", "Test alert sent: check Telegram. (Settings not saved.)")
        except Exception as e:
            flash(request, "error", f"Alert failed ({type(e).__name__}): check the bot token and chat id.")
            log.warning("test alert failed", extra={"error": type(e).__name__})
        return RedirectResponse("/admin", status_code=303)

    return app


THEME_COOKIE = "classy_theme"
THEMES = ("auto", "light", "dark")


def _theme(request: Request) -> str:
    value = request.cookies.get(THEME_COOKIE, "auto")
    return value if value in THEMES else "auto"


def _keep_types(typed: dict[str, str], current: Settings) -> dict[str, Any]:
    """Re-shows what was typed after a refused save; a value that is not of the field's type keeps
    the saved one (the error message names the field)."""
    out: dict[str, Any] = {}
    for name, raw in typed.items():
        old = getattr(current, name)
        if isinstance(old, bool):
            out[name] = raw.lower() in ("on", "true", "1")
        elif isinstance(old, int | float):
            try:
                out[name] = type(old)(raw.replace(",", "."))
            except ValueError:
                out[name] = old
        else:
            out[name] = raw
    return out
