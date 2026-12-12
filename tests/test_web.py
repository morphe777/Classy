"""Web UI: every route in ROUTES checked anonymous and logged in (ia.md), login, CSRF, review actions."""

from __future__ import annotations

import re
import time

import pytest
from fastapi.testclient import TestClient

from classy import __version__
from classy.classifier import Classifier
from classy.config import Boot, Settings, SettingsStore
from classy.db import Database
from classy.llm import ModelInfo
from classy.runner import Runner
from classy.web import auth
from classy.web.app import ROUTES, Status, create_app
from tests.conftest import CATS
from tests.fakes import FakeKura, FakeNote, ListAlerter, ScriptedLlm, keyword_rule, now

PASSWORD = "correct horse battery"


BOOT = Boot(secure_cookies=False)
CONFIGURED = Settings(kura_url="https://kura.test/mcp", kura_token="kura_secret_token")


@pytest.fixture
def saved():
    return []


@pytest.fixture
def status():
    return Status(
        lambda: ("0.6.0", None),
        lambda: None,
        lambda: "2027-01-01 03:00 CET",
        lambda: [ModelInfo("qwen3.5:4b", "4.7B", "Q4_K_M", 3.4), ModelInfo("qwen3.5:9b", "9.7B", "Q4_K_M", 6.6)],
    )


@pytest.fixture
def env(saved, status):
    db = Database(":memory:")
    auth.set_password(db, PASSWORD)
    store = SettingsStore(db)
    store.save(CONFIGURED)
    kura = FakeKura(CATS)
    runner = Runner(
        db, kura, Classifier(ScriptedLlm(keyword_rule), "fake", 3, 4096, seed=1), ListAlerter(), 0.67, "", now
    )
    app = create_app(BOOT, db, runner, status, store, saved.append)
    return TestClient(app), db, kura, runner


def login(client: TestClient) -> str:
    r = client.post("/login", data={"password": PASSWORD}, follow_redirects=False)
    assert r.status_code == 303
    page = client.get("/review").text
    return re.search(r'name="csrf" value="([^"]+)"', page).group(1)


def test_every_route_access(env):
    client, *_ = env
    for r in ROUTES:
        resp = client.request(r.method, r.path, follow_redirects=False, data={})
        if r.access == "public":
            assert resp.status_code in (200, 303), r
        elif r.method == "GET":
            assert resp.status_code == 303 and resp.headers["location"] == "/login", r
        else:
            assert resp.status_code == 401, r
    login(client)
    for r in ROUTES:
        if r.method == "GET":
            assert client.get(r.path).status_code == 200, r


def test_security_headers(env):
    client, *_ = env
    h = client.get("/login").headers
    assert "script-src 'none'" in h["content-security-policy"] and h["x-frame-options"] == "DENY"


def test_wrong_password_refused(env, monkeypatch):
    client, *_ = env
    monkeypatch.setattr(time, "sleep", lambda s: None)
    r = client.post("/login", data={"password": "nope"})
    assert "Wrong password" in r.text and client.get("/review", follow_redirects=False).status_code == 303


def first_launch():
    db = Database(":memory:")
    runner = Runner(
        db, FakeKura(CATS), Classifier(ScriptedLlm(keyword_rule), "f", 1, 4096), ListAlerter(), 0.67, "", now
    )
    app = create_app(BOOT, db, runner, Status(lambda: (None, None), lambda: None, lambda: None), SettingsStore(db))
    return TestClient(app), app, db


def test_d27_first_launch_goes_to_setup_and_logs_the_code(caplog):
    caplog.set_level("WARNING")
    client, app, _ = first_launch()
    code = app.state.setup_code
    assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}", code)
    assert any(getattr(r, "setup_code", None) == code for r in caplog.records)
    r = client.get("/review", follow_redirects=True)
    assert r.url.path == "/setup" and "Setup code" in r.text


def test_d27_setup_needs_the_code_then_works_once(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda s: None)
    client, app, db = first_launch()
    code = app.state.setup_code
    r = client.post("/setup", data={"code": "AAAA-AAAA-AAAA", "password": PASSWORD, "again": PASSWORD})
    assert r.status_code == 400 and "Wrong code" in r.text and not auth.has_password(db)
    r = client.post("/setup", data={"code": code, "password": PASSWORD, "again": "other one entirely"})
    assert "differ" in r.text and not auth.has_password(db)
    r = client.post("/setup", data={"code": code, "password": "short", "again": "short"})
    assert "12 characters" in r.text and not auth.has_password(db)
    r = client.post(
        "/setup", data={"code": code.lower().replace("-", " "), "password": PASSWORD, "again": PASSWORD},
        follow_redirects=False,
    )  # fmt: skip
    assert r.status_code == 303 and r.headers["location"] == "/admin"  # logged in, not configured yet
    assert auth.check_password(db, PASSWORD) and app.state.setup_code is None
    other = TestClient(client.app)
    r = other.post("/setup", data={"code": code, "password": "x" * 20, "again": "x" * 20}, follow_redirects=False)
    assert r.headers["location"] == "/login" and auth.check_password(db, PASSWORD)


def test_d27_no_setup_code_once_a_password_exists(env):
    client, *_ = env
    assert client.app.state.setup_code is None
    assert client.get("/setup", follow_redirects=False).headers["location"] == "/login"


def test_post_without_csrf_refused(env):
    client, *_ = env
    login(client)
    assert client.post("/runs", data={"kind": "manual"}).status_code == 403


def test_review_accept_writes_human_classification(env):
    client, db, kura, runner = env
    kura.notes = {"a.md": FakeNote("my diagnosis", "Health", "classifier")}
    # proposal less sensitive than current → M5 review
    runner.classifier.llm.rule = lambda u, n: "Technical"
    runner.run("manual")
    csrf = login(client)
    page = client.get("/review").text
    assert "a.md" in page and "Proposal less sensitive than current" in page
    r = client.post("/classify", data={"csrf": csrf, "path": "a.md", "action": "accept"}, follow_redirects=True)
    assert "a.md → Technical (your classification)" in r.text
    assert kura.notes["a.md"].category == "Technical" and kura.notes["a.md"].class_source == "human"
    assert "Nothing to review" in client.get("/review").text


def test_review_keep_and_choose(env):
    client, db, kura, runner = env
    kura.notes = {"a.md": FakeNote("x", "Health", "classifier"), "b.md": FakeNote("y", "Health", "classifier")}
    runner.classifier.llm.rule = lambda u, n: "Technical"
    runner.run("manual")
    csrf = login(client)
    client.post("/classify", data={"csrf": csrf, "path": "a.md", "action": "keep"})
    client.post("/classify", data={"csrf": csrf, "path": "b.md", "action": "choose", "category": "Finance"})
    assert (kura.notes["a.md"].category, kura.notes["a.md"].class_source) == ("Health", "human")
    assert (kura.notes["b.md"].category, kura.notes["b.md"].class_source) == ("Finance", "human")


def test_review_conflict_is_explained(env):
    client, db, kura, runner = env
    kura.notes = {"a.md": FakeNote("x", "Health", "classifier")}
    runner.classifier.llm.rule = lambda u, n: "Technical"
    runner.run("manual")
    kura.notes["a.md"].content = "edited in Obsidian"
    csrf = login(client)
    r = client.post("/classify", data={"csrf": csrf, "path": "a.md", "action": "accept"}, follow_redirects=True)
    assert "changed in the vault" in r.text and kura.notes["a.md"].category == "Health"


def test_unknown_category_refused(env):
    client, db, kura, runner = env
    kura.notes = {"a.md": FakeNote("x", "Health", "classifier")}
    runner.classifier.llm.rule = lambda u, n: "Technical"
    runner.run("manual")
    csrf = login(client)
    r = client.post(
        "/classify",
        data={"csrf": csrf, "path": "a.md", "action": "choose", "category": "OldPrivate"},
        follow_redirects=True,
    )
    assert "Unknown note or category" in r.text and kura.writes == []


def test_disagreements_page_lists_human_conflicts(env):
    client, db, kura, runner = env
    kura.notes = {"h.md": FakeNote("my diagnosis", "Technical", "human")}
    runner.run("manual")
    login(client)
    page = client.get("/disagreements").text
    assert "h.md" in page and "Accept Health" in page and "Keep Technical" in page


def test_run_now_button_starts_a_run(env):
    client, db, kura, runner = env
    kura.notes = {"a.md": FakeNote("docker")}
    csrf = login(client)
    r = client.post("/runs", data={"csrf": csrf, "kind": "manual"}, follow_redirects=True)
    assert "started" in r.text
    for _ in range(200):
        if not runner.busy:
            break
        time.sleep(0.01)
    assert db.runs()[0].status == "success" and "success" in client.get("/runs").text


def test_admin_shows_versions_and_hides_secrets(env):
    client, *_ = env
    login(client)
    page = client.get("/admin").text
    assert "0.6.0" in page and "unreachable" in page and f"Classy {__version__}" in page
    assert "kura_secret_token" not in page and "Set: leave empty to keep" in page
    assert '<option value="qwen3.5:9b" >qwen3.5:9b — 9.7B · Q4_K_M · 6.6 GB</option>' in page  # U5: from Ollama


def admin_form(client: TestClient, csrf: str, **over: str) -> dict[str, str]:
    """The form as the browser sends it: current values, secrets empty, unchecked boxes absent."""
    page = client.get("/admin").text
    form = dict(re.findall(r'<input id="(\w+)" name="\1" value="([^"]*)"', page))
    for name, body in re.findall(r'<select id="(\w+)" name="\1">(.*?)</select>', page, re.S):
        opt = re.search(r'<option( value="([^"]*)")?\s*selected\s*>([^<]*)<', body)
        if opt:
            form[name] = opt.group(2) if opt.group(1) else opt.group(3)
    return {**form, "csrf": csrf, **over}


def test_d26_admin_saves_settings_for_the_next_run(env, saved):
    client, db, *_ = env
    csrf = login(client)
    form = admin_form(client, csrf, model="qwen3.5:9b", schedule_cron_0="30 2 * * *", schedule_on_0="on",
                      schedule_cron_1="0 13 * * 1-5")  # fmt: skip
    r = client.post("/admin", data=form, follow_redirects=True)
    assert "Settings saved" in r.text
    s = SettingsStore(db).get()
    assert (s.model, s.kura_token) == ("qwen3.5:9b", "kura_secret_token")
    assert [(x.cron, x.enabled) for x in s.schedules] == [("30 2 * * *", True), ("0 13 * * 1-5", False)]
    assert saved[-1].enabled_crons == ["30 2 * * *"]  # schedules and logs applied at once
    page = client.get("/admin").text
    assert 'name="schedule_on_0" aria-label="Enabled: 30 2 * * *" checked' in page
    assert 'name="schedule_cron_2"' in page  # an empty line to add one more


def test_d26_admin_refuses_an_invalid_value_and_saves_nothing(env, saved):
    client, db, *_ = env
    csrf = login(client)
    r = client.post("/admin", data=admin_form(client, csrf, model="qwen3.5:9b", passes="0"))
    assert r.status_code == 400 and "Not saved. Passes per note: 1 to 9" in r.text
    assert 'value="qwen3.5:9b"' in r.text  # what was typed is shown again
    assert SettingsStore(db).get().model == "qwen3.5:4b" and saved == []


def test_d26_not_configured_shows_admin_first(env):
    client, db, *_ = env
    SettingsStore(db).save(Settings())
    r = client.post("/login", data={"password": PASSWORD}, follow_redirects=False)
    assert r.headers["location"] == "/admin"
    assert "Classy is not configured yet" in client.get("/review").text


def test_admin_explains_why_kura_is_unreachable(env, status):
    client, *_ = env
    login(client)
    status.kura_check = lambda: (None, "token refused (HTTP 401/403): check the Kura token")
    page = client.get("/admin").text
    assert "unreachable" in page and "token refused (HTTP 401/403)" in page


def test_u8_test_alert_uses_the_form_values_and_saves_nothing(env, status):
    client, db, *_ = env
    sent = []
    status.send_test_alert = sent.append
    csrf = login(client)
    r = client.post("/admin/test-alert", data=admin_form(client, csrf), follow_redirects=True)
    assert "No Telegram bot set" in r.text and sent == []
    form = admin_form(client, csrf, telegram_bot_token="b0t", telegram_chat_id="42")
    r = client.post("/admin/test-alert", data=form, follow_redirects=True)
    assert "Test alert sent" in r.text and (sent[0].telegram_bot_token, sent[0].telegram_chat_id) == ("b0t", "42")
    assert SettingsStore(db).get().telegram_bot_token == ""  # not saved


def test_logout(env):
    client, *_ = env
    csrf = login(client)
    client.post("/logout", data={"csrf": csrf})
    assert client.get("/review", follow_redirects=False).status_code == 303


def test_icons_are_served_without_login(env):
    client, *_ = env
    page = client.get("/login").text
    for path, kind in (("/images/favicon.ico", "image/"), ("/images/icon.svg", "image/svg"),
                       ("/images/apple-touch-icon.png", "image/png")):  # fmt: skip
        assert f'href="{path}"' in page or f'src="{path}"' in page
        r = client.get(path)
        assert r.status_code == 200 and r.headers["content-type"].startswith(kind), path


# -- 0.4.0 interface ---------------------------------------------------------------------------
def test_u1_theme_cycles_auto_light_dark_and_is_kept_in_a_cookie(env):
    client, *_ = env
    assert "data-theme" not in client.get("/login").text.split(">", 2)[1]  # auto: follows the system
    for expected in ("light", "dark", "auto"):
        r = client.post("/theme", data={"back": "/login"}, follow_redirects=False)
        assert r.headers["location"] == "/login" and client.cookies.get("classy_theme") == expected
    client.post("/theme", data={"back": "/login"})
    assert '<html lang="en" data-theme="light">' in client.get("/login").text
    r = client.post("/theme", data={"back": "//evil.example/x"}, follow_redirects=False)
    assert r.headers["location"] == "/"  # never off-site


def test_u3_every_setting_and_group_has_formatted_help(env):
    from classy.config import FIELDS, GROUPS
    from classy.web.help import HELP, render

    assert {f.name for f in FIELDS} | {f"group:{g}" for g in GROUPS} == set(HELP)
    html = str(render("schedules"))
    assert '<span class="li"><code>0 3 * * *</code> = every day at 03:00</span>' in html
    assert "<strong>10</strong>" in html and "<em>" in html
    client, *_ = env
    login(client)
    page = client.get("/admin").text
    assert page.count('class="info" tabindex="-1"') == len(FIELDS) + len(GROUPS)  # TAB skips them


def test_u3_help_escapes_html():
    from classy.web import help as h

    h.HELP["__t"] = "<b>x</b> **y**"
    try:
        assert str(h.render("__t")) == '<span class="p">&lt;b&gt;x&lt;/b&gt; <strong>y</strong></span>'
    finally:
        del h.HELP["__t"]


def test_u4_kura_group_folds_once_kura_answers(env, status):
    client, *_ = env
    login(client)
    assert (
        '<details class="group" >\n    <summary>\n      <span class="legend">Kura</span>' in client.get("/admin").text
    )
    status.kura_check = lambda: (None, "timeout")
    assert (
        '<details class="group" open>\n    <summary>\n      <span class="legend">Kura</span>'
        in client.get("/admin").text
    )


def test_u5_no_model_list_when_ollama_is_silent(env, status):
    client, *_ = env
    status.ollama_models = list
    login(client)
    page = client.get("/admin").text
    assert '<input id="model" name="model" value="qwen3.5:4b"' in page and "type the name" in page


def test_u6_context_above_the_model_maximum_is_refused(env, status):
    client, db, *_ = env
    status.max_context = lambda model: 32768 if model == "qwen3.5:4b" else None
    csrf = login(client)
    assert "Model maximum: 32 768" in client.get("/admin").text
    r = client.post("/admin", data=admin_form(client, csrf, num_ctx="65536"))
    assert r.status_code == 400 and "at most 32768 for qwen3.5:4b" in r.text
    assert SettingsStore(db).get().num_ctx == 16384


def test_h1_home_tiles_link_to_their_pages(env):
    client, db, kura, runner = env
    kura.notes = {"a.md": FakeNote("x", "Health", "classifier"), "b.md": FakeNote("docker")}
    runner.classifier.llm.rule = lambda u, n: "Technical"
    runner.run("manual")
    login(client)
    page = client.get("/").text
    assert 'href="/review#errors"' in page and 'href="/review"' in page
    assert "Notes by category in Kura" in page and "Agreement of the passes" in page
    assert client.get("/review").text.count('id="errors"') == 1
