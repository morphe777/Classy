"""JSON API /api/v1 (D-31): the only door of the web front. Same rules as the former server-rendered pages.

Errors: HTTP status + {"code", "message"}. Mutations: JSON body only (see app.guard).
"""

from __future__ import annotations

import asyncio
import logging
import os
import secrets
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from classy import __version__
from classy.config import FIELDS, GROUPS, MAX_SCHEDULES, SECRETS, ConfigError, Settings, SettingsStore, parse_form
from classy.db import Database, NoteRow, RunRow
from classy.domain.categories import Catalog
from classy.kura import KuraError, explain_failure
from classy.llm import ModelInfo
from classy.runner import META_LAST_CHECK, NotConfigured, RunBusy, Runner
from classy.web import auth, changelog, home
from classy.web import help as helptext

log = logging.getLogger("classy.web")

MOTIVE_TEXT = {
    "low_confidence": "Low confidence",
    "less_sensitive": "Proposal less sensitive than current",
    "split": "Mixed content: note to split",
    "human_disagrees": "Differs from your classification",
    "too_large": "Note too large to read",
    "timeout": "Ollama did not answer in time (long note or slow model)",
}
# Why Kura refused a human choice, and what to do. Fixed phrases: nothing from the note.
REFUSED = {
    "conflict": (
        "The note was edited after Classy last read it: your choice was about the older text, and the new text may "
        "be more sensitive. Start “Run now” in Runs: Classy reads the note again, and it comes back here "
        "if there is still a doubt."
    ),
    "not_found": "The note is no longer at this path: moved, renamed or deleted. The next run updates this list.",
    "forbidden": "Kura does not let Classy write this note: read-only folder, or missing right on Classy's token.",
    "unauthorized": "Kura refused Classy's token: check it in Administration.",
    "rate_limited": "Classy has used up its Kura request quota: try again later.",
    "invalid_argument": (
        "Kura cannot write this category: the note's front matter is unreadable (repair it in Obsidian), or the "
        "category was removed or replaced in Kura since the last run."
    ),
}
NOTE_STATUSES = ("review", "disagreement", "error")
RUN_KINDS = ("manual", "reclassify_all")


def revision() -> str:
    """Short commit, set in the image at build time (CLASSY_REVISION); "dev" otherwise. Never read from Git."""
    return os.environ.get("CLASSY_REVISION") or "dev"


PAUSE_S = 1.0  # after a wrong password or setup code


@dataclass
class Status:
    """What the Administration shows about Kura and Ollama (callables: checked on each call)."""

    kura_check: Callable[[], tuple[str | None, str | None]]  # (version, None) or (None, cause)
    ollama_version: Callable[[], str | None]
    next_run: Callable[[], str | None]
    ollama_models: Callable[[], list[ModelInfo]] = list
    send_test_alert: Callable[[Settings], None] = lambda s: None
    max_context: Callable[[str], int | None] = lambda model: None


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def error_response(e: ApiError) -> JSONResponse:
    return JSONResponse({"code": e.code, "message": e.message}, status_code=e.status)


async def body(request: Request) -> dict[str, Any]:
    try:
        data = await request.json()
    except ValueError as e:
        raise ApiError(400, "bad_json", "The request body is not valid JSON.") from e
    if not isinstance(data, dict):
        raise ApiError(400, "bad_json", "The request body must be a JSON object.")
    return data


def note_json(n: NoteRow) -> dict[str, Any]:
    return {
        "path": n.path,
        "current": n.kura_category,
        "proposed": n.proposed,
        "confidence": n.confidence,
        "votes": n.votes,
        "mixed": n.mixed,
        "reason": n.reason,
        "motives": [{"code": m, "text": MOTIVE_TEXT.get(m, m)} for m in n.motives],
        "action": n.action,
        "since": n.classified_at[:16].replace("T", " "),
    }


def run_json(r: RunRow) -> dict[str, Any]:
    return {
        "id": r.id,
        "kind": r.kind,
        "started": r.started_at[:16].replace("T", " "),
        "status": r.status,
        "model": r.config.get("model", ""),
        "stats": r.stats,
        "error": r.error,
    }


def form_from_json(data: dict[str, Any]) -> dict[str, str]:
    """The settings as JSON → the flat form parse_form reads (one parser, one set of rules: D-26)."""
    values = data.get("values")
    if not isinstance(values, dict):
        raise ApiError(400, "bad_json", "values: an object is expected.")
    form: dict[str, str] = {}
    for f in FIELDS:
        v = values.get(f.name)
        if f.kind == "schedules":
            for i, x in enumerate(v if isinstance(v, list) else []):
                if isinstance(x, dict):
                    form[f"schedule_cron_{i}"] = str(x.get("cron", ""))
                    if x.get("enabled"):
                        form[f"schedule_on_{i}"] = "on"
        elif f.kind == "bool":
            if v:
                form[f.name] = "on"
        elif v is not None:
            form[f.name] = str(v)
    for name in data.get("clear") or []:
        if name in SECRETS:
            form[f"clear_{name}"] = "on"
    return form


def settings_values(s: Settings) -> dict[str, Any]:
    out = {f.name: getattr(s, f.name) for f in FIELDS if f.name not in SECRETS}
    out["schedules"] = [{"cron": x.cron, "enabled": x.enabled} for x in s.schedules]
    return out


def build_router(
    db: Database,
    runner: Runner,
    status: Status,
    store: SettingsStore,
    on_saved: Callable[[Settings], None],
    setup_code: Callable[[], str | None],
    clear_setup_code: Callable[[], None],
) -> APIRouter:
    r = APIRouter(prefix="/api/v1")

    def start_session(request: Request) -> dict[str, Any]:
        request.session.clear()
        request.session.update(user="admin", nonce=secrets.token_urlsafe(16))
        return {"configured": store.get().configured}

    # -- session (public) ---------------------------------------------------------------------
    @r.get("/session")
    def session(request: Request) -> dict[str, Any]:
        return {
            "authenticated": bool(request.session.get("user")),
            "setup_needed": not auth.has_password(db),
            "configured": store.get().configured,
            "min_length": auth.MIN_LENGTH,
        }

    @r.post("/session/setup")
    async def setup(request: Request) -> dict[str, Any]:
        """D-27: the first password, with the code from the logs. The code works once."""
        data = await body(request)
        code = setup_code()
        if auth.has_password(db) or not code:
            raise ApiError(409, "already_set", "A password already exists: log in.")
        if not auth.same_code(str(data.get("code", "")), code):
            await asyncio.sleep(PAUSE_S)  # slows guessing
            log.warning("setup code refused")
            raise ApiError(400, "wrong_code", "Wrong code: copy it from the container logs.")
        password = str(data.get("password", ""))
        if password != str(data.get("again", "")):
            raise ApiError(400, "differ", "The two passwords differ.")
        try:
            auth.set_password(db, password)
        except ValueError as e:
            raise ApiError(400, "weak_password", f"Password: {e}.") from e
        clear_setup_code()
        log.info("password set on the setup page")
        return start_session(request)

    @r.post("/session/login")
    async def login(request: Request) -> dict[str, Any]:
        data = await body(request)
        if not auth.has_password(db):
            raise ApiError(409, "setup_needed", "No password yet: use the first-launch page.")
        if not auth.check_password(db, str(data.get("password", ""))):
            await asyncio.sleep(PAUSE_S)  # slows guessing; argon2 does the rest
            log.warning("login failed")
            raise ApiError(401, "wrong_password", "Wrong password.")
        return start_session(request)

    # -- session required ---------------------------------------------------------------------
    @r.post("/session/logout")
    def logout(request: Request) -> dict[str, Any]:
        request.session.clear()
        return {"ok": True}

    @r.get("/overview")
    def overview() -> dict[str, Any]:
        """Header badges and the run banner; the front polls it while a run is in progress."""
        return {
            "counts": db.status_counts(),
            "configured": store.get().configured,
            "busy": runner.busy,
            "run": {"id": runner.current_run, **runner.progress} if runner.busy else None,
            "footer": footer(),
        }

    def footer() -> dict[str, Any]:
        """Last run, last scheduled check (D-44) and next run for the footer, labelled in Paris time."""
        today = runner.now().date()
        last, nxt, check = db.last_run(), status.next_run(), db.get_meta(META_LAST_CHECK)
        return {
            "last_check": home.short_when(check, today) if check else None,
            "last_run": {"id": last.id, "status": last.status, "when": home.short_when(last.started_at, today)}
            if last
            else None,
            "next_run": home.short_when(nxt, today) if nxt else None,
        }

    @r.get("/about")
    def about() -> dict[str, str]:
        """Version and commit, written at build time; the front polls it to offer a reload after an update."""
        return {"version": __version__, "commit": revision()}

    @r.get("/changelog")
    def whats_new() -> dict[str, Any]:
        return {
            "versions": [{"version": v.version, "date": v.date, "text": v.text} for v in changelog.read()],
            "history_url": changelog.history_url(),
        }

    @r.get("/home")
    def home_data() -> dict[str, Any]:
        h = home.build(db, db.catalog(), status.next_run(), db.get_meta(META_LAST_CHECK), runner.now().date())
        return asdict(h)

    @r.get("/notes")
    def notes(status: str) -> dict[str, Any]:
        if status not in NOTE_STATUSES:
            raise ApiError(400, "bad_status", f"status: one of {', '.join(NOTE_STATUSES)}.")
        return {
            "rows": [note_json(n) for n in db.notes_by_status(status)],
            "categories": [{"name": c.name, "level": c.level} for c in Catalog(db.catalog()).active],
        }

    @r.post("/notes/classify")
    async def classify(request: Request) -> dict[str, Any]:
        """Human classification (accept, keep, choose): written to Kura as source human."""
        data = await body(request)
        path, action = str(data.get("path", "")), str(data.get("action", ""))
        row = db.get_note(path)
        target = {"accept": row.proposed if row else None, "keep": row.kura_category if row else None}.get(
            action, str(data.get("category", "")) if action == "choose" else None
        )
        cat = Catalog(db.catalog()).get(target)
        if row is None or cat is None or cat.replaced_by:
            raise ApiError(400, "unknown", "Unknown note or category: reload the page.")
        try:
            # Direct call to Kura, no LLM. In a thread: the other pages keep answering meanwhile.
            await run_in_threadpool(runner.human_classify, path, cat.name)
        except NotConfigured as e:
            raise ApiError(409, "not_configured", "Classy is not configured: set Kura in Administration.") from e
        except KuraError as e:
            log.warning("human classification refused", extra={"path": path, "code": e.code})
            why = REFUSED.get(e.code, f"Kura refused the change (code: {e.code}).")
            raise ApiError(
                409 if e.code == "conflict" else 502,
                "conflict" if e.code == "conflict" else "kura_refused",
                f"Not applied to {path}. {why}",
            ) from e
        except Exception as e:
            log.warning("human classification failed", extra={"path": path, "error": type(e).__name__})
            raise ApiError(
                502, "kura_unreachable", f"Not applied to {path}. Kura unreachable: {explain_failure(e)}."
            ) from e
        return {"message": f"{path} → {cat.name}: saved in Kura as your classification."}

    @r.get("/runs")
    def runs() -> dict[str, Any]:
        return {
            "runs": [run_json(x) for x in db.runs(30)],
            "counts": db.status_counts(),
            "categories": db.category_counts(),
            "next_run": status.next_run(),
            "busy": runner.busy,
        }

    @r.post("/runs")
    async def start_run(request: Request) -> dict[str, Any]:
        kind = str((await body(request)).get("kind", ""))
        if kind not in RUN_KINDS:
            raise ApiError(400, "bad_kind", "Unknown run kind.")
        try:
            run_id = runner.start(kind)
        except RunBusy as e:
            raise ApiError(409, "busy", "A run is already in progress.") from e
        except NotConfigured as e:
            raise ApiError(409, "not_configured", "Classy is not configured: set Kura in Administration.") from e
        return {"id": run_id, "message": f"Run #{run_id} started."}

    # -- Administration -----------------------------------------------------------------------
    @r.get("/settings")
    def settings() -> dict[str, Any]:
        s = store.get()
        kura = status.kura_check()
        models = status.ollama_models()
        return {
            "values": settings_values(s),
            "secrets_set": {name: bool(getattr(s, name)) for name in SECRETS},
            "fields": [
                {
                    "name": f.name,
                    "label": f.label,
                    "group": f.group,
                    "kind": f.kind,
                    "choices": list(f.choices),
                    "help": helptext.text(f.name),
                }
                for f in FIELDS
            ],
            "groups": [{"name": g, "help": helptext.text(f"group:{g}")} for g in GROUPS],
            "max_schedules": MAX_SCHEDULES,
            "configured": s.configured,
            "kura": {"version": kura[0], "cause": kura[1]},
            "ollama": {
                "version": status.ollama_version(),
                "models": [{"name": m.name, "label": m.label} for m in models],
            },
            "max_context": status.max_context(s.model) if models else None,
            "categories": [asdict(c) for c in db.catalog()],
            "active_categories": [c.name for c in Catalog(db.catalog()).active],
        }

    @r.get("/settings/max-context")
    def max_context(model: str) -> dict[str, Any]:
        """U6: the model's maximum context, when the model is changed in the form."""
        return {"model": model, "max_context": status.max_context(model)}

    def parsed(data: dict[str, Any]) -> Settings:
        try:
            return parse_form(form_from_json(data), store.get())
        except ConfigError as e:
            raise ApiError(400, "invalid", str(e)) from e

    @r.put("/settings")
    async def save(request: Request) -> dict[str, Any]:
        """D-26: saved settings apply at the next run; logs and schedule at once."""
        new = parsed(await body(request))
        limit = status.max_context(new.model)
        if limit and new.num_ctx > limit:  # U6
            raise ApiError(400, "invalid", f"Context (num_ctx): at most {limit} for {new.model}")
        changed = store.save(new)
        on_saved(new)
        log.info("settings saved", extra={"fields": ",".join(changed)})
        return {
            "changed": changed,
            "message": "Settings saved: they apply from the next run." if changed else "Nothing changed.",
        }

    @r.post("/settings/test-alert")
    async def test_alert(request: Request) -> dict[str, Any]:
        """U8: sent with the Telegram values of the form as shown, saved or not; nothing is saved."""
        s = parsed(await body(request))
        if not s.telegram_bot_token:
            raise ApiError(400, "no_bot", "No Telegram bot set: the alert would only go to the logs.")
        try:
            status.send_test_alert(s)
        except Exception as e:
            log.warning("test alert failed", extra={"error": type(e).__name__})
            raise ApiError(
                502, "alert_failed", f"Alert failed ({type(e).__name__}): check the bot token and chat id."
            ) from e
        return {"message": "Test alert sent: check Telegram. (Settings not saved.)"}

    return r
