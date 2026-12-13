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

from classy import __version__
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


def shot(page, name: str, full_page: bool = True) -> None:
    d = os.environ.get("CLASSY_SCREENSHOTS")
    if d:
        Path(d).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(d) / f"{name}.png"), full_page=full_page)


def test_footer_state_whats_new_and_new_version(server, page, monkeypatch):
    """Dev skill, footer: app name only before login; then version · commit · last run (soft mark) · next run;
    the version opens What's new; a new server version offers a reload."""
    base, _, _ = server
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(base + "/")
    assert page.locator("footer").inner_text().strip() == "Classy"
    page.fill("#password", PASSWORD)
    page.click("main button[type=submit]")
    foot = page.locator("footer.app-footer")
    foot.locator(".commit").wait_for()
    text = " ".join(foot.inner_text().split())
    assert text.startswith(f"Classy {__version__} · dev"), text
    assert "Last run today 23:30" in text and "Next run tomorrow 03:00" in text  # 31 Dec 23:30 in Paris
    assert foot.locator("svg.mark.good").count() == 1 and foot.locator(".alert").count() == 0

    foot.locator("button.version").click()
    dialog = page.locator("dialog.whats-new")
    dialog.locator("section h3").first.wait_for()
    assert dialog.locator("section h3").first.inner_text().startswith(__version__)
    assert dialog.locator("a", has_text="Full history").count() == 1
    shot(page, "whats-new", full_page=False)
    page.keyboard.press("Escape")
    assert not dialog.is_visible()

    monkeypatch.setenv("CLASSY_REVISION", "abc1234")  # the server was updated while the tab stayed open
    # Back on the tab, as a browser fires it.
    page.evaluate("document.dispatchEvent(new Event('visibilitychange', {bubbles: true}))")
    foot.locator("button.pill", has_text="New version: reload").wait_for()
    shot(page, "footer-new-version", full_page=False)


def test_review_journey(server, page):
    base, kura, runner = server
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(base + "/review")
    assert page.locator("h1").inner_text() == "Log in"  # any page asks to log in first
    page.fill("#password", PASSWORD)
    page.click("main button[type=submit]")
    page.wait_for_url(base + "/")  # H1: Home after login
    page.locator(".kpi").first.wait_for()
    shot(page, "home")
    page.click(".kpi:has-text('To review')")
    page.wait_for_url("**/review")
    page.locator("text=old-doctor.md").wait_for()
    assert page.locator("text=Proposal less sensitive than current").count() == 1
    shot(page, "review")

    row = page.locator("tr", has_text="old-doctor.md")
    row.locator("button", has_text="Keep Health").click()
    page.wait_for_url("**/review")
    assert page.locator("[role=status]").inner_text().startswith("Archives/Projects/old-doctor.md → Health")
    assert kura.notes["Archives/Projects/old-doctor.md"].class_source == "human"

    page.click("text=Disagreements")
    page.locator("text=team.md").wait_for()
    shot(page, "disagreements")

    page.click("nav >> text=Runs")
    page.click("button:has-text('Run now')")
    assert page.locator("[role=status]").inner_text().startswith("Run #2 started")
    for _ in range(100):
        if not runner.busy:
            break
        time.sleep(0.05)
    page.reload()
    page.locator("td", has_text="manual").wait_for()
    shot(page, "runs")

    page.click("text=Administration")
    page.locator("#model").wait_for()
    assert page.input_value("#model") == "qwen3.5:4b"
    shot(page, "admin")

    # U1: auto → light → dark, kept from page to page
    page.click(".theme-toggle")
    page.click(".theme-toggle")
    assert page.get_attribute("html", "data-theme") == "dark"
    page.click("nav >> text=Home")
    page.locator(".kpi").first.wait_for()
    assert page.get_attribute("html", "data-theme") == "dark"
    shot(page, "home-dark")
    page.reload()  # the server sets the theme from the cookie, before any script
    assert page.get_attribute("html", "data-theme") == "dark"
    page.click("nav >> text=Administration")
    page.locator("#model").wait_for()
    shot(page, "admin-dark")

    # The Errors tile and the « i » help
    page.click("nav >> text=Home")
    page.click(".kpi:has-text('Errors')")
    page.wait_for_url("**/review#errors")
    page.locator("#errors").wait_for()


def test_small_screen_has_no_horizontal_overflow(server, page):
    base, *_ = server
    page.set_viewport_size({"width": 375, "height": 800})
    page.goto(base + "/login")
    page.fill("#password", PASSWORD)
    page.click("main button[type=submit]")
    page.wait_for_url(base + "/")
    for name in ("/", "/review", "/admin"):
        page.goto(base + name)
        page.locator("main h1").wait_for()
        page.wait_for_load_state("networkidle")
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
    assert page.locator("h1").inner_text() == "First launch"
    page.fill("#code", app.state.setup_code)
    page.fill("#password", PASSWORD)
    page.fill("#again", PASSWORD)
    shot(page, "setup")
    page.click("main button[type=submit]")
    page.wait_for_url("**/admin")
    alert = page.locator("footer.app-footer a.alert")  # an abnormal state links to the page that explains it
    assert alert.inner_text() == "Not configured" and alert.get_attribute("href") == "/admin"
    page.fill("#kura_url", "https://kura.test/mcp")
    page.fill("#kura_token", "kura_e2e_token")
    page.fill("#model", "qwen3.5:9b")
    page.check("input[name=shuffle_categories]")
    # Schedules read back in plain English; a typo is flagged before saving.
    rows = page.locator("table.schedules tbody tr")
    assert "At 03:00" in rows.nth(0).locator(".meaning").inner_text()
    page.fill("[aria-label='New cron']", "*/30 * * * *")
    assert rows.nth(1).locator(".meaning").inner_text() == "Every 30 minutes, every hour, every day"
    page.fill("[aria-label='New cron']", "0 25 * * *")
    assert rows.nth(2).locator(".meaning").inner_text() == "Not a valid cron"
    rows.nth(2).locator(".cron input").fill("")  # an emptied line is dropped
    assert rows.count() == 3
    # The save bar comes last, after the categories card.
    assert page.evaluate("document.querySelector('#s-categories').nextElementSibling.classList.contains('savebar')")
    assert page.locator(".savebar.dirty").count() == 1  # unsaved changes are shown
    page.click(".savebar button:has-text('Save')")
    assert page.locator("[role=status]").inner_text().startswith("Settings saved")
    s = store.get()
    assert (s.kura_token, s.model, s.shuffle_categories) == ("kura_e2e_token", "qwen3.5:9b", True)
    assert [x.cron for x in s.schedules] == ["0 3 * * *", "*/30 * * * *"]
    assert page.locator("text=kura_e2e_token").count() == 0  # a secret is never shown again
    shot(page, "admin-settings")
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    shot(page, "admin-bottom", full_page=False)  # sticky save bar, as seen at the end of the page
    page.hover("table.schedules >> xpath=.. >> .info")
    shot(page, "admin-schedule-help", full_page=False)
    page.set_viewport_size({"width": 375, "height": 800})
    assert page.evaluate("document.documentElement.scrollWidth") <= 375
