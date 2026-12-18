"""H1-H3: figures of the Home page, from a base filled by real runs (fake Kura, scripted LLM)."""

from __future__ import annotations

from classy.classifier import Classifier
from classy.db import Database
from classy.runner import Runner
from classy.web import home
from tests.conftest import CATS
from tests.fakes import FakeKura, FakeNote, ListAlerter, ScriptedLlm, keyword_rule, now


def test_h1_h3_home_figures():
    db = Database(":memory:")
    kura = FakeKura(CATS, {"a.md": FakeNote("my diagnosis"), "b.md": FakeNote("docker"), "c.md": FakeNote("x")})

    def rule(user, n):
        if "x\n" in user:
            return ["Technical", "Personal", "Finance"][n % 3]  # no majority → fallback + review
        return keyword_rule(user, n)

    Runner(db, kura, Classifier(ScriptedLlm(rule), "m", 3, 4096, seed=1), ListAlerter(), 0.66, "", now).run("manual")
    h = home.build(db, CATS, "2027-01-01 03:00 CET", "2026-12-31T23:00:00+01:00", now().date())
    assert h.total == 3 and h.counts["review"] == 1 and h.settled == h.counts["ok"] == 2
    assert h.counts["error"] == 0 and h.counts["disagreement"] == 0
    assert h.last_run is not None and (h.last_run.status, h.last_run.when) == ("success", "today 23:30")
    assert h.next_run == "tomorrow 03:00" and h.last_check == "today 23:00"  # 31 Dec in Paris
    assert (h.categories[0].name, h.categories[0].level) == ("Health", 4)  # most sensitive first
    levels = [c.level or 0 for c in h.categories]
    assert levels == sorted(levels, reverse=True)
    assert h.agreement is not None and (h.agreement.all, h.agreement.majority, h.agreement.none) == (2, 0, 1)
    assert [(r.id, r.status, r.done) for r in h.runs] == [(1, "success", 3)]


def test_h3_one_series_of_runs_speed_none_without_notes():
    """The Last runs chart: one series, oldest first; a run that classified nothing has no speed."""
    db = Database(":memory:")
    for done, dur in ((229, 6824.2), (0, 3), (1, 25)):
        run_id = db.start_run("manual", "2026-12-31T22:10:00+01:00", {"model": "m"})
        db.end_run(run_id, "2026-12-31T23:10:00+01:00", "success", {"done": done, "duration_s": dur}, None)
    db.start_run("manual", "2026-12-31T23:20:00+01:00", {"model": "m"})  # running: not in the series
    h = home.build(db, [], None, None, now().date())
    assert [(r.id, r.done, r.s_per_note) for r in h.runs] == [(1, 229, 29.8), (2, 0, None), (3, 1, 25.0)]
    assert h.runs[0].when == "2026-12-31 22:10"
    assert h.speed is not None and (h.speed.run_id, h.speed.s_per_note) == (3, 25.0)  # the last measured run
    assert h.last_run is not None and h.last_run.status == "running"


def test_h1_empty_base():
    h = home.build(Database(":memory:"), [], None, None, now().date())
    assert h.total == h.settled == 0 and h.speed is None and h.last_run is None and h.next_run is None
    assert h.categories == h.runs == [] and h.agreement is None and h.last_check is None
