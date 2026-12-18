"""Test doubles: a fake Kura that follows Kura's set_classification rules, and a scripted LLM."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from classy.domain.categories import Category
from classy.domain.decision import Current
from classy.domain.sync import IndexItem
from classy.kura import KuraError, NoteContent
from classy.llm import LlmCall, LlmUnavailable

FIXED_NOW = datetime(2026, 12, 31, 23, 30, tzinfo=ZoneInfo("Europe/Paris"))


def now() -> datetime:
    return FIXED_NOW


@dataclass
class FakeNote:
    content: str
    category: str | None = None
    class_source: str | None = None
    frontmatter: dict[str, Any] = field(default_factory=dict)

    @property
    def hash(self) -> str:
        return hashlib.sha256((json.dumps(self.frontmatter, sort_keys=True) + self.content).encode()).hexdigest()


class FakeKura:
    def __init__(self, categories: list[Category], notes: dict[str, FakeNote] | None = None) -> None:
        self.categories = categories
        self.notes: dict[str, FakeNote] = dict(notes or {})
        self.calls: list[tuple[str, Any]] = []
        self.writes: list[dict[str, Any]] = []
        self.fail_read: dict[str, KuraError] = {}
        self.change_before_write: set[str] = set()  # simulate a human edit between read and write
        self.events: list[dict[str, Any]] = []  # Kura's change log, as list_changes gives it
        self.truncated = False

    def list_categories(self) -> list[Category]:
        self.calls.append(("list_categories", None))
        return list(self.categories)

    def list_index(self) -> list[IndexItem]:
        self.calls.append(("list_notes_index", None))
        by = {c.name.lower(): c for c in self.categories}
        out = []
        for p, n in sorted(self.notes.items()):
            cat = by.get((n.category or "").lower())
            out.append(IndexItem(p, n.hash, n.category, n.class_source, cat is None or cat.replaced_by is not None))
        return out

    def list_changes(self, hours: int, limit: int) -> dict[str, Any]:
        """Every note with its hash stands for 'created/updated' dates: any edit changes the answer."""
        self.calls.append(("list_changes", hours))
        notes = [{"path": p, "updated_at": n.hash} for p, n in sorted(self.notes.items())]
        return {"since": f"now-{hours}h", "notes": notes, "events": list(self.events), "truncated": self.truncated}

    def read_note(self, path: str) -> NoteContent:
        self.calls.append(("read_note", path))
        if path in self.fail_read:
            raise self.fail_read[path]
        n = self.notes.get(path)
        if n is None:
            raise KuraError("not_found", "Note introuvable.")
        return NoteContent(path, n.hash, dict(n.frontmatter), n.content, Current(n.category, n.class_source))

    def set_classification(
        self, path: str, category: str, confidence: float, source: str, expected_hash: str
    ) -> dict[str, Any]:
        self.calls.append(("set_classification", path))
        n = self.notes.get(path)
        if n is None:
            raise KuraError("not_found", "Note introuvable.")
        if path in self.change_before_write:
            n.content += "\nedited"
        if n.hash != expected_hash:
            raise KuraError("conflict", "The note changed since it was read: read it again, then classify.")
        if n.class_source == "human" and source == "classifier":
            raise KuraError("forbidden", "Classification validated by a human.")
        canon = next(c.name for c in self.categories if c.name.lower() == category.lower())
        n.category, n.class_source = canon, source
        self.events.append({"kind": "category_set", "path": path, "by": "classy"})
        self.writes.append({"path": path, "category": canon, "confidence": confidence, "source": source})
        return {"path": path, "category": canon, "class_source": source, "hash": n.hash}


class ScriptedLlm:
    """Answers from a function of the user message: rule(text, call_no) → category (or (category, mixed))."""

    def __init__(self, rule: Callable[[str, int], Any], model: str = "fake:1b") -> None:
        self.rule = rule
        self.model = model
        self.calls = 0
        self.systems: list[str] = []
        self.unavailable = False
        self.raw: str | None = None

    def chat(self, system: str, user: str, schema: dict[str, Any], seed: int) -> tuple[str, LlmCall]:
        if self.unavailable:
            raise LlmUnavailable("ollama unreachable: ConnectError")
        self.calls += 1
        self.systems.append(system)
        out = self.rule(user, self.calls)
        cat, mixed = out if isinstance(out, tuple) else (out, False)
        assert cat in schema["properties"]["category"]["enum"]
        raw = (
            self.raw
            if self.raw is not None
            else json.dumps({"category": cat, "reason": f"looks {cat}", "mixed": mixed})
        )
        return raw, LlmCall(self.model, 5, 100, 10)


class ListAlerter:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def send(self, text: str) -> None:
        self.messages.append(text)


def keyword_rule(user: str, _n: int) -> str:
    """Category from a keyword in the note: deterministic stand-in for a model."""
    for word, cat in (
        ("diagnosis", "Health"),
        ("password", "Security-Sensitive"),
        ("salary", "Finance"),
        ("family", "Personal"),
    ):
        if word in user:
            return cat
    return "Technical"
