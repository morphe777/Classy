"""Consistency-based confidence (spec "Appel LLM"; D-08). Pure functions.

A *pass* classifies every chunk of a note once. Within a pass, chunks combine to the most
sensitive category (C1). Across passes, the majority wins; ties go to the most sensitive (C2).
Confidence = share of passes that voted for the winner (C3).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from classy.domain.categories import Catalog, Category, most_sensitive
from classy.domain.decision import Proposal


@dataclass(frozen=True)
class Answer:
    """One LLM answer for one chunk."""

    category: str
    reason: str
    mixed: bool


def combine_chunks(answers: list[Answer], catalog: Catalog) -> tuple[Category, bool, str]:
    """C1: one pass over N chunks → most sensitive category; mixed if several chunks or any chunk mixed."""
    if not answers:
        raise ValueError("no answer")
    cats = [_cat(a.category, catalog) for a in answers]
    winner = most_sensitive(cats)
    reason = next(a.reason for a, c in zip(answers, cats, strict=True) if c.name == winner.name)
    mixed = len(answers) > 1 or any(a.mixed for a in answers)
    return winner, mixed, reason


def vote(passes: list[tuple[Category, bool, str]]) -> Proposal:
    """C2 + C3: majority over passes, tie → most sensitive; confidence = agreement rate."""
    if not passes:
        raise ValueError("no pass")
    counts = Counter(c.name for c, _, _ in passes)
    top = max(counts.values())
    tied = [c for c, _, _ in passes if counts[c.name] == top]
    winner = most_sensitive(tied)
    reason = next(r for c, _, r in passes if c.name == winner.name)
    return Proposal(
        category=winner,
        confidence=round(top / len(passes), 4),
        mixed=any(m for _, m, _ in passes),
        reason=reason,
        votes=dict(counts),
    )


def _cat(name: str, catalog: Catalog) -> Category:
    cat = catalog.get(name)
    if cat is None or cat.replaced_by:
        raise ValueError(f"category outside the enum: {name!r}")
    return cat
