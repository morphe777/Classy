"""Shared fixtures: a fictional catalog shaped like Kura's (two categories share level 3)."""

from __future__ import annotations

import pytest

from classy.domain.categories import Catalog, Category

CATS = [
    Category("Technical", "Technical", "Code, infrastructure, tools.", 1, "Internal"),
    Category("Personal", "Personal", "Private life, family.", 2, "Restricted"),
    Category("Finance", "Finance", "Bank, taxes, salary.", 3, "Confidential"),
    Category("Security-Sensitive", "Security", "Passwords, keys, access.", 3, "Confidential"),
    Category("Health", "Health", "Medical data.", 4, "Critical"),
    Category("OldPrivate", "Old private", "Former category.", 2, "Restricted", replaced_by="Personal"),
]


@pytest.fixture
def catalog() -> Catalog:
    return Catalog(CATS)
