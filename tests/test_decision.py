"""Decision matrix M1-M6 (spec) and D-09, D-10, D-11."""

from __future__ import annotations

import pytest

from classy.domain.categories import Catalog
from classy.domain.decision import Current, Motive, Proposal, Status, decide

T = 0.67  # threshold


def prop(
    catalog: Catalog, name: str, conf: float, mixed: bool = False, votes: dict[str, int] | None = None
) -> Proposal:
    return Proposal(catalog.get(name), conf, mixed, "r", votes or {name: round(conf * 3)})  # type: ignore[arg-type]


def run(catalog: Catalog, current: str | None, source: str | None, p: Proposal):
    return decide(Current(current, source), p, catalog, T, catalog.get("Health"))  # type: ignore[arg-type]


# --- M1 -----------------------------------------------------------------------------------
def test_M1_human_same_category_ok_no_write(catalog):
    d = run(catalog, "Finance", "human", prop(catalog, "Finance", 1.0))
    assert (d.write, d.status, d.rule) == (None, Status.OK, "M1")


def test_M1_human_differs_disagreement_never_writes(catalog):
    d = run(catalog, "Technical", "human", prop(catalog, "Health", 1.0))
    assert d.write is None and d.status is Status.DISAGREEMENT and Motive.HUMAN_DISAGREES in d.motives


def test_M1_human_wins_even_over_less_sensitive_low_confidence(catalog):
    d = run(catalog, "Health", "human", prop(catalog, "Technical", 0.34))
    assert d.write is None and d.status is Status.DISAGREEMENT


# --- M2 -----------------------------------------------------------------------------------
def test_M2_no_category_confident_writes_proposal(catalog):
    d = run(catalog, None, None, prop(catalog, "Technical", 1.0))
    assert d.write.name == "Technical" and d.status is Status.OK and d.write_confidence == 1.0


def test_M2_no_category_at_threshold_is_confident(catalog):
    d = run(catalog, None, None, prop(catalog, "Technical", 0.67))
    assert d.write.name == "Technical" and d.status is Status.OK


def test_M2_no_category_low_confidence_writes_fallback_and_review(catalog):
    p = prop(catalog, "Technical", 0.34, votes={"Technical": 1, "Personal": 1, "Finance": 1})
    d = run(catalog, None, None, p)
    assert d.write.name == "Health" and d.status is Status.REVIEW and Motive.LOW_CONFIDENCE in d.motives
    assert d.write_confidence == 0.0  # D-09: no pass voted for the fallback


def test_M2_unknown_category_counts_as_none(catalog):
    d = run(catalog, "NotInCatalog", None, prop(catalog, "Personal", 1.0))
    assert d.write.name == "Personal" and d.rule == "M2"


# --- M3 -----------------------------------------------------------------------------------
def test_M3_more_sensitive_confident_writes_ok(catalog):
    d = run(catalog, "Technical", "classifier", prop(catalog, "Health", 1.0))
    assert d.write.name == "Health" and d.status is Status.OK and d.rule == "M3"


def test_M3_more_sensitive_low_confidence_still_writes_and_review(catalog):
    d = run(catalog, "Technical", None, prop(catalog, "Finance", 0.34))
    assert d.write.name == "Finance" and d.status is Status.REVIEW and d.rule == "M3"


# --- M4 -----------------------------------------------------------------------------------
def test_M4_same_level_other_category_confident_writes(catalog):
    d = run(catalog, "Finance", "classifier", prop(catalog, "Security-Sensitive", 1.0))
    assert d.write.name == "Security-Sensitive" and d.status is Status.OK and d.rule == "M4"


def test_M4_same_level_low_confidence_keeps_current_review(catalog):
    d = run(catalog, "Finance", "classifier", prop(catalog, "Security-Sensitive", 0.5))
    assert d.write is None and d.status is Status.REVIEW and d.rule == "M4"


# --- M5 -----------------------------------------------------------------------------------
def test_M5_less_sensitive_never_writes_even_confident(catalog):
    d = run(catalog, "Health", "classifier", prop(catalog, "Technical", 1.0))
    assert d.write is None and d.status is Status.REVIEW and Motive.LESS_SENSITIVE in d.motives


# --- M6 / D-11 ----------------------------------------------------------------------------
def test_M6_mixed_puts_ok_note_in_review_with_split_and_keeps_write(catalog):
    d = run(catalog, None, None, prop(catalog, "Health", 1.0, mixed=True))
    assert d.write.name == "Health" and d.status is Status.REVIEW and Motive.SPLIT in d.motives


def test_M6_mixed_on_disagreement_keeps_disagreement(catalog):
    d = run(catalog, "Technical", "human", prop(catalog, "Health", 1.0, mixed=True))
    assert d.status is Status.DISAGREEMENT and Motive.SPLIT in d.motives


# --- D-10 ---------------------------------------------------------------------------------
def test_D10_same_category_writes_nothing(catalog):
    d = run(catalog, "Personal", "classifier", prop(catalog, "Personal", 1.0))
    assert (d.write, d.status, d.rule) == (None, Status.OK, "same")


def test_D10_same_category_case_insensitive(catalog):
    d = run(catalog, "personal", None, prop(catalog, "Personal", 1.0))
    assert d.write is None and d.rule == "same"


def test_D10_replaced_category_migrates_to_replacement(catalog):
    d = run(catalog, "OldPrivate", None, prop(catalog, "Personal", 0.34))
    assert d.write.name == "Personal" and d.status is Status.OK


def test_D10_replaced_category_compared_at_replacement_level(catalog):
    d = run(catalog, "OldPrivate", None, prop(catalog, "Technical", 1.0))  # Personal(2) > Technical(1)
    assert d.write is None and d.rule == "M5"


@pytest.mark.parametrize("conf", [0.0, 0.66])
def test_D09_write_confidence_is_agreement_for_written_category(catalog, conf):
    p = prop(catalog, "Finance", conf, votes={"Finance": 2, "Health": 1})
    d = run(catalog, "Technical", None, p)
    assert d.write.name == "Finance" and d.write_confidence == conf
