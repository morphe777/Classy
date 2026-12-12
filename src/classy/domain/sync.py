"""Index ↔ local base comparison (spec "Cycle d'un run" step 2; D-07). Pure function."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class IndexItem:
    """One entry of Kura's list_notes_index."""

    path: str
    hash: str
    category: str | None
    class_source: str | None
    to_classify: bool


@dataclass(frozen=True)
class Known:
    """What the local base remembers of a note at its last pass."""

    path: str
    hash: str
    category: str | None
    class_source: str | None
    status: str


@dataclass
class SyncPlan:
    to_classify: list[IndexItem] = field(default_factory=list)
    renames: list[tuple[str, str]] = field(default_factory=list)  # (old path, new path)
    purges: list[str] = field(default_factory=list)
    unchanged: int = 0


def plan(index: list[IndexItem], known: dict[str, Known], reclassify_all: bool = False) -> SyncPlan:
    """S1 new or changed → classify; S2 same hash under a vanished path → rename, no LLM; S3 vanished → purge;
    S4 an index entry without hash is always classified and never matched as a rename; S5 notes in error
    last time are classified last."""
    out = SyncPlan()
    in_index = {i.path for i in index}
    vanished = {p: k for p, k in known.items() if p not in in_index}
    # S2: hash → vanished path(s), first in path order wins (determinism).
    by_hash: dict[str, list[str]] = {}
    for p in sorted(vanished):
        if vanished[p].hash:
            by_hash.setdefault(vanished[p].hash, []).append(p)

    for item in sorted(index, key=lambda i: i.path):
        k = known.get(item.path)
        if k is None:
            olds = by_hash.get(item.hash) if item.hash else None
            if olds:
                old = olds.pop(0)
                del vanished[old]
                out.renames.append((old, item.path))
                if reclassify_all or _needs_classification(item, known[old]):
                    out.to_classify.append(item)
                else:
                    out.unchanged += 1
                continue
            out.to_classify.append(item)  # S1: new note
            continue
        if reclassify_all or _needs_classification(item, k):
            out.to_classify.append(item)
        else:
            out.unchanged += 1

    out.purges = sorted(vanished)  # S3
    # S5 (R2): notes that failed last time come last, so that one hard note never blocks the others.
    out.to_classify.sort(key=lambda i: i.path in known and known[i.path].status == "error")
    return out


def _needs_classification(item: IndexItem, k: Known) -> bool:
    """D-07: hash changed, Kura flags it, category or source changed in Kura, or last pass failed."""
    return (
        not item.hash  # S4: no fingerprint in the index → cannot know it is unchanged
        or item.hash != k.hash
        or item.to_classify
        or (item.category or "").lower() != (k.category or "").lower()
        or item.class_source != k.class_source
        or k.status == "error"
    )
