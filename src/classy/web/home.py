"""Home page (H1-H3): the figures of the tiles and the charts, computed from the base. Pure, for tests.
Raw figures only: the front writes the words and draws (Home redesign, 2.3.0)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from classy.db import Database, RunRow
from classy.domain.categories import Category

RUNS_SHOWN = 14


@dataclass(frozen=True)
class Speed:
    s_per_note: float
    run_id: int


@dataclass(frozen=True)
class LastRun:
    id: int
    status: str
    when: str  # "today 14:30", Paris time


@dataclass(frozen=True)
class CategoryCount:
    name: str
    level: int | None  # from Kura's catalog; None for a category Kura no longer lists
    count: int


@dataclass(frozen=True)
class Agreement:
    all: int
    majority: int
    none: int


@dataclass(frozen=True)
class RunPoint:
    id: int
    when: str  # "2026-12-31 23:10", Paris time
    status: str
    done: int  # notes classified
    s_per_note: float | None  # None when no note was classified


@dataclass(frozen=True)
class Home:
    counts: dict[str, int]  # notes by status: ok, review, disagreement, error
    total: int
    settled: int  # notes with status ok: nothing left to do on them
    speed: Speed | None  # the last measured run
    last_run: LastRun | None
    next_run: str | None  # "tomorrow 03:00", or None when no schedule is enabled
    last_check: str | None  # last scheduled check of Kura (D-44)
    categories: list[CategoryCount]  # most sensitive first, then by name
    agreement: Agreement | None  # None before the first vote
    runs: list[RunPoint]  # oldest first: one series for speed and volume


def day_label(day: date, today: date) -> str:
    """Days in the user's zone (the run times and `today` both are): today, yesterday, tomorrow, else 13 Dec."""
    names = {0: "today", -1: "yesterday", 1: "tomorrow"}
    return names.get((day - today).days, f"{day.day} {day:%b}")


def short_when(text: str, today: date) -> str:
    """'2026-12-13T14:30:00+01:00' or '2026-12-13 14:30 CET' → 'today 14:30'."""
    t = datetime.fromisoformat(text[:16])
    return f"{day_label(t.date(), today)} {t:%H:%M}"


def _when(iso: str) -> str:
    return iso[:16].replace("T", " ")


def seconds_per_note(run: RunRow) -> float | None:
    done, dur = run.stats.get("done", 0), run.stats.get("duration_s")
    return round(dur / done, 1) if done and dur else None


def build(db: Database, catalog: list[Category], next_run: str | None, last_check: str | None, today: date) -> Home:
    counts = db.status_counts()
    total = sum(counts.values())
    runs = db.runs(50)
    last = runs[0] if runs else None
    measured = next((r for r in runs if seconds_per_note(r)), None)

    level = {c.name.lower(): c.level for c in catalog}
    cats = [CategoryCount(name, level.get(name.lower()), n) for name, n in db.category_counts().items()]
    cats.sort(key=lambda c: (-(c.level if c.level is not None else -1), c.name))

    buckets = [0, 0, 0]  # all passes agree, majority, no majority
    for v in db.votes():
        top, n = max(v.values()), sum(v.values())
        buckets[0 if top == n else (1 if top * 2 > n else 2)] += 1

    shown = [r for r in reversed(runs[:RUNS_SHOWN]) if r.status != "running"]
    return Home(
        counts={k: counts.get(k, 0) for k in ("ok", "review", "disagreement", "error")},
        total=total,
        settled=counts.get("ok", 0),
        speed=Speed(seconds_per_note(measured) or 0, measured.id) if measured else None,
        last_run=LastRun(last.id, last.status, short_when(last.started_at, today)) if last else None,
        next_run=short_when(next_run, today) if next_run else None,
        last_check=short_when(last_check, today) if last_check else None,
        categories=cats,
        agreement=Agreement(*buckets) if sum(buckets) else None,
        runs=[
            RunPoint(r.id, _when(r.started_at), r.status, r.stats.get("done", 0), seconds_per_note(r)) for r in shown
        ],
    )
