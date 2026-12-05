"""Command line: serve, set-password, run, eval."""

from __future__ import annotations

import argparse
import getpass
import logging
import sys
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from classy import __version__, config, logs
from classy.alerts import AlertPort, NullAlerter, TelegramAlerter
from classy.classifier import Classifier
from classy.config import Settings
from classy.db import Database
from classy.kura import KuraClient
from classy.llm import OllamaClient
from classy.runner import RunBusy, Runner
from classy.scheduler import Scheduler

log = logging.getLogger("classy")


@dataclass
class App:
    settings: Settings
    db: Database
    kura: KuraClient
    ollama: OllamaClient
    runner: Runner
    scheduler: Scheduler


def build(settings: Settings) -> App:
    zone = ZoneInfo(settings.tz)
    db = Database(settings.db_path)
    kura = KuraClient(settings.kura_url, settings.kura_token, settings.kura_ca_file)
    ollama = OllamaClient(
        settings.ollama_url,
        settings.model,
        settings.temperature,
        settings.num_ctx,
        settings.keep_alive,
        settings.llm_timeout_s,
    )
    alerts: AlertPort = (
        TelegramAlerter(settings.telegram_bot_token, settings.telegram_chat_id)
        if settings.telegram_bot_token
        else NullAlerter()
    )
    runner = Runner(
        db,
        kura,
        Classifier(ollama, settings.model, settings.passes, settings.num_ctx, shuffle=settings.shuffle_categories),
        alerts,
        settings.threshold,
        settings.fallback_category,
        lambda: datetime.now(zone),
        settings.public_url,
    )
    scheduler = Scheduler(runner, db, settings.cron, settings.tz)
    return App(settings, db, kura, ollama, runner, scheduler)


def cmd_serve(settings: Settings) -> int:
    import uvicorn

    from classy.web.app import Status, create_app

    app = build(settings)
    n = app.db.interrupt_running(datetime.now(ZoneInfo(settings.tz)).isoformat(timespec="seconds"))
    if n:
        log.warning("runs interrupted by a stop", extra={"status": "interrupted"})

    def kura_version() -> str | None:
        try:
            return app.kura.initialize()
        except Exception:
            return None

    status = Status(
        kura_version=kura_version,
        ollama_version=app.ollama.version,
        next_run=lambda: app.scheduler.next_run().strftime("%Y-%m-%d %H:%M %Z"),
    )
    web = create_app(settings, app.db, app.runner, status)
    app.scheduler.start()
    log.info("classy started")
    uvicorn.run(web, host=settings.host, port=settings.port, log_config=None, access_log=False, proxy_headers=False)
    app.scheduler.stop()
    return 0


def cmd_set_password(settings: Settings) -> int:
    from classy.web import auth

    db = Database(settings.db_path)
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


def cmd_run(settings: Settings, reclassify_all: bool) -> int:
    app = build(settings)
    try:
        res = app.runner.run("reclassify_all" if reclassify_all else "manual")
    except RunBusy:
        print("A run is already in progress.", file=sys.stderr)
        return 1
    print(f"run #{res.run_id}: {res.status} {res.stats}" + (f" — {res.error}" if res.error else ""))
    return 0 if res.status == "success" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="classy", description="Local classifier for Kura notes.")
    parser.add_argument("--version", action="version", version=f"classy {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve", help="web UI + scheduler")
    sub.add_parser("set-password", help="set the web UI password")
    p_run = sub.add_parser("run", help="one run now, in the foreground")
    p_run.add_argument("--all", action="store_true", help="reclassify all notes")
    p_eval = sub.add_parser("eval", help="evaluate models against a reference file")
    p_eval.add_argument("--ref", required=True, help="CSV file: path,expected_category")
    p_eval.add_argument("--models", required=True, help="comma-separated Ollama models")
    p_eval.add_argument("--passes", type=int, default=None, help="passes per note (default: CLASSY_PASSES)")
    p_eval.add_argument("--json", dest="json_out", default="", help="also write the results as JSON here")
    args = parser.parse_args(argv)

    try:
        settings = config.load()
    except config.ConfigError as e:
        print(f"Configuration error: {e}", file=sys.stderr)
        return 2
    logs.setup(settings.log_level, settings.gelf_host, settings.gelf_port)

    if args.cmd == "serve":
        return cmd_serve(settings)
    if args.cmd == "set-password":
        return cmd_set_password(settings)
    if args.cmd == "run":
        return cmd_run(settings, args.all)
    if args.cmd == "eval":
        from classy.evaluate import cmd_eval

        return cmd_eval(settings, args.ref, args.models.split(","), args.passes, args.json_out)
    return 2


if __name__ == "__main__":
    sys.exit(main())
