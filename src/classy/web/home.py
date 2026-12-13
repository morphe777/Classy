"""Home page (H1-H3): KPI tiles and the figures of the charts, computed from the base. Pure, for tests."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from classy.db import Database, RunRow
from classy.domain.categories import Category

RUNS_SHOWN = 14


@dataclass(frozen=True)
class Tile:
    label: str
    value: str
    sub: str = ""
    href: str = ""
    tone: str = ""  # "", ok, warn, bad: a state, never decoration


@dataclass(frozen=True)
class Bar:
    label: str
    value: float
    text: str  # written at the end of the bar
    title: str  # hover
    share: float = 0.0  # 0..1 of the largest bar


@dataclass(frozen=True)
class Home:
    tiles: list[Tile]
    categories: list[Bar]
    speed: list[Bar]
    volume: list[Bar]
    agreement: list[Bar]


def _scaled(bars: list[Bar]) -> list[Bar]:
    top = max((b.value for b in bars), default=0) or 1
    return [Bar(b.label, b.value, b.text, b.title, b.value / top) for b in bars]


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


def build(db: Database, catalog: list[Category], next_run: str | None) -> Home:
    counts = db.status_counts()
    total = sum(counts.values())
    runs = db.runs(50)
    last = runs[0] if runs else None
    measured = next((r for r in runs if seconds_per_note(r)), None)

    tiles = [
        Tile("Notes", str(total), f"{counts.get('ok', 0) * 100 // total}% settled" if total else "no run yet", "/runs"),
        Tile(
            "To review",
            str(counts.get("review", 0)),
            "your choice needed",
            "/review",
            "warn" if counts.get("review") else "",
        ),
        Tile(
            "Disagreements",
            str(counts.get("disagreement", 0)),
            "Classy differs from you",
            "/disagreements",
            "warn" if counts.get("disagreement") else "",
        ),
        Tile(
            "Errors",
            str(counts.get("error", 0)),
            "to fix or check",
            "/review#errors",
            "bad" if counts.get("error") else "",
        ),
    ]
    if measured:
        spn = seconds_per_note(measured) or 0
        tiles.append(Tile("Speed", f"{spn:g} s/note", f"{3600 / spn:.0f} notes/hour, run #{measured.id}", "/runs"))
    else:
        tiles.append(Tile("Speed", "—", "after a first run", "/runs"))
    if last:
        tone = {"success": "ok", "running": "", "incomplete": "warn", "interrupted": "warn"}.get(last.status, "bad")
        left = max(last.stats.get("to_classify", 0) - last.stats.get("done", 0), 0)
        sub = _when(last.started_at) + (f" · {left} left" if left and last.status != "running" else "")
        tiles.append(Tile("Last run", last.status, sub, "/runs", tone))
    else:
        tiles.append(Tile("Last run", "—", "none yet", "/runs"))
    if next_run:
        day, _, rest = next_run.partition(" ")  # "2027-01-01 03:00 CET": the hour as value, the day below
        hour, _, zone = rest.partition(" ")
        tiles.append(Tile("Next run", hour or day, f"{day} {zone}".strip() if hour else "", "/admin"))
    else:
        tiles.append(Tile("Next run", "none", "no schedule enabled", "/admin"))

    level = {c.name.lower(): c for c in catalog}
    cats = sorted(
        db.category_counts().items(),
        key=lambda kv: (-(level[kv[0].lower()].level if kv[0].lower() in level else -1), kv[0]),
    )
    categories = [
        Bar(
            f"{name} · {level[name.lower()].level}" if name.lower() in level else name,
            n,
            str(n),
            f"{name}: {n} note{'s' if n != 1 else ''} ({n * 100 / total:.0f}%)",
        )
        for name, n in cats
    ]

    shown = [r for r in reversed(runs[:RUNS_SHOWN]) if r.status != "running"]
    speed = [
        Bar(
            f"#{r.id}",
            per,
            f"{per:g}",
            f"Run #{r.id}, {_when(r.started_at)}: {per:g} s/note ({r.config.get('model', '?')})",
        )
        for r in shown
        if (per := seconds_per_note(r))
    ]
    volume = [
        Bar(
            f"#{r.id}",
            r.stats.get("done", 0),
            str(r.stats.get("done", 0)),
            f"Run #{r.id}, {_when(r.started_at)}: {r.stats.get('done', 0)} notes classified, {r.status}",
        )
        for r in shown
    ]

    buckets = {"All passes agree": 0, "Majority": 0, "No majority": 0}
    for v in db.votes():
        top, n = max(v.values()), sum(v.values())
        key = "All passes agree" if top == n else ("Majority" if top * 2 > n else "No majority")
        buckets[key] += 1
    voted = sum(buckets.values())
    agreement = [
        Bar(k, n, str(n), f"{k}: {n} note{'s' if n != 1 else ''} ({n * 100 / voted:.0f}%)") for k, n in buckets.items()
    ] if voted else []  # fmt: skip

    return Home(tiles, _scaled(categories), _scaled(speed), _scaled(volume), _scaled(agreement))
