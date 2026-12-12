"""Evaluation CLI (spec "Outil d'évaluation"): models × hand-made reference file.

The metric that counts: UNDER-classifications, predicted category LESS sensitive than expected (E1).
Notes are read once through Kura and kept in memory only; nothing is written to Kura.
"""

from __future__ import annotations

import csv
import json
import sys
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TextIO

from classy.classifier import Classifier, render_note
from classy.config import Settings
from classy.domain.categories import Catalog
from classy.kura import KuraClient, KuraError
from classy.llm import LlmError, LlmUnavailable, OllamaClient


@dataclass(frozen=True)
class Outcome:
    path: str
    expected: str
    predicted: str | None  # None = error
    confidence: float | None
    seconds: float


@dataclass
class Report:
    model: str
    notes: int
    errors: int
    accuracy: float
    under: int  # E1: predicted less sensitive than expected — the metric that counts
    over: int
    same_level_other: int
    avg_seconds: float
    mean_confidence: float | None
    under_paths: list[str] = field(default_factory=list)
    confusion: dict[str, dict[str, int]] = field(default_factory=dict)  # expected → predicted → count
    # E2: is the vote informative? agreement level ("100%", "67%"…) → [notes, right]
    by_agreement: dict[str, list[int]] = field(default_factory=dict)
    cached_share: float | None = None  # E3: prompt tokens read from Ollama's cache / prompt tokens


def read_reference(path: str | Path, catalog: Catalog) -> list[tuple[str, str]]:
    """CSV `path,category` (UTF-8). Lines starting with # and a header line `path,category` are skipped.
    Unknown categories are refused (the file is checked before any LLM call)."""
    out: list[tuple[str, str]] = []
    with open(path, encoding="utf-8", newline="") as f:
        for n, row in enumerate(csv.reader(f), 1):
            if not row or row[0].strip().startswith("#"):
                continue
            if len(row) < 2:
                raise ValueError(f"line {n}: expected 'path,category'")
            p, c = row[0].strip(), row[1].strip()
            if n == 1 and (p.lower(), c.lower()) == ("path", "category"):
                continue
            cat = catalog.get(c)
            if cat is None or cat.replaced_by:
                raise ValueError(f"line {n}: {c!r} is not an active Kura category")
            out.append((p, cat.name))
    if not out:
        raise ValueError("empty reference file")
    return out


def score(model: str, outcomes: list[Outcome], catalog: Catalog, llm_stats: dict[str, int] | None = None) -> Report:
    """Pure: metrics from outcomes (and the classifier's token counters, for E3)."""
    done = [o for o in outcomes if o.predicted is not None]
    under = over = same_other = right = 0
    under_paths: list[str] = []
    confusion: dict[str, Counter[str]] = {}
    for o in outcomes:
        confusion.setdefault(o.expected, Counter())[o.predicted or "(error)"] += 1
    for o in done:
        exp, pred = catalog.get(o.expected), catalog.get(o.predicted)
        assert exp is not None and pred is not None
        if pred.name == exp.name:
            right += 1
        elif pred.level < exp.level:
            under += 1
            under_paths.append(o.path)
        elif pred.level > exp.level:
            over += 1
        else:
            same_other += 1
    by_agreement: dict[str, list[int]] = {}
    for o in done:
        if o.confidence is None:
            continue
        cell = by_agreement.setdefault(f"{o.confidence:.0%}", [0, 0])
        cell[0] += 1
        cell[1] += int(o.predicted == o.expected)
    prompt = (llm_stats or {}).get("prompt_tokens", 0)
    cached = (llm_stats or {}).get("cached_tokens", 0)
    confs = [o.confidence for o in done if o.confidence is not None]
    return Report(
        model=model,
        notes=len(outcomes),
        errors=len(outcomes) - len(done),
        accuracy=round(right / len(outcomes), 4) if outcomes else 0.0,
        under=under,
        over=over,
        same_level_other=same_other,
        avg_seconds=round(sum(o.seconds for o in done) / len(done), 2) if done else 0.0,
        mean_confidence=round(sum(confs) / len(confs), 4) if confs else None,
        under_paths=sorted(under_paths),
        confusion={e: dict(c) for e, c in confusion.items()},
        by_agreement=dict(sorted(by_agreement.items(), key=lambda kv: -float(kv[0].rstrip("%")))),
        cached_share=round(cached / prompt, 4) if prompt else None,
    )


def evaluate(
    texts: dict[str, str], reference: list[tuple[str, str]], classifier: Classifier, catalog: Catalog
) -> list[Outcome]:
    out = []
    for path, expected in reference:
        text = texts.get(path)
        if text is None:
            out.append(Outcome(path, expected, None, None, 0.0))
            continue
        t0 = time.monotonic()
        try:
            p = classifier.classify(path, text, catalog)
            out.append(Outcome(path, expected, p.category.name, p.confidence, time.monotonic() - t0))
        except LlmUnavailable:
            raise
        except LlmError:
            out.append(Outcome(path, expected, None, None, time.monotonic() - t0))
    return out


def render(reports: list[Report], catalog: Catalog, out: TextIO) -> None:
    names = [c.name for c in sorted(catalog.active, key=lambda c: (c.level, c.name))]
    for r in reports:
        out.write(f"\n=== {r.model}\n")
        out.write(
            f"notes {r.notes} · errors {r.errors} · accuracy {r.accuracy:.1%} · avg {r.avg_seconds:.1f} s/note"
            + (f" · mean confidence {r.mean_confidence:.0%}" if r.mean_confidence is not None else "")
            + "\n"
        )
        out.write(f">>> UNDER-classified (less sensitive than expected): {r.under}\n")
        for p in r.under_paths:
            out.write(f"    - {p}\n")
        out.write(f"over-classified: {r.over} · same level, other category: {r.same_level_other}\n")
        if r.by_agreement:
            parts = [f"{k} agree: {right}/{n} right" for k, (n, right) in r.by_agreement.items()]
            out.write("accuracy by agreement of the passes: " + " · ".join(parts) + "\n")
        if r.cached_share is not None:
            out.write(f"prompt tokens read from Ollama's cache: {r.cached_share:.0%}\n")
        cols = [*names, "(error)"]
        w = max(len(n) for n in [*cols, "expected \\ predicted"]) + 2
        out.write("expected \\ predicted".ljust(w) + "".join(c[: w - 1].rjust(w) for c in cols) + "\n")
        for e in names:
            row = r.confusion.get(e, {})
            out.write(e.ljust(w) + "".join(str(row.get(c, 0)).rjust(w) for c in cols) + "\n")
    if len(reports) > 1:
        out.write("\n=== summary (fewest under-classifications first)\n")
        for r in sorted(reports, key=lambda r: (r.under, -r.accuracy, r.avg_seconds)):
            out.write(f"{r.model:<24} under {r.under:>3} · accuracy {r.accuracy:.1%} · {r.avg_seconds:.1f} s/note\n")


def cmd_eval(settings: Settings, ref: str, models: list[str], passes: int | None, json_out: str) -> int:
    try:
        kura = KuraClient(settings.kura_url, settings.kura_token, settings.kura_ca_pem)
        catalog = Catalog(kura.list_categories())
        reference = read_reference(ref, catalog)
        texts: dict[str, str] = {}
        for path, _ in reference:
            try:
                n = kura.read_note(path)
                texts[path] = render_note(path, n.frontmatter, n.content)
            except KuraError as e:
                print(f"skip {path}: {e.code}", file=sys.stderr)
    except (KuraError, ValueError, OSError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    reports = []
    for model in (m.strip() for m in models if m.strip()):
        llm = OllamaClient(
            settings.ollama_url, model, settings.temperature, settings.num_ctx, settings.keep_alive,
            settings.llm_timeout_s,
        )  # fmt: skip
        clf = Classifier(llm, model, passes or settings.passes, settings.num_ctx, shuffle=settings.shuffle_categories)
        print(f"evaluating {model} on {len(reference)} notes…", file=sys.stderr)
        try:
            reports.append(score(model, evaluate(texts, reference, clf, catalog), catalog, clf.stats))
        except LlmUnavailable as e:
            print(f"{model}: {e}", file=sys.stderr)
    render(reports, catalog, sys.stdout)
    if json_out:
        Path(json_out).write_text(json.dumps([asdict(r) for r in reports], indent=2), encoding="utf-8")
    return 0 if reports else 1
