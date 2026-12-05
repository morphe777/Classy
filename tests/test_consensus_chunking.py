"""Consensus C1-C3 (D-08) and chunking K1-K2 (D-15)."""

from __future__ import annotations

import pytest

from classy.domain.categories import most_sensitive
from classy.domain.chunking import chunk_budget_chars, estimate_tokens, split
from classy.domain.consensus import Answer, combine_chunks, vote


def test_C1_single_chunk_not_mixed_unless_model_says(catalog):
    c, mixed, reason = combine_chunks([Answer("Personal", "family", False)], catalog)
    assert (c.name, mixed, reason) == ("Personal", False, "family")


def test_C1_chunks_keep_highest_level_and_set_mixed(catalog):
    c, mixed, reason = combine_chunks([Answer("Technical", "a", False), Answer("Health", "b", False)], catalog)
    assert (c.name, mixed, reason) == ("Health", True, "b")


def test_C1_answer_outside_enum_is_an_error(catalog):
    with pytest.raises(ValueError):
        combine_chunks([Answer("OldPrivate", "x", False)], catalog)


def test_C2_majority_wins(catalog):
    t, h = catalog.get("Technical"), catalog.get("Health")
    p = vote([(t, False, "a"), (t, False, "b"), (h, False, "c")])
    assert p.category.name == "Technical" and p.confidence == 0.6667 and p.votes == {"Technical": 2, "Health": 1}


def test_C2_tie_goes_to_most_sensitive(catalog):
    t, h = catalog.get("Technical"), catalog.get("Health")
    p = vote([(t, False, "a"), (h, False, "b")])
    assert p.category.name == "Health" and p.confidence == 0.5


def test_C2_D08_tie_at_equal_level_is_alphabetical(catalog):
    f, s = catalog.get("Finance"), catalog.get("Security-Sensitive")
    assert vote([(s, False, "s"), (f, False, "f")]).category.name == "Finance"
    assert most_sensitive([s, f]).name == "Finance"


def test_C3_unanimous_is_full_confidence_and_mixed_propagates(catalog):
    p = catalog.get("Personal")
    out = vote([(p, False, "a"), (p, True, "b"), (p, False, "c")])
    assert out.confidence == 1.0 and out.mixed is True


def test_K1_budget_shrinks_with_prompt():
    assert chunk_budget_chars(8192, "x" * 3000) == (8192 - 1000 - 512) * 3
    with pytest.raises(ValueError):
        chunk_budget_chars(1024, "x" * 3000)


def test_K1_estimate_rounds_up():
    assert estimate_tokens("abcd") == 2


def test_K2_small_text_single_chunk():
    assert split("hello", 100) == ["hello"]


def test_K2_large_text_overlapping_chunks_cover_everything():
    text = "".join(f"line {i:04d}\n" for i in range(1000))  # 10 000 chars
    chunks = split(text, 1000)
    assert len(chunks) > 10 and all(len(c) <= 1000 for c in chunks)
    assert chunks[0].startswith("line 0000") and chunks[-1].endswith("line 0999\n")
    for a, b in zip(chunks, chunks[1:], strict=False):
        assert b[:50] in a  # overlap: each chunk starts inside the previous one
    assert set("".join(chunks).splitlines()) == set(text.splitlines())


def test_K2_text_without_newlines_still_splits():
    chunks = split("x" * 2500, 1000)
    assert sum(len(c) for c in chunks) >= 2500 and all(len(c) <= 1000 for c in chunks)
