"""One run (spec "Cycle d'un run"): lock, sync, classify one by one, decide, write, summary, alerts."""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from classy.alerts import AlertPort, run_failed_message, run_summary_message
from classy.classifier import Classifier, render_note
from classy.db import Database, NoteRow, RunningError
from classy.domain.categories import Catalog, Category, most_sensitive
from classy.domain.changes import LIMIT, WINDOW_HOURS, fingerprint, must_read_index
from classy.domain.decision import Current, Decision, Motive, Proposal, Status, decide
from classy.domain.sync import IndexItem, plan
from classy.kura import KuraError, KuraPort
from classy.llm import LlmError, LlmTimeout, LlmUnavailable

log = logging.getLogger("classy.runner")

ALERT_STATUSES = ("review", "disagreement", "error")
META_CHANGES = "changes_fingerprint"  # D-43: list_changes fingerprint taken before the last full read
META_FULL_READ = "full_read_at"  # D-43: when that full read started
META_LAST_CHECK = "scheduled_last_check"  # D-44: last successful scheduled run, kept in history or not


class RunBusy(Exception):
    """A run is already in progress (one run at a time)."""


class NotConfigured(Exception):
    """Kura is not set in Administration: no run can start (D-26)."""


@dataclass(frozen=True)
class RunConfig:
    """What a run works with, built from the settings of the moment (D-26)."""

    kura: KuraPort
    classifier: Classifier
    alerts: AlertPort
    threshold: float
    fallback_category: str
    public_url: str
    snapshot: dict[str, Any]


class RunAborted(Exception):
    """Stops the run: Kura or Ollama is unavailable, quota reached, configuration wrong."""

    def __init__(self, message: str, status: str = "failed") -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class RunResult:
    run_id: int
    status: str
    stats: dict[str, Any]
    error: str | None


class Runner:
    def __init__(
        self,
        db: Database,
        kura: KuraPort,
        classifier: Classifier,
        alerts: AlertPort,
        threshold: float,
        fallback_category: str,
        now: Callable[[], datetime],
        public_url: str = "",
        configure: Callable[[], RunConfig] | None = None,
    ) -> None:
        """`configure`, if given, is called at the start of each run and before a human action:
        settings saved in Administration apply from then on (D-26). It raises NotConfigured."""
        self.public_url = public_url
        self.configure = configure
        self.snapshot: dict[str, Any] = {}
        self.db = db
        self.kura = kura
        self.classifier = classifier
        self.alerts = alerts
        self.threshold = threshold
        self.fallback_category = fallback_category
        self.now = now
        self._lock = threading.Lock()
        self.current_run: int | None = None
        self.progress: dict[str, int] = {}

    @property
    def busy(self) -> bool:
        return self._lock.locked()

    # -- entry points -------------------------------------------------------------------
    def start(self, kind: str) -> int:
        """Start a run in a background thread. RunBusy if one is running."""
        run_id = self._begin(kind)
        threading.Thread(target=self._guarded, args=(run_id, kind), name=f"run-{run_id}", daemon=True).start()
        return run_id

    def run(self, kind: str, alert_failure: bool = True) -> RunResult:
        """Run in the calling thread (CLI, scheduler, tests). RunBusy if one is running."""
        run_id = self._begin(kind)
        return self._guarded(run_id, kind, alert_failure)

    def _begin(self, kind: str) -> int:
        """Thread lock (this process) + 'running' row (other processes, e.g. `classy run` in the console)."""
        if not self._lock.acquire(blocking=False):
            raise RunBusy
        try:
            self._apply()
            return self.db.start_run(kind, self._ts(), self.snapshot)
        except RunningError:
            self._lock.release()
            raise RunBusy from None
        except BaseException:
            self._lock.release()
            raise

    def _apply(self) -> None:
        """Takes the current settings (D-26). Called with the run lock held, or when no run is going on."""
        if self.configure is None:
            return
        cfg = self.configure()
        self.kura, self.classifier, self.alerts = cfg.kura, cfg.classifier, cfg.alerts
        self.threshold, self.fallback_category, self.public_url = cfg.threshold, cfg.fallback_category, cfg.public_url
        self.snapshot = cfg.snapshot

    def _guarded(self, run_id: int, kind: str, alert_failure: bool = True) -> RunResult:
        self.current_run = run_id
        self.progress = {}
        stats: dict[str, Any] = {}
        status, error = "success", None
        t0 = time.monotonic()
        log.info("run started", extra={"run_id": run_id, "kind": kind})
        try:
            stats = self._execute(run_id, kind)
        except RunAborted as e:
            status, error = e.status, str(e)
            stats = dict(self.progress)
        except Exception as e:  # any bug: the run fails, is logged and alerted, the service stays up
            log.exception("run crashed", extra={"run_id": run_id})
            status, error = "failed", f"internal error ({type(e).__name__})"  # message may quote data: type only
            stats = dict(self.progress)
        finally:
            stats["duration_s"] = round(time.monotonic() - t0, 1)
            self.db.end_run(run_id, self._ts(), status, stats, error)
            if kind == "scheduled" and status == "success":
                self.db.set_meta(META_LAST_CHECK, self._ts())
                if _nothing_done(stats):  # D-44: a scheduled run that changed nothing is not kept
                    self.db.delete_run(run_id)
            self.current_run = None
            self._lock.release()
        log.info("run ended", extra={"run_id": run_id, "status": status, **_flat(stats)})
        self._send_alerts(run_id, kind, status, stats, error, alert_failure)
        return RunResult(run_id, status, stats, error)

    # -- the run --------------------------------------------------------------------------
    def _execute(self, run_id: int, kind: str) -> dict[str, Any]:
        started = self.now()
        fp: str | None = None
        try:
            if kind == "scheduled":  # D-43: one light call first
                fp = fingerprint(self.kura.list_changes(WINDOW_HOURS, LIMIT))
                if not must_read_index(fp, self.db.get_meta(META_CHANGES), self._full_read_at(), started):
                    return {}
            categories = self.kura.list_categories()
            index = self.kura.list_index()
        except KuraError as e:
            hint = (
                " — the token needs the Classement capability, on a Kura that offers list_notes_index"
                if e.code == "forbidden"
                else ""
            )
            raise RunAborted(f"Kura: {e}{hint}") from None
        except Exception as e:
            raise RunAborted(f"Kura unreachable: {type(e).__name__}") from None
        catalog = Catalog(categories)
        self.db.set_meta("catalog", json.dumps([c.__dict__ for c in categories]))  # for the review UI
        fallback = self._fallback(catalog)

        p = plan(index, self.db.known(), kind == "reclassify_all")
        for old, new in p.renames:
            self.db.rename(old, new)
        self.db.purge(p.purges)
        counts: Counter[str] = Counter()
        self.progress = {
            "index": len(index),
            "to_classify": len(p.to_classify),
            "renamed": len(p.renames),
            "purged": len(p.purges),
            "unchanged": p.unchanged,
            "no_hash": sum(1 for i in index if not i.hash),
            "done": 0,
        }
        if self.progress["no_hash"]:
            log.warning(
                "kura index without hash: run 'kura index rebuild'", extra={"stat_no_hash": self.progress["no_hash"]}
            )
        self.db.update_run_stats(run_id, self.progress)
        for item in p.to_classify:
            outcome = self._process(item, catalog, fallback)
            counts[outcome] += 1
            self.progress = {**self.progress, "done": self.progress["done"] + 1, **counts}
            self.db.update_run_stats(run_id, self.progress)
        if kind == "scheduled":  # D-43: the next scheduled runs compare with what Kura reported before this read
            self.db.set_meta(META_CHANGES, fp or "")
            self.db.set_meta(META_FULL_READ, started.isoformat())
        return dict(self.progress)

    def _full_read_at(self) -> datetime | None:
        raw = self.db.get_meta(META_FULL_READ)
        return datetime.fromisoformat(raw) if raw else None

    def _fallback(self, catalog: Catalog) -> Category:
        if not catalog.active:
            raise RunAborted("Kura lists no active category")
        if not self.fallback_category:
            return most_sensitive(catalog.active)
        cat = catalog.get(self.fallback_category)
        if cat is None or cat.replaced_by:
            raise RunAborted(
                f"fallback category {self.fallback_category!r} is not an active Kura category (Administration)"
            )
        return cat

    def _process(self, item: IndexItem, catalog: Catalog, fallback: Category) -> str:
        """Classify one note and save the result at once (D-06). Returns a counter name."""
        previous = self.db.get_note(item.path)
        try:
            note = self.kura.read_note(item.path)
        except KuraError as e:
            return self._on_kura_error(item, e, "read", previous)
        # D-38: the index dates from the start of the run, the note may have been classified since.
        if note.current is not None:
            item = replace(item, category=note.current.category, class_source=note.current.class_source)
        text = render_note(item.path, note.frontmatter, note.content)
        try:
            proposal = self.classifier.classify(item.path, text, catalog)
        except LlmUnavailable as e:  # R3: Ollama down → stop; the next run resumes (D-06)
            raise RunAborted(
                f"Ollama unreachable ({e}): run stopped, the next run resumes where it stopped", status="incomplete"
            ) from None
        except LlmTimeout as e:  # R1: this note only; it comes last at the next run (S5)
            self._save_error(item, note.hash, "llm:timeout", (Motive.TIMEOUT.value,), previous)
            log.warning("llm timeout", extra={"path": item.path, "error": str(e)})
            return "errors"
        except LlmError as e:
            self._save_error(item, note.hash, f"llm:{e}", (), previous)
            log.warning("llm failed", extra={"path": item.path, "error": str(e)})
            return "errors"

        decision = decide(Current(item.category, item.class_source), proposal, catalog, self.threshold, fallback)
        category, source, action = item.category, item.class_source, "kept"
        if decision.write is not None:
            try:
                self.kura.set_classification(
                    item.path, decision.write.name, decision.write_confidence, "classifier", note.hash
                )
            except KuraError as e:
                return self._on_kura_error(item, e, "write", previous, proposal)
            category, source, action = decision.write.name, "classifier", f"written:{decision.write.name}"
        self._save(item.path, note.hash, category, source, proposal, decision, action, previous)
        log.info(
            "note classified",
            extra={
                "path": item.path,
                "proposed": proposal.category.name,
                "confidence": proposal.confidence,
                "mixed": proposal.mixed,
                "rule": decision.rule,
                "status": decision.status.value,
                "action": action,
            },
        )
        return "written" if decision.write is not None else decision.status.value

    def _on_kura_error(
        self, item: IndexItem, e: KuraError, step: str, previous: NoteRow | None, proposal: Proposal | None = None
    ) -> str:
        if e.code == "rate_limited":  # D-13: after the client's retries, the quota is spent for now
            raise RunAborted(f"Kura quota reached ({step})", status="incomplete") from None
        if e.code == "unauthorized":
            raise RunAborted(f"Kura: {e.message}") from None
        motives = (Motive.TOO_LARGE.value,) if step == "read" and _too_large(e) else ()
        # conflict (note changed), forbidden (human meanwhile), not_found: retried at the next run (D-07).
        self._save_error(item, item.hash, f"{step}:{e.code}", motives, previous, proposal)
        log.warning("kura refused", extra={"path": item.path, "step": step, "code": e.code})
        return "errors"

    # -- persistence --------------------------------------------------------------------
    def _save(
        self,
        path: str,
        h: str,
        category: str | None,
        source: str | None,
        proposal: Proposal,
        decision: Decision,
        action: str,
        previous: NoteRow | None,
    ) -> None:
        row = NoteRow(
            path=path,
            hash=h,
            kura_category=category,
            class_source=source,
            proposed=proposal.category.name,
            confidence=proposal.confidence,
            votes=proposal.votes,
            mixed=proposal.mixed,
            model=self.classifier.model,
            reason=proposal.reason,
            status=decision.status.value,
            motives=tuple(m.value for m in decision.motives),
            rule=decision.rule,
            action=action,
            classified_at=self._ts(),
            alerted=False,
        )
        self.db.save_note(_keep_alerted(row, previous))

    def _save_error(
        self,
        item: IndexItem,
        h: str,
        action: str,
        motives: tuple[str, ...],
        previous: NoteRow | None,
        proposal: Proposal | None = None,
    ) -> None:
        row = NoteRow(
            path=item.path,
            hash=h,
            kura_category=item.category,
            class_source=item.class_source,
            proposed=proposal.category.name if proposal else None,
            confidence=proposal.confidence if proposal else None,
            votes=proposal.votes if proposal else {},
            mixed=proposal.mixed if proposal else False,
            model=self.classifier.model,
            reason=proposal.reason if proposal else None,
            status=Status.ERROR.value,
            motives=motives,
            rule=None,
            action=f"error:{action}",
            classified_at=self._ts(),
            alerted=False,
        )
        self.db.save_note(_keep_alerted(row, previous))

    # -- human actions (review UI) --------------------------------------------------------
    def human_classify(self, path: str, category: str) -> None:
        """set_classification with source=human (spec "Interface web"). KuraError on refusal."""
        row = self.db.get_note(path)
        if row is None:
            raise KeyError(path)
        if not self.busy:  # during a run, the run's Kura client is the current one
            self._apply()
        if self._already_human(row, category):  # D-38: nothing changes in the note, only the local status
            canon = row.kura_category or category
        else:
            res = self.kura.set_classification(path, category, 1.0, "human", row.hash)
            canon = str(res.get("category") or category)
        self.db.save_note(
            NoteRow(
                **{
                    **row.__dict__,
                    "kura_category": canon,
                    "class_source": "human",
                    "status": Status.OK.value,
                    "motives": (),
                    "action": f"human:{canon}",
                    "classified_at": self._ts(),
                }
            )
        )
        log.info("human classification", extra={"path": path, "category": canon})

    def _already_human(self, row: NoteRow, category: str) -> bool:
        """D-38: Kura already holds this category, set by a human, on the content Classy knows."""

        def same(cat: str | None, source: str | None) -> bool:
            return source == "human" and (cat or "").lower() == category.lower()

        if not same(row.kura_category, row.class_source):
            return False
        try:
            note = self.kura.read_note(row.path)
        except KuraError as e:
            if _too_large(e):  # cannot be read: the last index is what Classy knows
                return True
            raise
        return (
            note.hash == row.hash
            and note.current is not None
            and same(note.current.category, note.current.class_source)
        )

    # -- alerts (D-12) ----------------------------------------------------------------------
    def _send_alerts(
        self, run_id: int, kind: str, status: str, stats: dict[str, Any], error: str | None, alert_failure: bool
    ) -> None:
        try:
            if status in ("failed", "incomplete") and alert_failure:
                self.alerts.send(run_failed_message(run_id, kind, status, error))
            fresh = [r for r in self.db.notes_by_status(*ALERT_STATUSES) if not r.alerted]
            if fresh:
                self.alerts.send(run_summary_message(run_id, kind, status, stats, fresh, self.public_url))
                self.db.mark_alerted([r.path for r in fresh])
        except Exception:  # an alert failure must not hide the run result; it is logged
            log.exception("alert failed", extra={"run_id": run_id})

    def notify(self, text: str) -> None:
        """Sends an alert outside a run (D-45). A failure is logged, never raised."""
        try:
            self.alerts.send(text)
        except Exception:
            log.exception("alert failed")

    def _ts(self) -> str:
        return self.now().isoformat(timespec="seconds")


def _nothing_done(stats: dict[str, Any]) -> bool:
    """D-44: no note to classify, renamed or purged."""
    return not (stats.get("to_classify") or stats.get("renamed") or stats.get("purged"))


def _keep_alerted(row: NoteRow, previous: NoteRow | None) -> NoteRow:
    """D-12: a note already alerted is not alerted again while nothing changed."""
    same = (
        previous is not None
        and previous.alerted
        and previous.hash == row.hash
        and previous.status == row.status
        and previous.proposed == row.proposed
    )
    return NoteRow(**{**row.__dict__, "alerted": same})


def _too_large(e: KuraError) -> bool:
    msg = e.message.lower()
    return e.code == "too_large" or "volumineuse" in msg or "too large" in msg


def _flat(stats: dict[str, Any]) -> dict[str, Any]:
    return {f"stat_{k}": v for k, v in stats.items()}
