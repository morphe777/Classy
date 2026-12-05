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
from classy.llm import LlmError, LlmPort, answer_schema, parse_answer, system_prompt, user_message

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
    def __init__(self, llm: LlmPort, model: str, passes: int, num_ctx: int, seed: int | None = None) -> None:
        self.llm = llm
        self.model = model
        self.passes = passes
        self.num_ctx = num_ctx
        self._rng = random.Random(seed)  # noqa: S311 - shuffling, not security

    def classify(self, path: str, text: str, catalog: Catalog) -> Proposal:
        active = catalog.active
        if not active:
            raise LlmError("no active category")
        schema = answer_schema(active)
        allowed = {c.name for c in active}
        results = []
        for n in range(self.passes):
            system = system_prompt(active, self._rng)
            chunks = split(text, chunk_budget_chars(self.num_ctx, system))
            answers = []
            for i, chunk in enumerate(chunks, 1):
                answers.append(self._ask(path, system, user_message(chunk, i, len(chunks)), schema, allowed, n, i))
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
                },
            )
            try:
                return parse_answer(raw, allowed)
            except LlmError as e:
                if attempt >= LLM_RETRIES:
                    raise
                log.warning("llm invalid answer, retrying", extra={"path": path, "error": str(e)})
        raise AssertionError("unreachable")
