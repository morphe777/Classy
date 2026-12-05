"""Alerts (D-04, D-12): Telegram. Counts and paths only — never an LLM reason nor a note excerpt."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Protocol

import httpx

if TYPE_CHECKING:
    from classy.db import NoteRow

log = logging.getLogger("classy.alerts")

MAX_PATHS = 10
TELEGRAM_MAX = 4000  # Telegram caps a message at 4096 characters


class AlertPort(Protocol):
    def send(self, text: str) -> None: ...


class NullAlerter:
    """No channel configured: the alert is only logged (metadata)."""

    def send(self, text: str) -> None:
        log.info("alert (no channel configured)", extra={"alert_lines": text.count("\n") + 1})


class TelegramAlerter:
    def __init__(self, bot_token: str, chat_id: str, transport: httpx.BaseTransport | None = None) -> None:
        self._http = httpx.Client(base_url="https://api.telegram.org", timeout=15.0, transport=transport)
        self._token = bot_token
        self._chat = chat_id

    def send(self, text: str) -> None:
        resp = self._http.post(
            f"/bot{self._token}/sendMessage",
            json={"chat_id": self._chat, "text": text[:TELEGRAM_MAX], "disable_web_page_preview": True},
        )
        if resp.status_code != 200:
            raise RuntimeError(f"telegram HTTP {resp.status_code}")


def run_failed_message(run_id: int, kind: str, status: str, error: str | None) -> str:
    return f"Classy — run #{run_id} ({kind}) {status.upper()}\n{error or ''}".strip()


def run_summary_message(
    run_id: int, kind: str, status: str, stats: dict[str, Any], fresh: list[NoteRow], public_url: str = ""
) -> str:
    by: dict[str, list[NoteRow]] = {}
    for r in fresh:
        by.setdefault(r.status, []).append(r)
    lines = [
        f"Classy — run #{run_id} ({kind}): {status}",
        f"classified {stats.get('done', 0)}/{stats.get('to_classify', 0)}, written {stats.get('written', 0)}",
    ]
    for status_name, title in (("review", "To review"), ("disagreement", "Disagreements"), ("error", "Errors")):
        rows = by.get(status_name, [])
        if not rows:
            continue
        lines.append(f"{title}: {len(rows)}")
        for r in rows[:MAX_PATHS]:
            lines.append(f"• {r.path}" + (f" ({', '.join(r.motives)})" if r.motives else ""))
        if len(rows) > MAX_PATHS:
            lines.append(f"… and {len(rows) - MAX_PATHS} more")
    if public_url:
        lines.append(public_url.rstrip("/") + "/review")
    return "\n".join(lines)
