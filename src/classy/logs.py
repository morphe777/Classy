"""Logs: one JSON line on stdout (12-factor) and, if configured, GELF over UDP to Graylog.

No note content may reach a log: only fields of ALLOWED_FIELDS leave, and the message is a fixed
phrase written in the code. Any other `extra` key is dropped.
"""

from __future__ import annotations

import json
import logging
import socket
import sys
import zlib
from typing import Any

from classy import __version__

ALLOWED_FIELDS = frozenset(
    {
        "path",
        "old_path",
        "run_id",
        "kind",
        "status",
        "model",
        "pass_no",
        "part",
        "duration_ms",
        "prompt_tokens",
        "output_tokens",
        "cached_tokens",
        "proposed",
        "confidence",
        "mixed",
        "rule",
        "action",
        "category",
        "step",
        "code",
        "error",
        "cause",
        "tool",
        "wait_s",
        "alert_lines",
        "kura_version",
        "slot",
        "setup_code",  # D-27: one-time code of the first launch, useless once the password is set
        "fields",  # names of the settings changed, never their values
        "stat_index",
        "stat_to_classify",
        "stat_renamed",
        "stat_purged",
        "stat_unchanged",
        "stat_no_hash",
        "stat_done",
        "stat_written",
        "stat_ok",
        "stat_review",
        "stat_disagreement",
        "stat_errors",
        "stat_duration_s",
    }
)
_STD = frozenset(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {"message", "asctime"}

LEVEL_TO_SYSLOG = {logging.DEBUG: 7, logging.INFO: 6, logging.WARNING: 4, logging.ERROR: 3, logging.CRITICAL: 2}


def message_of(record: logging.LogRecord) -> str:
    """Classy's messages are fixed phrases (data goes in allowed fields). Server messages (uvicorn) are
    formatted with their arguments: they carry addresses and ports, never note content."""
    if record.name.startswith("uvicorn"):
        return record.getMessage()
    return record.msg if isinstance(record.msg, str) else "?"


def fields_of(record: logging.LogRecord) -> dict[str, Any]:
    return {k: v for k, v in record.__dict__.items() if k not in _STD and k in ALLOWED_FIELDS}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": message_of(record),
            **fields_of(record),
        }
        if record.exc_info and record.exc_info[0] is not None:
            out["exc_type"] = record.exc_info[0].__name__  # type only: an exception message may quote content
        return json.dumps(out, ensure_ascii=False, default=str)


class GelfUdpHandler(logging.Handler):
    """GELF 1.1 over UDP, zlib-compressed (one datagram; chunking not needed for these short messages)."""

    def __init__(self, host: str, port: int) -> None:
        super().__init__()
        self.addr = (host, port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.hostname = socket.gethostname()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.sock.sendto(zlib.compress(self.payload(record)), self.addr)
        except OSError:
            self.handleError(record)

    def payload(self, record: logging.LogRecord) -> bytes:
        msg: dict[str, Any] = {
            "version": "1.1",
            "host": self.hostname,
            "short_message": message_of(record),
            "timestamp": record.created,
            "level": LEVEL_TO_SYSLOG.get(record.levelno, 6),
            "_app": "classy",
            "_app_version": __version__,
            "_logger": record.name,
        }
        for k, v in fields_of(record).items():
            msg[f"_{k}"] = v if isinstance(v, int | float) and not isinstance(v, bool) else str(v)
        if record.exc_info and record.exc_info[0] is not None:
            msg["_exc_type"] = record.exc_info[0].__name__
        return json.dumps(msg, ensure_ascii=False).encode("utf-8")


def setup(level: str = "INFO", gelf_host: str = "", gelf_port: int = 12201) -> None:
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(level.upper())
    out = logging.StreamHandler(sys.stdout)
    out.setFormatter(JsonFormatter())
    root.addHandler(out)
    if gelf_host:
        root.addHandler(GelfUdpHandler(gelf_host, gelf_port))
    # Libraries may log URLs with paths or bodies: keep them quiet.
    for name in ("httpx", "httpcore", "uvicorn.access"):
        logging.getLogger(name).setLevel(logging.WARNING)
