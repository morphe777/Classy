"""Command line: serve, set-password, run, eval."""

from __future__ import annotations

import argparse
import getpass
import logging
import sys
from dataclasses import dataclass
from typing import Any

from classy import __version__, config, logs
from classy.alerts import NullAlerter
from classy.classifier import Classifier
from classy.config import Boot, Settings, SettingsStore
from classy.db import Database
from classy.runner import NotConfigured, RunBusy, Runner
from classy.scheduler import Scheduler
from classy.services import Services

log = logging.getLogger("classy")


@dataclass
class App:
    boot: Boot
    db: Database
    store: SettingsStore
    services: Services
    runner: Runner
    scheduler: Scheduler


class _Unset:
    """Placeholder until the first run applies the settings (Runner.configure)."""

    def __getattr__(self, name: str) -> object:
        raise NotConfigured


def build(boot: Boot) -> App:
    db = Database(boot.db_path)
    store = SettingsStore(db)
    services = Services(store)
    s = store.get()
    unset: Any = _Unset()
    runner = Runner(
        db,
        unset,
        Classifier(unset, s.model, s.passes, s.num_ctx),
        NullAlerter(),
        s.threshold,
        s.fallback_category,
        services.now,
        s.public_url,
        configure=services.run_config,
    )
    scheduler = Scheduler(runner, db, s.enabled_crons, ready=lambda: store.get().configured)
    return App(boot, db, store, services, runner, scheduler)


def cmd_serve(app: App) -> int:
    import uvicorn

    from classy.web.app import Status, create_app

    n = app.db.interrupt_running(app.services.now().isoformat(timespec="seconds"))
    if n:
        log.warning("runs interrupted by a stop", extra={"status": "interrupted"})

    def saved(s: Settings) -> None:
        """Administration saved: logs and schedule now, the rest at the next run (D-26)."""
        logs.setup(s.log_level, s.gelf_host, s.gelf_port)
        app.scheduler.reschedule(s.enabled_crons)

    def next_run() -> str | None:
        n = app.scheduler.next_run()
        return n.strftime("%Y-%m-%d %H:%M %Z") if n else None

    status = Status(
        kura_check=app.services.kura_check,
        ollama_version=app.services.ollama_version,
        next_run=next_run,
        ollama_models=app.services.ollama_models,
        send_test_alert=lambda s: app.services.send_test_alert(s, f"Classy {__version__}: test alert."),
        max_context=app.services.max_context,
    )
    web = create_app(app.boot, app.db, app.runner, status, app.store, saved)
    app.scheduler.start()
    log.info("classy started")
    uvicorn.run(web, host=app.boot.host, port=app.boot.port, log_config=None, access_log=False, proxy_headers=False)
    app.scheduler.stop()
    return 0


def cmd_set_password(db: Database) -> int:
    """Resets a forgotten password (the first one is set on the setup page, D-27)."""
    from classy.web import auth

    pw = getpass.getpass("New password (12 characters or more): ")
    if pw != getpass.getpass("Again: "):
        print("Passwords differ.", file=sys.stderr)
        return 1
    try:
        auth.set_password(db, pw)
    except ValueError as e:
        print(f"Refused: {e}.", file=sys.stderr)
        return 1
    print("Password set.")
    return 0


def cmd_run(app: App, reclassify_all: bool) -> int:
    try:
        res = app.runner.run("reclassify_all" if reclassify_all else "manual")
    except RunBusy:
        print("A run is already in progress.", file=sys.stderr)
        return 1
    except NotConfigured:
        print("Classy is not configured: set Kura in Administration.", file=sys.stderr)
        return 1
    print(f"run #{res.run_id}: {res.status} {res.stats}" + (f" — {res.error}" if res.error else ""))
    return 0 if res.status == "success" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="classy", description="Local classifier for Kura notes.")
    parser.add_argument("--version", action="version", version=f"classy {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve", help="web UI + scheduler")
    sub.add_parser("set-password", help="reset the web UI password")
    p_run = sub.add_parser("run", help="one run now, in the foreground")
    p_run.add_argument("--all", action="store_true", help="reclassify all notes")
    p_eval = sub.add_parser("eval", help="evaluate models against a reference file")
    p_eval.add_argument("--ref", required=True, help="CSV file: path,expected_category")
    p_eval.add_argument("--models", required=True, help="comma-separated Ollama models")
    p_eval.add_argument("--passes", type=int, default=None, help="passes per note (default: Administration)")
    p_eval.add_argument("--json", dest="json_out", default="", help="also write the results as JSON here")
    args = parser.parse_args(argv)

    try:
        boot = config.boot()
    except config.ConfigError as e:
        print(f"Configuration error: {e}", file=sys.stderr)
        return 2
    problem = config.data_dir_problem(boot.data_dir)
    if problem:  # dev skill: stop at once, with a clear message, rather than fail later
        print(f"Startup error: {problem}", file=sys.stderr)
        return 2
    logs.setup()
    app = build(boot)
    s = app.store.get()
    logs.setup(s.log_level, s.gelf_host, s.gelf_port)

    if args.cmd == "serve":
        return cmd_serve(app)
    if args.cmd == "set-password":
        return cmd_set_password(app.db)
    if args.cmd == "run":
        return cmd_run(app, args.all)
    if args.cmd == "eval":
        from classy.evaluate import cmd_eval

        return cmd_eval(s, args.ref, args.models.split(","), args.passes, args.json_out)
    return 2


if __name__ == "__main__":
    sys.exit(main())
