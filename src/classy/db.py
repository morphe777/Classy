"""Local SQLite base: one row per note, runs, settings (meta). No note content is ever stored."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from classy.domain.categories import Category
from classy.domain.sync import Known

SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    path TEXT PRIMARY KEY,
    hash TEXT NOT NULL,
    kura_category TEXT,          -- category in Kura after our pass
    class_source TEXT,           -- source in Kura after our pass
    proposed TEXT,               -- LLM proposal
    confidence REAL,
    votes TEXT,                  -- JSON {category: passes}
    mixed INTEGER NOT NULL DEFAULT 0,
    model TEXT,
    reason TEXT,                 -- short LLM reason (derived from content: stays in this base and the UI)
    status TEXT NOT NULL,        -- ok, review, disagreement, error
    motives TEXT NOT NULL DEFAULT '',  -- comma-separated Motive values
    rule TEXT,                   -- M1..M5, same
    action TEXT,                 -- written:<cat>, kept, error:<code>
    classified_at TEXT NOT NULL,
    alerted INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS notes_status ON notes(status);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,          -- scheduled, manual, reclassify_all
    started_at TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL,        -- running, success, incomplete, failed, interrupted
    stats TEXT NOT NULL DEFAULT '{}',
    error TEXT,
    config TEXT NOT NULL DEFAULT '{}'  -- D-26: settings the run used (model, passes…), no secret
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class RunningError(Exception):
    """A run is already in progress (one run at a time, across processes)."""


@dataclass(frozen=True)
class NoteRow:
    path: str
    hash: str
    kura_category: str | None
    class_source: str | None
    proposed: str | None
    confidence: float | None
    votes: dict[str, int]
    mixed: bool
    model: str | None
    reason: str | None
    status: str
    motives: tuple[str, ...]
    rule: str | None
    action: str | None
    classified_at: str
    alerted: bool


@dataclass(frozen=True)
class RunRow:
    id: int
    kind: str
    started_at: str
    ended_at: str | None
    status: str
    stats: dict[str, Any]
    error: str | None
    config: dict[str, Any]


class Database:
    """Thread-safe wrapper: one connection, one lock; each write is its own transaction."""

    def __init__(self, path: Path | str) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.executescript(SCHEMA)
            cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(runs)")}
            if "config" not in cols:  # base created by 0.1.0
                self._conn.execute("ALTER TABLE runs ADD COLUMN config TEXT NOT NULL DEFAULT '{}'")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            self._conn.execute("COMMIT")

    def _all(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(sql, params).fetchall())

    # -- meta -------------------------------------------------------------------------------
    def get_meta(self, key: str) -> str | None:
        rows = self._all("SELECT value FROM meta WHERE key = ?", (key,))
        return str(rows[0]["value"]) if rows else None

    def set_meta(self, key: str, value: str) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def catalog(self) -> list[Category]:
        """Kura categories as of the last run (empty before the first run)."""
        raw = self.get_meta("catalog")
        return [Category(**c) for c in json.loads(raw)] if raw else []

    # -- notes ------------------------------------------------------------------------------
    def known(self) -> dict[str, Known]:
        return {
            r["path"]: Known(r["path"], r["hash"], r["kura_category"], r["class_source"], r["status"])
            for r in self._all("SELECT path, hash, kura_category, class_source, status FROM notes")
        }

    def save_note(self, row: NoteRow) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO notes(path, hash, kura_category, class_source, proposed, confidence, votes, mixed, "
                "model, reason, status, motives, rule, action, classified_at, alerted) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(path) DO UPDATE SET hash=excluded.hash, kura_category=excluded.kura_category, "
                "class_source=excluded.class_source, proposed=excluded.proposed, confidence=excluded.confidence, "
                "votes=excluded.votes, mixed=excluded.mixed, model=excluded.model, reason=excluded.reason, "
                "status=excluded.status, motives=excluded.motives, rule=excluded.rule, action=excluded.action, "
                "classified_at=excluded.classified_at, alerted=excluded.alerted",
                (
                    row.path,
                    row.hash,
                    row.kura_category,
                    row.class_source,
                    row.proposed,
                    row.confidence,
                    json.dumps(row.votes, sort_keys=True),
                    int(row.mixed),
                    row.model,
                    row.reason,
                    row.status,
                    ",".join(row.motives),
                    row.rule,
                    row.action,
                    row.classified_at,
                    int(row.alerted),
                ),
            )

    def rename(self, old: str, new: str) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM notes WHERE path = ?", (new,))
            c.execute("UPDATE notes SET path = ? WHERE path = ?", (new, old))

    def purge(self, paths: list[str]) -> None:
        with self.tx() as c:
            c.executemany("DELETE FROM notes WHERE path = ?", [(p,) for p in paths])

    def get_note(self, path: str) -> NoteRow | None:
        rows = self._all("SELECT * FROM notes WHERE path = ?", (path,))
        return _note(rows[0]) if rows else None

    def notes_by_status(self, *statuses: str) -> list[NoteRow]:
        marks = ",".join("?" for _ in statuses)
        return [
            _note(r)
            for r in self._all(f"SELECT * FROM notes WHERE status IN ({marks}) ORDER BY path", statuses)  # noqa: S608
        ]

    def mark_alerted(self, paths: list[str]) -> None:
        with self.tx() as c:
            c.executemany("UPDATE notes SET alerted = 1 WHERE path = ?", [(p,) for p in paths])

    def status_counts(self) -> dict[str, int]:
        return {r["status"]: r["n"] for r in self._all("SELECT status, COUNT(*) AS n FROM notes GROUP BY status")}

    def category_counts(self) -> dict[str, int]:
        return {
            (r["kura_category"] or "(none)"): r["n"]
            for r in self._all("SELECT kura_category, COUNT(*) AS n FROM notes GROUP BY kura_category")
        }

    def votes(self) -> list[dict[str, int]]:
        """The votes of every note classified by the LLM (Home: how often the passes agree)."""
        return [json.loads(r["votes"]) for r in self._all("SELECT votes FROM notes WHERE votes NOT IN ('', '{}')")]

    # -- runs -------------------------------------------------------------------------------
    def start_run(self, kind: str, started_at: str, config: dict[str, Any] | None = None) -> int:
        """Atomic: refused (RunningError) if a run is already 'running', even from another process."""
        with self.tx() as c:
            if c.execute("SELECT 1 FROM runs WHERE status = 'running' LIMIT 1").fetchone():
                raise RunningError
            cur = c.execute(
                "INSERT INTO runs(kind, started_at, status, config) VALUES (?, ?, 'running', ?)",
                (kind, started_at, json.dumps(config or {}, sort_keys=True)),
            )
            return int(cur.lastrowid or 0)

    def end_run(self, run_id: int, ended_at: str, status: str, stats: dict[str, Any], error: str | None) -> None:
        with self.tx() as c:
            c.execute(
                "UPDATE runs SET ended_at = ?, status = ?, stats = ?, error = ? WHERE id = ?",
                (ended_at, status, json.dumps(stats, sort_keys=True), error, run_id),
            )

    def update_run_stats(self, run_id: int, stats: dict[str, Any]) -> None:
        with self.tx() as c:
            c.execute("UPDATE runs SET stats = ? WHERE id = ?", (json.dumps(stats, sort_keys=True), run_id))

    def delete_run(self, run_id: int) -> None:
        """D-44: a scheduled run that changed nothing leaves no line in the history."""
        with self.tx() as c:
            c.execute("DELETE FROM runs WHERE id = ?", (run_id,))

    def interrupt_running(self, ended_at: str) -> int:
        """D-06: a run left 'running' by a stop becomes 'interrupted'."""
        with self.tx() as c:
            cur = c.execute(
                "UPDATE runs SET status = 'interrupted', ended_at = ? WHERE status = 'running'", (ended_at,)
            )
            return cur.rowcount

    def runs(self, limit: int = 20) -> list[RunRow]:
        return [_run(r) for r in self._all("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))]

    def last_run(self, kind: str | None = None) -> RunRow | None:
        if kind is None:
            rows = self._all("SELECT * FROM runs ORDER BY id DESC LIMIT 1")
        else:
            rows = self._all("SELECT * FROM runs WHERE kind = ? ORDER BY id DESC LIMIT 1", (kind,))
        return _run(rows[0]) if rows else None


def _note(r: sqlite3.Row) -> NoteRow:
    return NoteRow(
        path=r["path"],
        hash=r["hash"],
        kura_category=r["kura_category"],
        class_source=r["class_source"],
        proposed=r["proposed"],
        confidence=r["confidence"],
        votes=json.loads(r["votes"] or "{}"),
        mixed=bool(r["mixed"]),
        model=r["model"],
        reason=r["reason"],
        status=r["status"],
        motives=tuple(m for m in (r["motives"] or "").split(",") if m),
        rule=r["rule"],
        action=r["action"],
        classified_at=r["classified_at"],
        alerted=bool(r["alerted"]),
    )


def _run(r: sqlite3.Row) -> RunRow:
    return RunRow(
        id=r["id"],
        kind=r["kind"],
        started_at=r["started_at"],
        ended_at=r["ended_at"],
        status=r["status"],
        stats=json.loads(r["stats"] or "{}"),
        error=r["error"],
        config=json.loads(r["config"] or "{}"),
    )
