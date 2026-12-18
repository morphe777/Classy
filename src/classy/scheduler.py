"""Scheduled runs (D-16): cron in the TZ time zone; a failed slot is retried every hour until the next
slot; a missed slot (service stopped) is caught up at start. The slot counts as done only on success.
D-26: a schedule changed in Administration starts from its next slot (no catch-up of a slot that the
change itself creates); no run while Classy is not configured.
D-28: several crons; only the enabled ones count. The slot of the moment is the latest slot of any of
them; none enabled = no scheduled run.
D-45: one alert when scheduled runs start failing, one when they succeed again (an outage, not each slot)."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta

from croniter import croniter

from classy.config import ZONE
from classy.db import Database
from classy.runner import RunBusy, Runner

log = logging.getLogger("classy.scheduler")

RETRY_EVERY = timedelta(hours=1)
META_DONE = "scheduled_slot_done"  # ISO time of the last slot that succeeded
META_OUTAGE = "scheduled_outage_since"  # D-45: ISO time of the first failed scheduled run of an outage, "" = none


Crons = str | Sequence[str]


def _list(crons: Crons) -> list[str]:
    return [crons] if isinstance(crons, str) else list(crons)


def previous_slot(crons: Crons, now: datetime) -> datetime | None:
    """Latest slot ≤ now among the crons (D-28); None without cron."""
    slots = [croniter(c, now).get_prev(datetime) for c in _list(crons)]
    return max(slots) if slots else None


def next_slot(crons: Crons, now: datetime) -> datetime | None:
    slots = [croniter(c, now).get_next(datetime) for c in _list(crons)]
    return min(slots) if slots else None


def due(crons: Crons, now: datetime, done: str | None, last_attempt: datetime | None) -> datetime | None:
    """The slot to run now, or None. Pure, for tests.

    The latest slot ≤ now is due if it is not done, and no attempt for it happened within RETRY_EVERY.
    """
    slot = previous_slot(crons, now)
    if slot is None:
        return None
    if done is not None and datetime.fromisoformat(done) >= slot:
        return None
    if last_attempt is not None and last_attempt >= slot and now - last_attempt < RETRY_EVERY:
        return None
    return slot


class Scheduler:
    def __init__(
        self,
        runner: Runner,
        db: Database,
        crons: Crons,
        clock: Callable[[], datetime] | None = None,
        tick_s: float = 30.0,
        ready: Callable[[], bool] = lambda: True,
    ) -> None:
        self.crons = _valid(crons)
        self.runner = runner
        self.db = db
        self.zone = ZONE
        self.clock = clock or (lambda: datetime.now(self.zone))
        self.ready = ready
        self.tick_s = tick_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_attempt: datetime | None = None
        if self.db.get_meta(META_DONE) is None:  # fresh install: nothing to catch up before it
            self._mark_latest_done()

    def _mark_latest_done(self) -> None:
        slot = previous_slot(self.crons, self.clock())
        if slot is not None:
            self.db.set_meta(META_DONE, slot.isoformat())

    def reschedule(self, crons: Crons) -> None:
        """D-26, D-28: new schedules from Administration. Their latest slot counts as done."""
        new = _valid(crons)
        if new == self.crons:
            return
        self.crons = new
        self._mark_latest_done()
        self._last_attempt = None
        log.info("schedule changed")

    def next_run(self) -> datetime | None:
        """None when no schedule is enabled."""
        return next_slot(self.crons, self.clock())

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:  # the loop must survive; the failure is logged
                log.exception("scheduler tick failed")
            self._stop.wait(self.tick_s)

    def tick(self) -> str | None:
        """One check; returns the run status if a run happened."""
        now = self.clock()
        slot = due(self.crons, now, self.db.get_meta(META_DONE), self._last_attempt)
        if slot is None:
            return None
        if not self.ready():  # D-26: a slot passed while not configured is skipped, not caught up later
            self.db.set_meta(META_DONE, slot.isoformat())
            return None
        self._last_attempt = now
        outage = self.db.get_meta(META_OUTAGE) or ""
        try:
            res = self.runner.run("scheduled", alert_failure=not outage)
        except RunBusy:  # a manual run is going on: try again at the next tick
            self._last_attempt = None
            return None
        if res.status == "success":
            self.db.set_meta(META_DONE, slot.isoformat())
            if outage:
                self.db.set_meta(META_OUTAGE, "")
                self.runner.notify(back_to_normal_message(datetime.fromisoformat(outage)))
        elif not outage:
            self.db.set_meta(META_OUTAGE, now.isoformat())  # the runner alerted it; next failures stay silent
        else:
            log.info("scheduled run failed again", extra={"slot": slot.isoformat(), "status": res.status})
        return res.status


def back_to_normal_message(since: datetime) -> str:
    """D-45: end of an outage, its start in Paris time."""
    return f"Classy — scheduled runs back to normal (failing since {since.astimezone(ZONE):%d-%m-%Y %H:%M})"


def _valid(crons: Crons) -> list[str]:
    out = _list(crons)
    for c in out:
        if not croniter.is_valid(c):
            raise ValueError(f"invalid cron: {c!r}")
    return out
