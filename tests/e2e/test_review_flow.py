"""Key user journey through the real HTTP server and a real browser: log in, review, accept, Run now.
Kura and the LLM are fakes (no real data); screenshots go to $CLASSY_SCREENSHOTS if set."""

from __future__ import annotations

import os
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from classy.classifier import Classifier
from classy.config import Boot, Settings, SettingsStore
from classy.db import Database
from classy.llm import ModelInfo
from classy.runner import Runner
from classy.web import auth
from classy.web.app import Status, create_app
from tests.conftest import CATS
from tests.fakes import FakeKura, FakeNote, ListAlerter, ScriptedLlm, now

pytestmark = pytest.mark.e2e
PASSWORD = "correct horse battery"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture
def server(tmp_path):
    db = Database(tmp_path / "classy.db")
    auth.set_password(db, PASSWORD)
    kura = FakeKura(
        CATS,
        {
            "Archives/Projects/bank-export.md": FakeNote("salary slip", "Technical", "classifier"),
            "Archives/Projects/old-doctor.md": FakeNote("diagnosis", "Health", "classifier"),
            "Archives/Projects/team.md": FakeNote("my family", "Personal", "human"),
            "Archives/Projects/infra.md": FakeNote("docker"),
        },
    )

    def rule(user: str, n: int) -> str:
        if "salary" in user:
            return ["Finance", "Finance", "Technical"][n % 3]  # 2/3 → M3 written, confident
        if "diagnosis" in user:
            return "Personal"  # M5: less sensitive → review
        if "family" in user:
            return "Health"  # M1: disagreement
        return ["Technical", "Personal", "Finance"][n % 3]  # M2 low confidence → fallback + review

    runner = Runner(
        db, kura, Classifier(ScriptedLlm(rule), "qwen3.5:4b", 3, 8192, seed=3), ListAlerter(), 0.67, "", now
    )
    runner.run("scheduled")
    status = Status(
        lambda: ("0.6.0", None),
        lambda: "0.13.0",
        lambda: "2027-01-01 03:00 CET",
        lambda: [ModelInfo("qwen3.5:4b", "4.7B", "Q4_K_M", 3.4)],
    )
    store = SettingsStore(db)
    store.save(Settings(kura_url="https://kura.test/mcp", kura_token="kura_x"))
    app = create_app(Boot(secure_cookies=False), db, runner, status, store)
    yield from serve(app, kura, runner)


def serve(app, kura, runner):
    port = free_port()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", kura, runner
    srv.should_exit = True
    t.join(5)


def shot(page, name: str) -> None:
    d = os.environ.get("CLASSY_SCREENSHOTS")
    if d:
        Path(d).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(d) / f"{name}.png"), full_page=True)


def test_review_journey(server, page):
    base, kura, runner = server
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(base + "/review")
    assert page.url.endswith("/login")
    page.fill("#password", PASSWORD)
    page.click("main button[type=submit]")
    page.wait_for_url(base + "/")  # H1: Home after login
    shot(page, "home")
    page.click(".kpi:has-text('To review')")
    page.wait_for_url("**/review")
    assert page.locator("text=old-doctor.md").count() == 1
    assert page.locator("text=Proposal less sensitive than current").count() == 1
    shot(page, "review")

    row = page.locator("tr", has_text="old-doctor.md")
    row.locator("button", has_text="Keep Health").click()
    page.wait_for_url("**/review")
    assert page.locator("[role=status]").inner_text().startswith("Archives/Projects/old-doctor.md → Health")
    assert kura.notes["Archives/Projects/old-doctor.md"].class_source == "human"

    page.click("text=Disagreements")
    assert page.locator("text=team.md").count() == 1
    shot(page, "disagreements")

    page.click("nav >> text=Runs")
    page.click("button:has-text('Run now')")
    assert page.locator("[role=status]").inner_text().startswith("Run #2 started")
    for _ in range(100):
        if not runner.busy:
            break
        time.sleep(0.05)
    page.reload()
    assert page.locator("td", has_text="manual").count() == 1
    shot(page, "runs")

    page.click("text=Administration")
    assert page.input_value("#model") == "qwen3.5:4b"
    shot(page, "admin")

    # U1: auto → light → dark, kept from page to page
    page.click(".theme-toggle")
    page.click(".theme-toggle")
    assert page.get_attribute("html", "data-theme") == "dark"
    page.click("nav >> text=Home")
    assert page.get_attribute("html", "data-theme") == "dark"
    shot(page, "home-dark")
    page.click("nav >> text=Administration")
    shot(page, "admin-dark")


def test_small_screen_has_no_horizontal_overflow(server, page):
    base, *_ = server
    page.set_viewport_size({"width": 375, "height": 800})
    page.goto(base + "/login")
    page.fill("#password", PASSWORD)
    page.click("main button[type=submit]")
    page.wait_for_url(base + "/")
    for name in ("/", "/review", "/admin"):
        page.goto(base + name)
        shot(page, "375" + name.replace("/", "-"))
        assert page.evaluate("document.documentElement.scrollWidth") <= 375, name


@pytest.fixture
def first_launch(tmp_path):
    db = Database(tmp_path / "classy.db")
    kura = FakeKura(CATS)
    runner = Runner(db, kura, Classifier(ScriptedLlm(lambda u, n: "Technical"), "f", 1, 8192), ListAlerter(), 0.67,
                    "", now)  # fmt: skip
    store = SettingsStore(db)
    app = create_app(
        Boot(secure_cookies=False), db, runner, Status(lambda: (None, None), lambda: None, lambda: None), store
    )
    for base, *_ in serve(app, kura, runner):
        yield base, app, store


def test_first_launch_setup_then_settings(first_launch, page):
    """D-26, D-27: code from the logs → password → Administration → Kura and model saved."""
    base, app, store = first_launch
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(base + "/")
    assert page.url.endswith("/setup")
    page.fill("#code", app.state.setup_code)
    page.fill("#password", PASSWORD)
    page.fill("#again", PASSWORD)
    shot(page, "setup")
    page.click("main button[type=submit]")
    page.wait_for_url("**/admin")
    page.fill("#kura_url", "https://kura.test/mcp")
    page.fill("#kura_token", "kura_e2e_token")
    page.fill("#model", "qwen3.5:9b")
    page.check("input[name=shuffle_categories]")
    page.click(".savebar button:has-text('Save')")
    page.wait_for_url("**/admin")
    assert page.locator("[role=status]").inner_text().startswith("Settings saved")
    s = store.get()
    assert (s.kura_token, s.model, s.shuffle_categories) == ("kura_e2e_token", "qwen3.5:9b", True)
    assert page.locator("text=kura_e2e_token").count() == 0  # a secret is never shown again
    shot(page, "admin-settings")
    page.set_viewport_size({"width": 375, "height": 800})
    assert page.evaluate("document.documentElement.scrollWidth") <= 375
