"""Context budget and overlapping chunks (spec "Appel LLM"; D-15). Pure functions."""

from __future__ import annotations

CHARS_PER_TOKEN = 3  # prudent estimate (D-15)
ANSWER_MARGIN_TOKENS = 512
OVERLAP_RATIO = 0.10


def estimate_tokens(text: str) -> int:
    return -(-len(text) // CHARS_PER_TOKEN)


def chunk_budget_chars(num_ctx: int, system_prompt: str) -> int:
    """Characters of note text that fit in one call (K1)."""
    tokens = num_ctx - estimate_tokens(system_prompt) - ANSWER_MARGIN_TOKENS
    if tokens < 256:
        raise ValueError("num_ctx too small for the system prompt")
    return tokens * CHARS_PER_TOKEN


def split(text: str, max_chars: int) -> list[str]:
    """K2: the whole text if it fits; else chunks of ≤ max_chars overlapping by 10 %, cut on a line break
    when one exists in the second half of the window (never loses text)."""
    if len(text) <= max_chars:
        return [text]
    overlap = int(max_chars * OVERLAP_RATIO)
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            cut = text.rfind("\n", start + max_chars // 2, end)
            if cut != -1:
                end = cut + 1
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks
