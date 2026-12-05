"""Classify one note: render, chunk, N passes, vote (spec "Appel LLM")."""

from __future__ import annotations

import json
import logging
import random
from typing import Any

from classy.domain.categories import Catalog
from classy.domain.chunking import chunk_budget_chars, split
from classy.domain.consensus import combine_chunks, vote
from classy.domain.decision import Proposal
from classy.llm import LlmError, LlmPort, answer_schema, new_marker, parse_answer, system_prompt, user_message

log = logging.getLogger("classy.classifier")

LLM_RETRIES = 1  # one new attempt per call on an invalid answer


def render_note(path: str, frontmatter: dict[str, Any], content: str) -> str:
    """The text the LLM sees: path, front matter (kura_* keys removed again, defensively), body."""
    fm = {k: v for k, v in frontmatter.items() if not str(k).lower().startswith("kura_")}
    head = f"path: {path}\n"
    if fm:
        head += "front matter:\n" + json.dumps(fm, ensure_ascii=False, indent=1, default=str) + "\n"
    return head + "body:\n" + content


class Classifier:
    """N passes over the note. By default (D-24) the N passes send the SAME prompt: categories in the
    catalog order, one marker per note; only the sampling (temperature, seed per pass) varies, and
    Ollama serves the prompt from its prefix cache. `shuffle=True` restores a shuffled order per pass."""

    def __init__(
        self,
        llm: LlmPort,
        model: str,
        passes: int,
        num_ctx: int,
        seed: int | None = None,
        shuffle: bool = False,
    ) -> None:
        self.llm = llm
        self.model = model
        self.passes = passes
        self.num_ctx = num_ctx
        self.shuffle = shuffle
        self._rng = random.Random(seed)  # noqa: S311 - seeds and shuffling, not security
        self.stats: dict[str, int] = {"calls": 0, "prompt_tokens": 0, "cached_tokens": 0}

    def classify(self, path: str, text: str, catalog: Catalog) -> Proposal:
        active = catalog.active
        if not active:
            raise LlmError("no active category")
        schema = answer_schema(active)
        allowed = {c.name for c in active}
        tag = new_marker()
        results = []
        for n in range(self.passes):
            cats = list(active)
            if self.shuffle:
                self._rng.shuffle(cats)
            system = system_prompt(cats)
            chunks = split(text, chunk_budget_chars(self.num_ctx, system))
            answers = []
            for i, chunk in enumerate(chunks, 1):
                answers.append(self._ask(path, system, user_message(chunk, i, len(chunks), tag), schema, allowed, n, i))
            results.append(combine_chunks(answers, catalog))
        return vote(results)

    def _ask(
        self, path: str, system: str, user: str, schema: dict[str, Any], allowed: set[str], n: int, part: int
    ) -> Any:
        for attempt in range(LLM_RETRIES + 1):
            raw, call = self.llm.chat(system, user, schema, seed=self._rng.randrange(1, 2**31))
            log.info(
                "llm call",
                extra={
                    "path": path,
                    "model": call.model,
                    "pass_no": n + 1,
                    "part": part,
                    "duration_ms": call.duration_ms,
                    "prompt_tokens": call.prompt_tokens,
                    "output_tokens": call.output_tokens,
                    "cached_tokens": call.cached_tokens,
                },
            )
            self.stats["calls"] += 1
            self.stats["prompt_tokens"] += call.prompt_tokens or 0
            self.stats["cached_tokens"] += call.cached_tokens or 0
            try:
                return parse_answer(raw, allowed)
            except LlmError as e:
                if attempt >= LLM_RETRIES:
                    raise
                log.warning("llm invalid answer, retrying", extra={"path": path, "error": str(e)})
        raise AssertionError("unreachable")
