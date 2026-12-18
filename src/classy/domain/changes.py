"""D-43: a scheduled run reads Kura's whole index only when something changed. Pure functions.

Classy asks Kura for the changes of the last hour (one light call) and compares them with what it saw at its last
full read. Same answer, and that read is less than an hour old: nothing to do. Otherwise (a change, a truncated
answer, no full read yet, or a full read an hour old or more): read the whole index, as before.
The hourly full read also retries the notes in error (D-20) and catches what the change list cannot show.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from typing import Any

FULL_READ_EVERY = timedelta(hours=1)
WINDOW_HOURS = 1  # Kura's smallest window; must cover FULL_READ_EVERY
LIMIT = 1000  # Kura's largest page: past it the answer is truncated and the index is read


def fingerprint(changes: dict[str, Any]) -> str | None:
    """Fingerprint of a list_changes answer, without its window bounds. None when Kura truncated it."""
    if changes.get("truncated"):
        return None
    notes = sorted(json.dumps(n, sort_keys=True) for n in changes.get("notes") or [])
    events = sorted(json.dumps(e, sort_keys=True) for e in changes.get("events") or [])
    return hashlib.sha256(json.dumps([notes, events]).encode()).hexdigest()


def must_read_index(fp: str | None, last_fp: str | None, last_full_read: datetime | None, now: datetime) -> bool:
    """D-43: read the whole index unless Kura reports the same changes as at a full read less than an hour old."""
    return (
        fp is None
        or fp != last_fp
        or last_full_read is None
        or now - last_full_read >= FULL_READ_EVERY
        or now < last_full_read  # clock set back: do not trust the saved time
    )
