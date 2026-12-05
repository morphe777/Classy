"""Kura's category catalog, as Classy sees it (pure)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Category:
    name: str
    label: str
    description: str
    level: int
    level_label: str
    replaced_by: str | None = None


def most_sensitive(cats: list[Category]) -> Category:
    """Most sensitive category; tie at equal level → alphabetical name first (D-08)."""
    if not cats:
        raise ValueError("empty list")
    return min(cats, key=lambda c: (-c.level, c.name.lower()))


class Catalog:
    """The catalog read from list_categories. Names compare case-insensitively (as in Kura)."""

    def __init__(self, categories: list[Category]) -> None:
        self.all = list(categories)
        self._by_lower = {c.name.lower(): c for c in categories}

    def get(self, name: str | None) -> Category | None:
        if not name:
            return None
        return self._by_lower.get(name.lower())

    @property
    def active(self) -> list[Category]:
        """Categories the LLM may propose: not replaced."""
        return [c for c in self.all if not c.replaced_by]

    def effective(self, name: str | None) -> Category | None:
        """Category that counts for a stored value: the replacement if it was replaced (D-10), None if unknown."""
        cat = self.get(name)
        seen: set[str] = set()
        while cat is not None and cat.replaced_by and cat.name not in seen:
            seen.add(cat.name)
            nxt = self.get(cat.replaced_by)
            if nxt is None:
                return None
            cat = nxt
        return cat
