"""H1-H3: figures of the Home page, from a base filled by real runs (fake Kura, scripted LLM)."""

from __future__ import annotations

from classy.classifier import Classifier
from classy.db import Database
from classy.runner import Runner
from classy.web import home
from tests.conftest import CATS
from tests.fakes import FakeKura, FakeNote, ListAlerter, ScriptedLlm, keyword_rule, now


def test_h1_h3_home_figures():
    db = Database(":memory:")
    kura = FakeKura(CATS, {"a.md": FakeNote("my diagnosis"), "b.md": FakeNote("docker"), "c.md": FakeNote("x")})

    def rule(user, n):
        if "x\n" in user:
            return ["Technical", "Personal", "Finance"][n % 3]  # no majority → fallback + review
        return keyword_rule(user, n)

    Runner(db, kura, Classifier(ScriptedLlm(rule), "m", 3, 4096, seed=1), ListAlerter(), 0.66, "", now).run("manual")
    h = home.build(db, CATS, "2027-01-01 03:00 CET")
    tiles = {t.label: t for t in h.tiles}
    assert tiles["Notes"].value == "3" and tiles["To review"].value == "1" and tiles["To review"].tone == "warn"
    assert tiles["Errors"].href == "/review#errors" and tiles["Errors"].tone == ""
    assert tiles["Last run"].value == "success" and (tiles["Next run"].value, tiles["Next run"].sub) == (
        "2027-01-01 03:00",
        "CET",
    )
    assert [b.label for b in h.categories][0] == "Health · 4"  # most sensitive first
    assert {b.label: b.value for b in h.agreement} == {"All passes agree": 2, "Majority": 0, "No majority": 1}
    assert max(b.share for b in h.agreement) == 1.0 and [b.value for b in h.volume] == [3]


def test_h1_empty_base():
    h = home.build(Database(":memory:"), [], None)
    tiles = {t.label: t for t in h.tiles}
    assert tiles["Notes"].sub == "no run yet" and tiles["Speed"].value == "—" and tiles["Next run"].value == "none"
    assert h.categories == h.speed == h.volume == h.agreement == []
