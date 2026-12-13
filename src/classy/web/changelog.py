"""What's new: the CHANGELOG shipped with the app, cut into versions (dev skill: footer, clickable version).

Read from the package (image) or the repository (dev); never from Git at runtime. The text keeps its light
markup; the front renders it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCES = (HERE / "CHANGELOG.md", HERE.parents[2] / "CHANGELOG.md")  # packaged, then repository
_HEAD = re.compile(r"^## \[(?P<version>[^\]]+)\](?: - (?P<date>\d{4}-\d{2}-\d{2}))?\s*$")


@dataclass(frozen=True)
class Version:
    version: str
    date: str | None
    text: str


def parse(text: str, limit: int) -> list[Version]:
    """The latest `limit` released versions, newest first; "Unreleased" is left out."""
    out: list[Version] = []
    head: re.Match[str] | None = None
    body: list[str] = []

    def close() -> None:
        if head and head["version"].lower() != "unreleased":
            out.append(Version(head["version"], head["date"], "\n".join(body).strip()))

    for line in text.splitlines():
        m = _HEAD.match(line)
        if m:
            close()
            head, body = m, []
        elif head:
            body.append(line)
    close()
    return out[:limit]


def read(limit: int = 5) -> list[Version]:
    for p in SOURCES:
        if p.is_file():
            return parse(p.read_text(encoding="utf-8"), limit)
    return []


def history_url() -> str | None:
    """The full history, from the package metadata (pyproject's [project.urls] Changelog)."""
    try:
        urls: list[str] = metadata.metadata("classy").get_all("Project-URL") or []
    except metadata.PackageNotFoundError:
        return None
    for u in urls:
        name, _, url = u.partition(",")
        if name.strip().lower() == "changelog":
            return url.strip()
    return None
