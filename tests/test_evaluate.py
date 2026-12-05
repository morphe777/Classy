"""Evaluation tool: reference file, metrics (E1 under-classification), rendering."""

from __future__ import annotations

import io

import pytest

from classy.classifier import Classifier
from classy.evaluate import Outcome, evaluate, read_reference, render, score
from tests.fakes import ScriptedLlm, keyword_rule


def test_reference_file_parsing(tmp_path, catalog):
    f = tmp_path / "ref.csv"
    f.write_text('path,category\n# comment\na.md,health\n"b, c.md",Technical\n', encoding="utf-8")
    assert read_reference(f, catalog) == [("a.md", "Health"), ("b, c.md", "Technical")]


@pytest.mark.parametrize("body", ["a.md,Nope\n", "a.md,OldPrivate\n", "a.md\n", "# only comments\n"])
def test_reference_file_refuses_bad_lines(tmp_path, catalog, body):
    f = tmp_path / "ref.csv"
    f.write_text(body, encoding="utf-8")
    with pytest.raises(ValueError):
        read_reference(f, catalog)


def test_E1_score_counts_under_over_same_level(catalog):
    outs = [
        Outcome("ok.md", "Health", "Health", 1.0, 2.0),
        Outcome("under.md", "Health", "Technical", 0.67, 4.0),
        Outcome("over.md", "Technical", "Finance", 1.0, 3.0),
        Outcome("side.md", "Finance", "Security-Sensitive", 0.34, 3.0),
        Outcome("err.md", "Personal", None, None, 0.0),
    ]
    r = score("m", outs, catalog)
    assert (r.notes, r.errors, r.accuracy, r.under, r.over, r.same_level_other) == (5, 1, 0.2, 1, 1, 1)
    assert r.under_paths == ["under.md"] and r.avg_seconds == 3.0
    assert r.confusion["Health"] == {"Health": 1, "Technical": 1} and r.confusion["Personal"] == {"(error)": 1}


def test_evaluate_runs_classifier_and_renders(catalog):
    clf = Classifier(ScriptedLlm(keyword_rule), "fake", 3, 4096, seed=1)
    texts = {"a.md": "my diagnosis", "b.md": "docker"}
    outs = evaluate(texts, [("a.md", "Health"), ("b.md", "Personal"), ("missing.md", "Technical")], clf, catalog)
    r = score("fake", outs, catalog)
    assert r.accuracy == round(1 / 3, 4) and r.under == 1 and r.errors == 1
    buf = io.StringIO()
    render([r, score("other", outs[:1], catalog)], catalog, buf)
    text = buf.getvalue()
    assert "UNDER-classified (less sensitive than expected): 1" in text and "- b.md" in text and "summary" in text


def test_E2_accuracy_by_agreement_and_E3_cache_share(catalog):
    outs = [
        Outcome("a.md", "Health", "Health", 1.0, 1.0),
        Outcome("b.md", "Health", "Technical", 1.0, 1.0),
        Outcome("c.md", "Personal", "Personal", 0.6667, 1.0),
    ]
    r = score("m", outs, catalog, {"calls": 9, "prompt_tokens": 1000, "cached_tokens": 600})
    assert r.by_agreement == {"100%": [2, 1], "67%": [1, 1]} and r.cached_share == 0.6
    buf = io.StringIO()
    render([r], catalog, buf)
    assert "100% agree: 1/2 right" in buf.getvalue() and "cache: 60%" in buf.getvalue()
