"""Scheduled runs (D-16): cron in the TZ time zone; a failed slot is retried every hour until the next
slot; a missed slot (service stopped) is caught up at start. The slot counts as done only on success.
D-26: a schedule changed in Administration starts from its next slot (no catch-up of a slot that the
change itself creates); no run while Classy is not configured."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from croniter import croniter

from classy.db import Database
from classy.runner import RunBusy, Runner

log = logging.getLogger("classy.scheduler")

RETRY_EVERY = timedelta(hours=1)
META_DONE = "scheduled_slot_done"  # ISO time of the last slot that succeeded
META_FAILED = "scheduled_slot_failed"  # ISO time of the slot whose failure was already alerted


def previous_slot(cron: str, now: datetime) -> datetime:
    return croniter(cron, now).get_prev(datetime)


def next_slot(cron: str, now: datetime) -> datetime:
    return croniter(cron, now).get_next(datetime)


def due(cron: str, now: datetime, done: str | None, last_attempt: datetime | None) -> datetime | None:
    """The slot to run now, or None. Pure, for tests.

    The latest slot ≤ now is due if it is not done, and no attempt for it happened within RETRY_EVERY.
    """
    slot = previous_slot(cron, now)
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
        cron: str,
        tz: str,
        clock: Callable[[], datetime] | None = None,
        tick_s: float = 30.0,
        ready: Callable[[], bool] = lambda: True,
    ) -> None:
        if not croniter.is_valid(cron):
            raise ValueError(f"invalid cron: {cron!r}")
        self.runner = runner
        self.db = db
        self.cron = cron
        self.zone = ZoneInfo(tz)
        self.clock = clock or (lambda: datetime.now(self.zone))
        self.ready = ready
        self.tick_s = tick_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_attempt: datetime | None = None
        if self.db.get_meta(META_DONE) is None:  # fresh install: nothing to catch up before it
            self.db.set_meta(META_DONE, previous_slot(cron, self.clock()).isoformat())

    def reschedule(self, cron: str, tz: str) -> None:
        """D-26: new schedule from Administration. The latest slot of the new schedule counts as done."""
        if (cron, tz) == (self.cron, self.zone.key):
            return
        if not croniter.is_valid(cron):
            raise ValueError(f"invalid cron: {cron!r}")
        self.cron, self.zone = cron, ZoneInfo(tz)
        self.db.set_meta(META_DONE, previous_slot(cron, self.clock()).isoformat())
        self._last_attempt = None
        log.info("schedule changed")

    def next_run(self) -> datetime:
        return next_slot(self.cron, self.clock())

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
        slot = due(self.cron, now, self.db.get_meta(META_DONE), self._last_attempt)
        if slot is None:
            return None
        if not self.ready():  # D-26: a slot passed while not configured is skipped, not caught up later
            self.db.set_meta(META_DONE, slot.isoformat())
            return None
        self._last_attempt = now
        first_failure = self.db.get_meta(META_FAILED) != slot.isoformat()
        try:
            res = self.runner.run("scheduled", alert_failure=first_failure)
        except RunBusy:  # a manual run is going on: try again at the next tick
            self._last_attempt = None
            return None
        if res.status == "success":
            self.db.set_meta(META_DONE, slot.isoformat())
        elif first_failure:
            self.db.set_meta(META_FAILED, slot.isoformat())  # the runner alerted it; retries stay silent
        else:
            log.info("scheduled run failed again", extra={"slot": slot.isoformat(), "status": res.status})
        return res.status
