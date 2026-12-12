"""D-16: cron in the user's time zone, retry every hour after a failure, first failure alerted once,
catch-up of a missed slot, no catch-up on a fresh install. Clock fixed, tricky dates."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from classy.classifier import Classifier
from classy.db import Database
from classy.scheduler import META_DONE, Scheduler, due, next_slot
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
    clock = Clock(at(2026, 12, 31, 22, 0))
    from classy.runner import Runner

    runner = Runner(db, kura, Classifier(llm, "fake", 1, 4096, seed=1), alerts, 0.67, "", clock)
    return db, llm, alerts, clock, runner


def test_D16_slots_are_in_local_time_on_new_year_eve():
    assert next_slot("0 3 * * *", at(2026, 12, 31, 23, 59)) == at(2027, 1, 1, 3, 0)


def test_D16_end_of_month_late_evening():
    assert next_slot("30 23 L * *", at(2026, 2, 28, 23, 0)) == at(2026, 2, 28, 23, 30)


def test_D16_dst_spring_forward_slot_still_runs():
    # 2026-03-29 02:00 → 03:00 in Paris: a 03:00 slot exists and is in local time.
    assert next_slot("0 3 * * *", at(2026, 3, 29, 1, 0)).hour == 3


def test_D16_due_logic():
    cron = "0 3 * * *"
    now = at(2026, 12, 31, 3, 5)
    assert due(cron, now, None, None) == at(2026, 12, 31, 3, 0)
    assert due(cron, now, at(2026, 12, 31, 3, 0).isoformat(), None) is None  # done
    assert due(cron, now, at(2026, 12, 30, 3, 0).isoformat(), now - timedelta(minutes=5)) is None  # just tried
    assert due(cron, now + timedelta(hours=1), at(2026, 12, 30, 3, 0).isoformat(), now) is not None  # retry after 1 h


def test_D16_fresh_install_does_not_catch_up(env):
    db, llm, alerts, clock, runner = env
    s = Scheduler(runner, db, "0 3 * * *", "Europe/Paris", clock=clock)
    assert s.tick() is None and llm.calls == 0
    assert db.get_meta(META_DONE) == at(2026, 12, 31, 3, 0).isoformat()


def test_D16_runs_at_slot_then_not_again(env):
    db, llm, alerts, clock, runner = env
    s = Scheduler(runner, db, "0 3 * * *", "Europe/Paris", clock=clock)
    clock.t = at(2027, 1, 1, 3, 0, 20)
    assert s.tick() == "success"
    clock.t = at(2027, 1, 1, 3, 1)
    assert s.tick() is None


def test_D16_missed_slot_caught_up_at_start(env):
    db, llm, alerts, clock, runner = env
    db.set_meta(META_DONE, at(2026, 12, 29, 3, 0).isoformat())  # service was down on the 30th and 31st
    s = Scheduler(runner, db, "0 3 * * *", "Europe/Paris", clock=clock)
    assert s.tick() == "success" and db.get_meta(META_DONE) == at(2026, 12, 31, 3, 0).isoformat()


def test_D16_failure_retried_hourly_and_alerted_once(env):
    db, llm, alerts, clock, runner = env
    s = Scheduler(runner, db, "0 3 * * *", "Europe/Paris", clock=clock)
    llm.unavailable = True
    clock.t = at(2027, 1, 1, 3, 0, 10)
    assert s.tick() == "incomplete" and len(alerts.messages) == 1
    clock.t = at(2027, 1, 1, 3, 30)
    assert s.tick() is None  # less than an hour
    clock.t = at(2027, 1, 1, 4, 1)
    assert s.tick() == "incomplete" and len(alerts.messages) == 1  # retried, not re-alerted
    llm.unavailable = False
    clock.t = at(2027, 1, 1, 5, 2)
    assert s.tick() == "success" and db.get_meta(META_DONE) == at(2027, 1, 1, 3, 0).isoformat()


def test_invalid_cron_refused(env):
    db, llm, alerts, clock, runner = env
    with pytest.raises(ValueError):
        Scheduler(runner, db, "every night", "Europe/Paris", clock=clock)


# -- D-26: schedule changed in Administration, not configured ----------------------------------
def test_d26_new_schedule_does_not_catch_up_the_slot_it_creates(env):
    db, llm, _, clock, runner = env
    clock.t = at(2026, 12, 31, 12, 0)
    s = Scheduler(runner, db, "0 3 * * *", "Europe/Paris", clock=clock)
    assert s.tick() is None  # 03:00 done (fresh install)
    s.reschedule("0 11 * * *", "Europe/Paris")  # 11:00 already passed today
    assert s.tick() is None and llm.calls == 0
    assert s.next_run() == at(2027, 1, 1, 11, 0)
    clock.t = at(2027, 1, 1, 11, 0, 30)
    assert s.tick() == "success"


def test_d26_slot_passed_while_not_configured_is_skipped(env):
    db, llm, _, clock, runner = env
    ready = {"v": False}
    clock.t = at(2026, 12, 31, 2, 0)
    s = Scheduler(runner, db, "0 3 * * *", "Europe/Paris", clock=clock, ready=lambda: ready["v"])
    clock.t = at(2026, 12, 31, 3, 0, 30)
    assert s.tick() is None and llm.calls == 0
    ready["v"] = True  # configured at 10:00: the 03:00 slot is not run late
    clock.t = at(2026, 12, 31, 10, 0)
    assert s.tick() is None and llm.calls == 0
    clock.t = at(2027, 1, 1, 3, 0, 30)
    assert s.tick() == "success"


# -- D-28: several schedules, enabled ones only -----------------------------------------------
def test_d28_latest_slot_of_the_enabled_crons_runs(env):
    db, llm, _, clock, runner = env
    clock.t = at(2026, 12, 31, 1, 0)
    s = Scheduler(runner, db, ["0 3 * * *", "0 13 * * *"], "Europe/Paris", clock=clock)
    assert s.next_run() == at(2026, 12, 31, 3, 0)
    clock.t = at(2026, 12, 31, 3, 0, 30)
    assert s.tick() == "success"
    clock.t = at(2026, 12, 31, 12, 0)
    assert s.tick() is None and s.next_run() == at(2026, 12, 31, 13, 0)
    clock.t = at(2026, 12, 31, 13, 0, 30)
    assert s.tick() == "success"


def test_d28_no_enabled_schedule_means_no_scheduled_run(env):
    db, llm, _, clock, runner = env
    clock.t = at(2026, 12, 31, 1, 0)
    s = Scheduler(runner, db, [], "Europe/Paris", clock=clock)
    clock.t = at(2026, 12, 31, 3, 0, 30)
    assert s.tick() is None and s.next_run() is None and llm.calls == 0
    s.reschedule(["0 3 * * *"], "Europe/Paris")  # enabled at 03:00:30: today's 03:00 is not run late
    assert s.tick() is None and llm.calls == 0
