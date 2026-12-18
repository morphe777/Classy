"""D-43 (light check before reading the index), D-44 (empty scheduled runs not kept), D-45 (one alert per outage).
Fake Kura, scripted LLM, clock fixed and moved by hand."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from classy.classifier import Classifier
from classy.db import Database
from classy.domain.changes import fingerprint, must_read_index
from classy.kura import KuraError
from classy.runner import Runner
from classy.scheduler import META_OUTAGE, Scheduler
from tests.conftest import CATS
from tests.fakes import FakeKura, FakeNote, ListAlerter, ScriptedLlm, keyword_rule

PARIS = ZoneInfo("Europe/Paris")


def at(*a) -> datetime:
    return datetime(*a, tzinfo=PARIS)


class Clock:
    def __init__(self, t: datetime) -> None:
        self.t = t

    def __call__(self) -> datetime:
        return self.t


@pytest.fixture
def env():
    db = Database(":memory:")
    kura = FakeKura(CATS, {"a.md": FakeNote("docker")})
    llm = ScriptedLlm(keyword_rule)
    alerts = ListAlerter()
    clock = Clock(at(2026, 12, 31, 23, 30))
    runner = Runner(db, kura, Classifier(llm, "fake", 1, 4096, seed=1), alerts, 0.67, "", clock)
    return db, kura, llm, alerts, clock, runner


def index_reads(kura: FakeKura) -> int:
    return sum(1 for name, _ in kura.calls if name == "list_notes_index")


# -- D-43: pure rules --------------------------------------------------------------------------
def test_D43_fingerprint_ignores_the_window_and_the_order():
    a = {"since": "x", "notes": [{"path": "a"}, {"path": "b"}], "events": [], "truncated": False}
    b = {"since": "y", "notes": [{"path": "b"}, {"path": "a"}], "events": []}
    assert fingerprint(a) == fingerprint(b)
    assert fingerprint(a) != fingerprint({**a, "events": [{"kind": "deleted", "path": "c"}]})


def test_D43_truncated_answer_has_no_fingerprint():
    assert fingerprint({"notes": [], "events": [], "truncated": True}) is None


def test_D43_must_read_index_rules():
    t = at(2026, 12, 31, 23, 30)
    assert not must_read_index("f", "f", t - timedelta(minutes=59), t)
    assert must_read_index("g", "f", t - timedelta(minutes=1), t)  # a change
    assert must_read_index(None, None, t - timedelta(minutes=1), t)  # truncated
    assert must_read_index("f", "f", None, t)  # never read
    assert must_read_index("f", "f", t - timedelta(hours=1), t)  # an hour old
    assert must_read_index("f", "f", t + timedelta(minutes=5), t)  # clock set back


# -- D-43 / D-44: runs ---------------------------------------------------------------------------
def test_D43_scheduled_run_without_change_does_not_read_the_index(env):
    db, kura, llm, _, clock, runner = env
    assert runner.run("scheduled").status == "success" and index_reads(kura) == 1  # first: full read
    runner.run("scheduled")  # Classy's own write shows in the changes: one more full read
    clock.t += timedelta(minutes=1)
    kura.calls.clear()
    llm.calls = 0
    assert runner.run("scheduled").status == "success"
    assert [name for name, _ in kura.calls] == ["list_changes"] and llm.calls == 0


def test_D43_a_change_in_kura_triggers_a_full_read(env):
    db, kura, llm, _, clock, runner = env
    runner.run("scheduled")
    runner.run("scheduled")
    kura.notes["a.md"].content = "my family dinner"
    clock.t += timedelta(minutes=1)
    res = runner.run("scheduled")
    assert res.stats["to_classify"] == 1 and kura.notes["a.md"].category == "Personal"


def test_D43_full_read_at_least_every_hour(env):
    db, kura, _, _, clock, runner = env
    runner.run("scheduled")
    runner.run("scheduled")
    kura.calls.clear()
    clock.t += timedelta(minutes=59)
    runner.run("scheduled")
    assert index_reads(kura) == 0
    clock.t += timedelta(minutes=1)
    runner.run("scheduled")
    assert index_reads(kura) == 1


def test_D43_truncated_changes_mean_a_full_read(env):
    db, kura, _, _, clock, runner = env
    kura.truncated = True
    runner.run("scheduled")
    kura.calls.clear()
    runner.run("scheduled")
    assert index_reads(kura) == 1


def test_D43_manual_run_always_reads_the_index(env):
    db, kura, _, _, clock, runner = env
    runner.run("scheduled")
    runner.run("scheduled")
    kura.calls.clear()
    runner.run("manual")
    assert [name for name, _ in kura.calls][:2] == ["list_categories", "list_notes_index"]


def test_D43_failed_light_check_fails_the_run(env):
    db, kura, _, _, clock, runner = env

    def down(hours: int, limit: int) -> dict:
        raise KuraError("rate_limited", "quota")

    kura.list_changes = down  # type: ignore[method-assign]
    res = runner.run("scheduled")
    assert res.status == "failed" and "rate_limited" in (res.error or "")
    assert [r.status for r in db.runs()] == ["failed"]  # D-44: a failed run stays in the history


def test_D44_scheduled_run_that_changed_nothing_is_not_kept(env):
    db, kura, _, _, clock, runner = env
    runner.run("scheduled")  # classifies a.md: kept
    runner.run("scheduled")  # full read, nothing to do: not kept
    clock.t += timedelta(minutes=1)
    runner.run("scheduled")  # light check only: not kept
    assert [(r.kind, r.stats["to_classify"]) for r in db.runs()] == [("scheduled", 1)]


def test_D44_manual_run_that_changed_nothing_is_kept(env):
    db, kura, _, _, clock, runner = env
    runner.run("manual")
    runner.run("manual")
    assert [r.kind for r in db.runs()] == ["manual", "manual"]


def test_D44_renamed_or_purged_notes_keep_the_run(env):
    db, kura, _, _, clock, runner = env
    runner.run("scheduled")
    kura.notes = {}
    res = runner.run("scheduled")
    assert res.stats["purged"] == 1 and db.runs()[0].id == res.run_id


# -- D-45: one alert per outage ------------------------------------------------------------------
def test_D45_one_alert_when_scheduled_runs_start_failing_one_when_they_are_back(env):
    db, kura, llm, alerts, clock, runner = env
    clock.t = at(2027, 1, 1, 9, 0, 10)
    s = Scheduler(runner, db, "* * * * *", clock=clock)
    kura.notes["a.md"].content = "edited"  # something to classify
    llm.unavailable = True
    for minute in range(1, 6):
        clock.t = at(2027, 1, 1, 9, minute, 10)
        assert s.tick() == "incomplete"
    assert len(alerts.messages) == 1 and "INCOMPLETE" in alerts.messages[0]
    assert db.get_meta(META_OUTAGE) == at(2027, 1, 1, 9, 1, 10).isoformat()
    llm.unavailable = False
    clock.t = at(2027, 1, 1, 9, 6, 10)
    assert s.tick() == "success"
    assert alerts.messages[-1] == "Classy — scheduled runs back to normal (failing since 01-01-2027 09:01)"
    assert len(alerts.messages) == 2 and db.get_meta(META_OUTAGE) == ""
    clock.t = at(2027, 1, 1, 9, 7, 10)
    assert s.tick() == "success" and len(alerts.messages) == 2  # no outage, no message


def test_D45_a_new_outage_is_alerted_again(env):
    db, kura, llm, alerts, clock, runner = env
    clock.t = at(2027, 1, 1, 9, 0, 10)
    s = Scheduler(runner, db, "* * * * *", clock=clock)
    kura.notes["a.md"].content = "edited"
    for minute, down in ((1, True), (2, False), (3, True)):
        kura.notes["a.md"].content += "!"
        llm.unavailable = down
        clock.t = at(2027, 1, 1, 9, minute, 10)
        s.tick()
    assert len(alerts.messages) == 3  # failing, back, failing again
