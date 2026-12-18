"""Kura client: MCP tools over JSON-RPC/HTTP (D-02). Kura is stateless and answers in JSON.

Tools used: list_categories, list_notes_index, read_note, set_classification, and list_changes (D-43).
"""

from __future__ import annotations

import itertools
import json
import logging
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from classy import __version__
from classy.domain.categories import Category
from classy.domain.decision import Current
from classy.domain.sync import IndexItem

log = logging.getLogger("classy.kura")

PROTOCOL_VERSION = "2025-06-18"
MAX_RATE_RETRIES = 3  # D-13
MAX_WAIT_S = 120.0


class KuraError(Exception):
    """A tool refused (code from Kura: conflict, forbidden, not_found, invalid_argument, rate_limited…)."""

    def __init__(self, code: str, message: str, retry_after: float | None = None) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.retry_after = retry_after


@dataclass(frozen=True)
class NoteContent:
    path: str
    hash: str
    frontmatter: dict[str, Any]  # without kura_* keys (Kura strips them)
    content: str
    current: Current | None = None  # classification in the file right now (None: Kura did not give it)


class KuraPort(Protocol):
    """What the runner needs from Kura (real client or test fake)."""

    def list_categories(self) -> list[Category]: ...

    def list_index(self) -> list[IndexItem]: ...

    def list_changes(self, hours: int, limit: int) -> dict[str, Any]: ...

    def read_note(self, path: str) -> NoteContent: ...

    def set_classification(
        self, path: str, category: str, confidence: float, source: str, expected_hash: str
    ) -> dict[str, Any]: ...


class KuraClient:
    def __init__(
        self,
        url: str,
        token: str,
        ca_pem: str = "",
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not url or not token:
            raise ValueError("Kura URL and token are required (Administration)")
        verify: ssl.SSLContext | bool = ssl.create_default_context(cadata=ca_pem) if ca_pem else True
        self._http = httpx.Client(
            timeout=timeout,
            verify=verify,
            transport=transport,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json, text/event-stream",
                "User-Agent": f"classy/{__version__}",
            },
        )
        self._url = url
        self._ids = itertools.count(1)
        self._sleep = sleep
        self.server_version: str | None = None

    def close(self) -> None:
        self._http.close()

    # -- JSON-RPC --------------------------------------------------------------------------
    def _rpc(self, method: str, params: dict[str, Any] | None = None) -> Any:
        body: dict[str, Any] = {"jsonrpc": "2.0", "id": next(self._ids), "method": method}
        if params is not None:
            body["params"] = params
        resp = self._http.post(self._url, json=body)
        if resp.status_code == 429:
            raise KuraError("rate_limited", "HTTP 429", _float(resp.headers.get("Retry-After")))
        if resp.status_code in (401, 403):
            raise KuraError("unauthorized", f"HTTP {resp.status_code}: check the Kura token (Administration)")
        resp.raise_for_status()
        msg = _parse_body(resp)
        if "error" in msg:
            err = msg["error"]
            raise KuraError("rpc_error", str(err.get("message", err)))
        return msg.get("result")

    def initialize(self) -> str | None:
        """Handshake; returns Kura's version (logged with each run)."""
        res = self._rpc(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "classy", "version": __version__},
            },
        )
        self.server_version = (res or {}).get("serverInfo", {}).get("version")
        return self.server_version

    def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """tools/call with D-13 retries on rate limiting. Raises KuraError on a refusal."""
        for attempt in itertools.count():
            try:
                return self._call_once(tool, arguments)
            except KuraError as e:
                if e.code != "rate_limited" or attempt >= MAX_RATE_RETRIES:
                    raise
                wait = min(e.retry_after or 10.0, MAX_WAIT_S)
                log.info("kura rate limited", extra={"tool": tool, "wait_s": wait})
                self._sleep(wait)
        raise AssertionError("unreachable")

    def _call_once(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        res = self._rpc("tools/call", {"name": tool, "arguments": arguments}) or {}
        texts = [c.get("text", "") for c in res.get("content", []) if c.get("type") == "text"]
        try:
            data = json.loads(texts[0]) if texts else {}
        except json.JSONDecodeError:
            raise KuraError("bad_response", f"{tool}: non-JSON answer") from None
        if res.get("isError"):
            raise KuraError(
                str(data.get("error", "error")), str(data.get("message", "")), _float(data.get("retry_after"))
            )
        if not isinstance(data, dict):
            raise KuraError("bad_response", f"{tool}: unexpected answer")
        return data

    # -- tools ------------------------------------------------------------------------------
    def list_categories(self) -> list[Category]:
        data = self.call("list_categories", {})
        return [
            Category(
                name=str(c["name"]),
                label=str(c.get("label") or c["name"]),
                description=str(c.get("description") or ""),
                level=int(c["level"]),
                level_label=str(c.get("level_label") or ""),
                replaced_by=c.get("replaced_by") or None,
            )
            for c in data.get("categories", [])
        ]

    def list_index(self, page_size: int = 500) -> list[IndexItem]:
        items: list[IndexItem] = []
        cursor: str | None = None
        while True:
            args: dict[str, Any] = {"limit": page_size}
            if cursor:
                args["cursor"] = cursor
            data = self.call("list_notes_index", args)
            for i in data.get("items", []):
                items.append(
                    IndexItem(
                        path=str(i["path"]),
                        hash=str(i.get("hash") or ""),  # "" = Kura has no fingerprint yet (index not rebuilt)
                        category=i.get("category") or None,
                        class_source=i.get("class_source") or None,
                        to_classify=bool(i.get("to_classify")),
                    )
                )
            cursor = data.get("next_cursor")
            if not cursor:
                return items

    def list_changes(self, hours: int, limit: int) -> dict[str, Any]:
        """D-43: notes and events changed in the last `hours`, as Kura gives them."""
        return self.call("list_changes", {"hours": hours, "limit": limit})

    def read_note(self, path: str) -> NoteContent:
        data = self.call("read_note", {"path": path})
        if "hash" not in data:
            raise KuraError("bad_response", "read_note without hash: the token lacks the Classement capability")
        block = data.get("kura")
        return NoteContent(
            path=str(data.get("path", path)),
            hash=str(data["hash"]),
            frontmatter=dict(data.get("frontmatter") or {}),
            content=str(data.get("content") or ""),
            current=Current(_text(block.get("category")), _text(block.get("class_source")))
            if isinstance(block, dict)
            else None,
        )

    def set_classification(
        self, path: str, category: str, confidence: float, source: str, expected_hash: str
    ) -> dict[str, Any]:
        return self.call(
            "set_classification",
            {
                "path": path,
                "category": category,
                "confidence": confidence,
                "source": source,
                "expected_hash": expected_hash,
            },
        )


def _parse_body(resp: httpx.Response) -> dict[str, Any]:
    """JSON answer, or the last `data:` event of an SSE stream."""
    ctype = resp.headers.get("content-type", "")
    if ctype.startswith("text/event-stream"):
        events = [ln[5:].strip() for ln in resp.text.splitlines() if ln.startswith("data:")]
        if not events:
            raise KuraError("bad_response", "empty event stream")
        out = json.loads(events[-1])
    else:
        out = resp.json()
    if not isinstance(out, dict):
        raise KuraError("bad_response", "unexpected JSON-RPC answer")
    return out


def _text(v: object) -> str | None:
    return str(v) if v else None


def _float(v: object) -> float | None:
    try:
        return float(v) if v is not None else None  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def explain_failure(e: BaseException) -> str:
    """Why Kura could not be reached, in words for the Administration page. Fixed phrases only: an
    exception message may hold a host name, never note content, but the page shows no raw text."""
    text = str(e)
    if isinstance(e, KuraError):
        if e.code == "unauthorized":
            return "token refused (HTTP 401/403): check the Kura token and its Classement capability"
        if e.code == "rate_limited":
            return "token quota reached (HTTP 429): try again later"
        return "the URL does not answer like Kura's MCP endpoint: check the path (…/mcp)"
    if isinstance(e, httpx.TimeoutException):
        return "timeout: Kura does not answer from Classy's network"
    if isinstance(e, httpx.HTTPStatusError):
        code = e.response.status_code
        if code == 404:
            return "HTTP 404: check the path of the URL (…/mcp)"
        return f"HTTP {code} from Kura or the proxy in front of it"
    if isinstance(e, httpx.ConnectError | ssl.SSLError):
        if "CERTIFICATE_VERIFY_FAILED" in text and "mismatch" in text.lower():
            return "certificate does not match the host name of the URL"
        if "CERTIFICATE_VERIFY_FAILED" in text:
            return "certificate not trusted: paste the private CA (PEM) that signs Kura's certificate"
        if any(s in text for s in ("Name or service not known", "nodename nor servname", "Temporary failure in name")):
            return "host name not found (DNS) from Classy's network"
        if "Connection refused" in text:
            return "connection refused: wrong port, or Kura is stopped"
        return "cannot connect (network or TLS)"
    if isinstance(e, ValueError | json.JSONDecodeError):
        return "the URL does not answer like Kura's MCP endpoint: check the path (…/mcp)"
    return f"unexpected error ({type(e).__name__})"
