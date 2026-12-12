"""Decision matrix (spec "Matrice de décision", rules M1-M6; D-09, D-10, D-11). Pure function."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from classy.domain.categories import Catalog, Category


class Status(StrEnum):
    OK = "ok"
    REVIEW = "review"
    DISAGREEMENT = "disagreement"
    ERROR = "error"


class Motive(StrEnum):
    """Why a note is in review (shown in the UI)."""

    LOW_CONFIDENCE = "low_confidence"  # M2 fallback, M3 low, M4 low
    LESS_SENSITIVE = "less_sensitive"  # M5
    SPLIT = "split"  # M6
    HUMAN_DISAGREES = "human_disagrees"  # M1
    TOO_LARGE = "too_large"  # D-14
    TIMEOUT = "timeout"  # R1: Ollama did not answer in time for this note


@dataclass(frozen=True)
class Proposal:
    category: Category
    confidence: float  # share of passes that agreed, 0..1
    mixed: bool
    reason: str
    votes: dict[str, int]  # category name → number of passes


@dataclass(frozen=True)
class Current:
    """The note's classification in Kura, as listed by list_notes_index."""

    category: str | None
    class_source: str | None  # "classifier", "human" or None


@dataclass(frozen=True)
class Decision:
    write: Category | None  # category to write with source=classifier, None = write nothing
    write_confidence: float  # D-09
    status: Status
    motives: tuple[Motive, ...]
    rule: str  # M1..M5 or "same"


def decide(current: Current, proposal: Proposal, catalog: Catalog, threshold: float, fallback: Category) -> Decision:
    d = _matrix(current, proposal, catalog, threshold, fallback)
    if proposal.mixed and d.status is Status.OK:  # M6 / D-11: mixed puts the note in review, writing unchanged
        return Decision(d.write, d.write_confidence, Status.REVIEW, (*d.motives, Motive.SPLIT), d.rule)
    if proposal.mixed:
        return Decision(d.write, d.write_confidence, d.status, (*d.motives, Motive.SPLIT), d.rule)
    return d


def _conf_for(proposal: Proposal, cat: Category) -> float:
    total = sum(proposal.votes.values())
    return round(proposal.votes.get(cat.name, 0) / total, 4) if total else 0.0


def _matrix(current: Current, proposal: Proposal, catalog: Catalog, threshold: float, fallback: Category) -> Decision:
    prop = proposal.category
    confident = proposal.confidence >= threshold
    raw = catalog.get(current.category)
    eff = catalog.effective(current.category)
    replaced = raw is not None and eff is not None and raw.name != eff.name

    # M1: a human classification is never overwritten by Classy.
    if current.class_source == "human":
        if eff is not None and eff.name == prop.name:
            return Decision(None, 0.0, Status.OK, (), "M1")
        return Decision(None, 0.0, Status.DISAGREEMENT, (Motive.HUMAN_DISAGREES,), "M1")

    # M2: no current category (empty, unknown to the catalog).
    if eff is None:
        if confident:
            return Decision(prop, proposal.confidence, Status.OK, (), "M2")
        return Decision(fallback, _conf_for(proposal, fallback), Status.REVIEW, (Motive.LOW_CONFIDENCE,), "M2")

    if eff.name == prop.name:
        # D-10: same category. A replaced category is migrated to its replacement.
        if replaced:
            return Decision(prop, proposal.confidence, Status.OK, (), "same")
        return Decision(None, 0.0, Status.OK, (), "same")

    # M3: more sensitive → always written; review when confidence is low.
    if prop.level > eff.level:
        if confident:
            return Decision(prop, proposal.confidence, Status.OK, (), "M3")
        return Decision(prop, proposal.confidence, Status.REVIEW, (Motive.LOW_CONFIDENCE,), "M3")

    # M4: same level, other category → written only when confident.
    if prop.level == eff.level:
        if confident:
            return Decision(prop, proposal.confidence, Status.OK, (), "M4")
        return Decision(None, 0.0, Status.REVIEW, (Motive.LOW_CONFIDENCE,), "M4")

    # M5: less sensitive → never written.
    return Decision(None, 0.0, Status.REVIEW, (Motive.LESS_SENSITIVE,), "M5")
