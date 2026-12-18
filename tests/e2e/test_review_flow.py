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
    foot = page.locator("footer")
    foot.get_by_text("dev", exact=True).wait_for()
    text = " ".join(foot.inner_text().split())
    assert text.startswith(f"Classy {__version__} · dev"), text
    assert "Last run today 23:30" in text and "Next run tomorrow 03:00" in text  # 31 Dec 23:30 in Paris
    assert foot.get_by_role("img", name="success").count() == 1 and foot.locator("a").count() == 0

    foot.get_by_role("button", name=__version__).click()
    dialog = page.get_by_role("dialog")
    dialog.locator("section h3").first.wait_for()
    assert dialog.locator("section h3").first.inner_text().startswith(__version__)
    assert dialog.locator("a", has_text="Full history").count() == 1
    shot(page, "whats-new", full_page=False)
    page.keyboard.press("Escape")
    dialog.wait_for(state="hidden")  # Escape closes it (after its fade-out)

    monkeypatch.setenv("CLASSY_REVISION", "abc1234")  # the server was updated while the tab stayed open
    # Back on the tab, as a browser fires it.
    page.evaluate("document.dispatchEvent(new Event('visibilitychange', {bubbles: true}))")
    foot.get_by_role("button", name="New version: reload").wait_for()
    shot(page, "footer-new-version", full_page=False)


def test_review_journey(server, page):
    base, kura, runner = server
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(base + "/review")
    assert page.locator("h1").inner_text() == "Log in"  # any page asks to log in first
    page.fill("#password", PASSWORD)
    page.click("main button[type=submit]")
    page.wait_for_url(base + "/")  # H1: Home after login
    page.locator("[data-tile]").first.wait_for()
    shot(page, "home")
    page.click("[data-tile='To review']")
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
    page.get_by_role("button", name="Manual (Run now)").wait_for()
    shot(page, "runs")

    page.click("text=Administration")
    page.locator("#model").wait_for()
    assert page.input_value("#model") == "qwen3.5:4b"
    shot(page, "admin")

    # U1: auto → light → dark, kept from page to page
    dark = "document.documentElement.classList.contains('dark')"
    toggle = page.locator("button[aria-label^='Theme']")
    toggle.click()
    toggle.click()
    assert page.evaluate(dark)
    page.click("nav >> text=Home")
    page.locator("[data-tile]").first.wait_for()
    assert page.evaluate(dark)
    shot(page, "home-dark")
    page.reload()  # D-33: theme.js applies it before the first paint
    assert page.evaluate(dark)
    page.click("nav >> text=Administration")
    page.locator("#model").wait_for()
    shot(page, "admin-dark")

    # The Errors tile and the « i » help
    page.click("nav >> text=Home")
    page.click("[data-tile='Errors']")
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
    alert = page.locator("footer a", has_text="Not configured")  # an abnormal state links to the page explaining it
    assert alert.get_attribute("href") == "/admin"
    page.fill("#kura_url", "https://kura.test/mcp")
    page.fill("#kura_token", "kura_e2e_token")
    page.fill("#model", "qwen3.5:9b")
    page.get_by_role("checkbox", name="Shuffle categories").click()
    # Schedules read back in plain English; a typo is flagged before saving.
    rows = page.locator("table[data-schedules] tbody tr")
    assert "At 03:00" in rows.nth(0).locator("[data-meaning]").inner_text()
    page.fill("[aria-label='New cron']", "*/30 * * * *")
    assert rows.nth(1).locator("[data-meaning]").inner_text() == "Every 30 minutes, every hour, every day"
    page.fill("[aria-label='New cron']", "0 25 * * *")
    assert rows.nth(2).locator("[data-meaning]").inner_text() == "Not a valid cron"
    rows.nth(2).locator("input[aria-label='Cron']").fill("")  # an emptied line is dropped
    assert rows.count() == 3
    # The save bar comes last, after the categories card.
    assert page.evaluate("document.querySelector('#s-categories').nextElementSibling.hasAttribute('data-savebar')")
    assert page.locator("[data-savebar][data-dirty]").count() == 1  # unsaved changes are shown
    page.click("[data-savebar] button:has-text('Save')")
    assert page.locator("[role=status]").inner_text().startswith("Settings saved")
    s = store.get()
    assert (s.kura_token, s.model, s.shuffle_categories) == ("kura_e2e_token", "qwen3.5:9b", True)
    assert [x.cron for x in s.schedules] == ["0 3 * * *", "*/30 * * * *"]
    assert page.locator("text=kura_e2e_token").count() == 0  # a secret is never shown again
    shot(page, "admin-settings")
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    shot(page, "admin-bottom", full_page=False)  # sticky save bar, as seen at the end of the page
    # The « i » help opens on hover, formatted from the API's light markup (D-33).
    page.locator("table[data-schedules]").locator("xpath=../..").get_by_role("button", name="Help").hover()
    tip = page.locator("[data-slot=popover-content]")
    tip.locator("code", has_text="0 3 * * *").wait_for()
    assert tip.locator("strong", has_text="10").count() == 1
    shot(page, "admin-schedule-help", full_page=False)
    page.mouse.move(0, 0)
    tip.wait_for(state="hidden")
    page.set_viewport_size({"width": 375, "height": 800})
    assert page.evaluate("document.documentElement.scrollWidth") <= 375


def log_in(page, base):
    page.goto(base + "/")
    page.fill("#password", PASSWORD)
    page.click("main button[type=submit]")
    page.locator("[data-tile]").first.wait_for()


WIDE = """[...document.querySelectorAll('[data-slot=table-container]')]
    .filter(e => e.scrollWidth > e.clientWidth).map(e => e.closest('section')?.innerText.slice(0, 30))"""


def test_D39_menu_lines_up_with_the_content_and_tables_fit(server, page):
    """The header lines up with the content: one line from 1024 px, else the menu below at the cards' left edge
    (lost in 2.0.0); no table is wider than its card."""
    base, _, runner = server
    stats = {"done": 208, "to_classify": 1208, "written": 104, "review": 31, "renamed": 12, "duration_s": 12770}
    run_id = runner.db.start_run("reclassify_all", "2026-12-31T22:10:00+01:00", {"model": "qwen3.5:9b"})
    runner.db.end_run(run_id, "2026-12-31T23:10:00+01:00", "incomplete", stats, "ollama unreachable: ConnectError")
    log_in(page, base)
    for width in (768, 820, 1024, 1180, 1280, 1440, 1920):
        page.set_viewport_size({"width": width, "height": 900})
        for name in ("/review", "/disagreements", "/runs", "/admin"):
            page.goto(base + name)
            page.locator("main table").first.wait_for()
            nav = page.locator("nav[aria-label=Main] a").first.bounding_box()
            last = page.locator("nav[aria-label=Main] a").last.bounding_box()
            head = page.locator("main h1").bounding_box()
            brand = page.locator("header a", has_text="Classy").bounding_box()
            right = page.locator("header button", has_text="Log out").bounding_box()
            # The header shares the content's box: icon on its left edge, log out on its right edge.
            assert abs(brand["x"] - head["x"]) <= 1 and abs(right["x"] + right["width"] - (width - head["x"])) <= 1
            mid = lambda b: b["y"] + b["height"] / 2  # noqa: E731
            if width >= 1024:  # 2.3.1: one line from 1024 px (iPad landscape), nothing overlaps
                assert abs(mid(nav) - mid(brand)) <= 2 and abs(mid(nav) - mid(right)) <= 2, (width, name)
                assert brand["x"] + brand["width"] <= nav["x"] and last["x"] + last["width"] <= right["x"]
            else:  # menu on its own line, lined up with the content
                assert abs(nav["x"] - head["x"]) <= 1 and nav["y"] > brand["y"] + brand["height"] - 1, (width, name)
            heads = [h.bounding_box() for h in page.locator("main thead").first.locator("th:visible").all()]
            for a, b in zip(heads, heads[1:], strict=False):
                assert a["x"] + a["width"] <= b["x"] + 1 or b["y"] > a["y"], (width, name)
            shot(page, f"{width}{name.replace('/', '-')}")
            if name != "/runs" or width >= 1280:
                assert page.evaluate(WIDE) == [], (width, name)


def test_D39_columns_sort_up_then_down(server, page):
    base, *_ = server
    log_in(page, base)
    page.goto(base + "/runs")
    table = page.locator("section", has=page.get_by_role("heading", name="Notes by status")).last.locator("table")
    counts = lambda: [int(x) for x in table.locator("tbody td:last-child").all_inner_texts()]  # noqa: E731
    head = table.get_by_role("columnheader", name="Notes")
    table.wait_for()
    head.get_by_role("button").click()
    assert counts() == sorted(counts()) and head.get_attribute("aria-sort") == "ascending"
    head.get_by_role("button").click()
    assert counts() == sorted(counts(), reverse=True) and head.get_attribute("aria-sort") == "descending"
    page.goto(base + "/review")
    note = page.get_by_role("columnheader", name="Note").first
    note.wait_for()
    assert note.get_attribute("aria-sort") == "ascending"
    paths = lambda: page.locator("tbody").first.locator("td:first-child").all_inner_texts()  # noqa: E731
    before = paths()
    note.get_by_role("button").click()
    assert len(before) == 3 and paths() == before[::-1]


def test_D39_field_text_14px_on_a_computer_16px_on_touch(server, browser):
    base, *_ = server
    for touch, size, height in ((False, "14px", 40), (True, "16px", 44)):
        ctx = browser.new_context(viewport={"width": 1180, "height": 820}, has_touch=touch, is_mobile=touch)
        page = ctx.new_page()
        log_in(page, base)
        page.goto(base + "/admin")
        page.locator("#model").wait_for()
        for field in ("#model", "#ollama_url"):
            assert page.locator(field).evaluate("e => getComputedStyle(e).fontSize") == size
            assert page.locator(field).bounding_box()["height"] == height
        ctx.close()


def test_D39_result_of_a_click_far_down_the_list_is_in_sight(server, page):
    base, kura, _ = server
    page.set_viewport_size({"width": 1280, "height": 420})
    log_in(page, base)
    page.goto(base + "/review")
    page.locator("tr", has_text="old-doctor.md").get_by_role("button", name="Accept Personal").click()
    status = page.locator("[role=status]")
    status.wait_for()
    assert "saved in Kura" in status.inner_text()
    assert page.evaluate("window.scrollY") > 0
    box = status.bounding_box()
    assert 56 <= box["y"] and box["y"] + box["height"] <= 420
    shot(page, "review-after-click", full_page=False)
    note = kura.notes["Archives/Projects/old-doctor.md"]
    assert (note.category, note.class_source) == ("Personal", "human")

    # A refusal says why and what to do, and the note stays in the list, marked.
    kura.notes["Archives/Projects/infra.md"].content = "edited in Obsidian"
    row = page.locator("tr", has_text="infra.md")
    row.get_by_role("button", name="Keep Health").click()
    row.get_by_text("Not applied: see the message above").wait_for()
    assert "The note was edited after Classy last read it" in status.inner_text()
    shot(page, "review-refused", full_page=False)


def test_D40_run_history_one_line_per_run(server, page):
    """A longer model name and a long error stay on one line; the type is an icon named on hover."""
    base, _, runner = server
    model = "qwen3.5:9b-instruct"
    stats = {"done": 1208, "to_classify": 1208, "written": 1104, "review": 131, "renamed": 112, "duration_s": 12770}
    run_id = runner.db.start_run("reclassify_all", "2026-12-31T22:10:00+01:00", {"model": model})
    runner.db.end_run(run_id, "2026-12-31T23:10:00+01:00", "interrupted", stats, "ollama unreachable: ConnectError")
    log_in(page, base)
    for width in (1280, 1440, 1920):
        page.set_viewport_size({"width": width, "height": 900})
        page.goto(base + "/runs")
        rows = page.locator("section", has=page.get_by_role("heading", name="History")).last.locator("tbody tr")
        rows.first.wait_for()
        assert [r.bounding_box()["height"] < 44 for r in rows.all()] == [True, True], width
        assert page.evaluate(WIDE) == [], width
        # Nothing is cut or spills over its column, but for the error (full text on hover).
        spill = "r => [...r.cells].slice(0, -1).filter(c => [c, ...c.querySelectorAll('.truncate')]"
        spill += ".some(e => e.scrollWidth > e.clientWidth)).map(c => c.innerText)"
        assert rows.first.evaluate(spill) == [], width
        heads = page.locator("section", has=page.get_by_role("heading", name="History")).last.locator("thead tr")
        assert heads.evaluate(spill) == [], width
    assert rows.nth(1).locator("td").last.inner_text() == "0"  # no error
    assert rows.first.locator("td").last.locator("span").get_attribute("title").startswith("ollama unreachable")
    rows.first.get_by_role("button", name="Reclassify all").hover()
    page.locator("[data-slot=popover-content]", has_text="Reclassify all").wait_for()
    page.set_viewport_size({"width": 1280, "height": 900})
    shot(page, "runs-history")


def test_D40_home_tiles_hold_their_value_and_show_the_status_as_an_icon(server, page):
    """2.3.0: the last run's status is an icon in the Runs tile; a failed run adds a red pill to the title."""
    base, _, runner = server
    log_in(page, base)
    names = {"success": "Success", "incomplete": "Incomplete", "interrupted": "Interrupted", "failed": "Failed"}
    for status, label in names.items():
        stats = {"done": 31, "to_classify": 1208, "duration_s": 12770}  # 411.9 s/note: a long value
        run_id = runner.db.start_run("scheduled", "2026-12-31T22:10:00+01:00", {"model": "m"})
        runner.db.end_run(run_id, "2026-12-31T23:10:00+01:00", status, stats, None)
        for width in (375, 820, 1024, 1180, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            page.goto(base + "/")
            tile = page.locator("section[aria-label=Indicators] > div", has=page.locator("[data-tile='Runs']"))
            tile.wait_for()
            assert tile.locator("[role=img]").first.get_attribute("aria-label").startswith(label)
            over = "es => es.filter(e => e.scrollWidth > e.clientWidth).map(e => e.innerText)"
            tiles = "section[aria-label=Indicators] > div"
            # Texts only: the « i » has a wider, invisible hit area (D-41).
            cards = page.locator(f"{tiles}, {tiles} [data-tile], {tiles} span:not([data-help], [data-help] *)")
            assert cards.evaluate_all(over) == [], (status, width, cards.evaluate_all(over))
            assert (page.get_by_role("link", name="Last run failed").count() == 1) == (status == "failed")
        shot(page, f"home-{status}")


def test_home_last_runs_one_series_few_notes_faded(server, page):
    """2.3.0: one column per run, speed as the bar, notes classified below; fewer than 5 notes = faded bar."""
    base, _, runner = server
    for done, dur in ((229, 6824.2), (0, 3), (1, 25)):
        run_id = runner.db.start_run("manual", "2026-12-31T22:10:00+01:00", {"model": "m"})
        runner.db.end_run(run_id, "2026-12-31T23:10:00+01:00", "success", {"done": done, "duration_s": dur}, None)
    log_in(page, base)
    chart = page.locator("figure")
    assert chart.get_attribute("aria-label") == "4 runs; last run #4: 25 s/note"
    bars = {c.get_attribute("data-run"): c.locator("[data-bar]") for c in chart.locator("li[data-run]").all()}
    assert bars["1"].count() == 0  # the fixture's run: no duration under the fixed clock, so no speed
    assert bars["2"].get_attribute("data-bar") == "full" and bars["3"].count() == 0  # no note, no bar
    assert bars["4"].get_attribute("data-bar") == "faded"
    chart.locator("li[data-run='2']").hover()
    tip = chart.locator("li[data-run='2'] [role=tooltip]")
    assert " ".join(tip.inner_text().split()) == "#2 · 229 notes · 29.8 s/note 2026-12-31 22:10"


@pytest.fixture
def quiet(tmp_path):
    """Everything settled, no schedule enabled: the states at 0 of Home."""
    db = Database(tmp_path / "classy.db")
    auth.set_password(db, PASSWORD)
    kura = FakeKura(CATS, {"infra.md": FakeNote("docker"), "tools.md": FakeNote("git")})
    runner = Runner(db, kura, Classifier(ScriptedLlm(lambda u, n: "Technical"), "m", 3, 8192), ListAlerter(), 0.67,
                    "", now)  # fmt: skip
    runner.run("manual")
    status = Status(lambda: ("0.6.0", None), lambda: "0.13.0", lambda: None)
    store = SettingsStore(db)
    store.save(Settings(kura_url="https://kura.test/mcp", kura_token="kura_x"))
    app = create_app(Boot(secure_cookies=False), db, runner, status, store)
    yield from serve(app, kura, runner)


def test_home_states_at_zero_and_no_schedule(quiet, page):
    base, *_ = quiet
    log_in(page, base)
    page.set_viewport_size({"width": 1180, "height": 900})
    tiles = page.locator("section[aria-label=Indicators]")
    review = tiles.locator("> div", has=page.locator("[data-tile='To review']"))
    assert review.get_by_text("Nothing to review").count() == 1 and review.get_by_text("Start review").count() == 0
    assert "2 of 2 settled" in review.inner_text() and "100%" in review.inner_text()
    for name in ("Disagreements", "Errors"):
        assert "✓ none" in tiles.locator("> div", has=page.locator(f"[data-tile='{name}']")).inner_text(), name
    runs = tiles.locator("> div", has=page.locator("[data-tile='Runs']"))
    assert runs.get_by_role("img", name="No schedule").count() == 1 and "none" in runs.inner_text()
    nav = page.locator("nav[aria-label=Main]")
    assert nav.inner_text().split() == ["Home", "Review", "Disagreements", "Runs", "Administration"]  # no 0 badge
    pill = page.get_by_role("link", name="No schedule enabled")
    assert page.get_by_role("link", name="Last run failed").count() == 0
    shot(page, "home-quiet")
    pill.click()
    page.wait_for_url("**/admin#s-schedule")


def test_home_screens_light_and_dark(server, page):
    """Screenshots for review at 1180 and 820 px (iPad), light and dark; no horizontal overflow."""
    base, _, runner = server
    for done, dur in ((229, 6824), (180, 4300), (2, 90), (41, 900), (0, 4), (12, 260), (95, 1890)):
        run_id = runner.db.start_run("scheduled", "2026-12-31T20:10:00+01:00", {"model": "m"})
        runner.db.end_run(run_id, "2026-12-31T21:10:00+01:00", "success", {"done": done, "duration_s": dur}, None)
    log_in(page, base)
    dark = "document.documentElement.classList.contains('dark')"
    toggle = page.locator("button[aria-label^='Theme']")
    toggle.click()  # auto → light
    for theme in ("light", "dark"):
        assert page.evaluate(dark) == (theme == "dark")
        for width in (1180, 820):
            page.set_viewport_size({"width": width, "height": 900})
            page.goto(base + "/")
            page.locator("figure").wait_for()
            assert page.evaluate("document.documentElement.scrollWidth") <= width, (theme, width)
            shot(page, f"home-{width}-{theme}")
        toggle.click()  # light → dark


def test_D41_explanations_are_in_the_i_never_a_tab_stop(server, page):
    """Each tile, chart, page title and card has its « i »; TAB never stops on one (dev skill, keyboard)."""
    base, *_ = server
    log_in(page, base)
    page.set_viewport_size({"width": 1440, "height": 900})
    expected = {"/": 5 + 3, "/review": 2, "/disagreements": 1, "/runs": 4}  # Home: 5 tiles, 3 cards
    for name, count in expected.items():
        page.goto(base + name)
        page.locator("main h1").wait_for()
        helps = page.locator("main").get_by_role("button", name="Help", exact=True)
        helps.nth(count - 1).wait_for()
        assert helps.count() == count, name
        assert helps.evaluate_all("es => es.every(e => e.tabIndex === -1)")
        shot(page, f"help{name.replace('/', '-')}")
    page.goto(base + "/")
    tile = page.locator("section[aria-label=Indicators] > div", has=page.locator("[data-tile='Runs']"))
    tile.get_by_role("button", name="Help").hover()
    page.locator("[data-slot=popover-content]", has_text="Next run is empty").wait_for()
    shot(page, "help-tile", full_page=False)
    tile.get_by_role("button", name="Help").click()
    assert page.url == base + "/"  # the « i » does not follow the link of its tile
