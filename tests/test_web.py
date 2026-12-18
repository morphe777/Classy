"""API /api/v1 (D-31): every route in ROUTES checked anonymous and logged in (ia.md), login, setup, CSRF
defences, review actions, Administration. The same rules as the former server-rendered pages."""

from __future__ import annotations

import asyncio
import re
import time

import pytest
from fastapi.testclient import TestClient

from classy import __version__
from classy.classifier import Classifier
from classy.config import Boot, Settings, SettingsStore
from classy.db import Database
from classy.kura import KuraError
from classy.llm import ModelInfo
from classy.runner import Runner
from classy.web import api, auth
from classy.web.app import ROUTES, Status, create_app
from tests.conftest import CATS
from tests.fakes import FakeKura, FakeNote, ListAlerter, ScriptedLlm, keyword_rule, now

PASSWORD = "correct horse battery"
BOOT = Boot(secure_cookies=False)
CONFIGURED = Settings(kura_url="https://kura.test/mcp", kura_token="kura_secret_token")
API = "/api/v1"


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


def login(client: TestClient) -> None:
    r = client.post(f"{API}/session/login", json={"password": PASSWORD})
    assert r.status_code == 200, r.text


def wait(runner: Runner) -> None:
    for _ in range(300):
        if not runner.busy:
            return
        time.sleep(0.01)


# -- access, security -----------------------------------------------------------------------------
def test_every_route_access(env):
    client, *_ = env
    declared = {(r.method, r.path) for r in ROUTES}
    served = {
        (m, route.path)
        for route in client.app.routes
        for m in getattr(route, "methods", ()) or ()
        if route.path.startswith("/api/v1") and "{" not in route.path and m != "HEAD"
    }
    assert served <= declared, served - declared  # one list: nothing served that is not declared
    for r in ROUTES:
        resp = client.request(r.method, r.path, json={})
        if r.access == "session":
            assert resp.status_code == 401 and resp.json()["code"] == "unauthenticated", r
        else:
            assert resp.headers["content-type"] != "application/json" or resp.json().get("code") != "unauthenticated", r
    login(client)
    for r in ROUTES:
        if r.method == "GET" and r.path not in (f"{API}/notes", f"{API}/settings/max-context"):
            assert client.get(r.path).status_code == 200, r


def test_security_headers(env):
    client, *_ = env
    h = client.get(f"{API}/session").headers
    assert "script-src 'self'" in h["content-security-policy"] and h["x-frame-options"] == "DENY"
    assert h["cache-control"] == "no-store"


def test_d31_changes_must_be_json_and_same_origin(env):
    """CSRF (OWASP): a form of another site can send neither JSON nor a matching Origin."""
    client, db, kura, runner = env
    login(client)
    r = client.post(f"{API}/runs", data={"kind": "manual"})
    assert r.status_code == 415 and not runner.busy
    r = client.post(f"{API}/runs", json={"kind": "manual"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["code"] == "cross_origin" and not runner.busy
    r = client.post(f"{API}/session/login", data={"password": PASSWORD})
    assert r.status_code == 415


def test_session_cookie_is_strict_and_http_only(env):
    client, *_ = env
    r = client.post(f"{API}/session/login", json={"password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "samesite=strict" in cookie and "httponly" in cookie


def test_wrong_password_refused(env, monkeypatch):
    client, *_ = env
    monkeypatch.setattr(api, "PAUSE_S", 0)
    r = client.post(f"{API}/session/login", json={"password": "nope"})
    assert r.status_code == 401 and r.json()["message"] == "Wrong password."
    assert client.get(f"{API}/home").status_code == 401
    assert client.get(f"{API}/session").json()["authenticated"] is False


def test_logout(env):
    client, *_ = env
    login(client)
    client.post(f"{API}/session/logout", json={})
    assert client.get(f"{API}/home").status_code == 401


def test_unknown_api_route_is_json_404(env):
    client, *_ = env
    login(client)
    r = client.get(f"{API}/nope")
    assert r.status_code == 404 and r.json()["code"] == "not_found"


# -- first launch (D-27) --------------------------------------------------------------------------
def first_launch():
    db = Database(":memory:")
    runner = Runner(
        db, FakeKura(CATS), Classifier(ScriptedLlm(keyword_rule), "f", 1, 4096), ListAlerter(), 0.67, "", now
    )
    app = create_app(BOOT, db, runner, Status(lambda: (None, None), lambda: None, lambda: None), SettingsStore(db))
    return TestClient(app), app, db


def test_d27_first_launch_logs_the_code(caplog):
    caplog.set_level("WARNING")
    client, app, _ = first_launch()
    code = app.state.setup_code
    assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}", code)
    assert any(getattr(r, "setup_code", None) == code for r in caplog.records)
    assert client.get(f"{API}/session").json()["setup_needed"] is True


def test_d27_setup_needs_the_code_then_works_once(monkeypatch):
    monkeypatch.setattr(api, "PAUSE_S", 0)
    client, app, db = first_launch()
    code = app.state.setup_code
    setup = f"{API}/session/setup"
    r = client.post(setup, json={"code": "AAAA-AAAA-AAAA", "password": PASSWORD, "again": PASSWORD})
    assert r.status_code == 400 and "Wrong code" in r.json()["message"] and not auth.has_password(db)
    r = client.post(setup, json={"code": code, "password": PASSWORD, "again": "other one entirely"})
    assert "differ" in r.json()["message"] and not auth.has_password(db)
    r = client.post(setup, json={"code": code, "password": "short", "again": "short"})
    assert "12 characters" in r.json()["message"] and not auth.has_password(db)
    r = client.post(setup, json={"code": code.lower().replace("-", " "), "password": PASSWORD, "again": PASSWORD})
    assert r.status_code == 200 and r.json() == {"configured": False}  # logged in, not configured yet
    assert auth.check_password(db, PASSWORD) and app.state.setup_code is None
    assert client.get(f"{API}/session").json()["authenticated"] is True
    other = TestClient(client.app)
    r = other.post(setup, json={"code": code, "password": "x" * 20, "again": "x" * 20})
    assert r.status_code == 409 and auth.check_password(db, PASSWORD)


def test_d27_no_setup_code_once_a_password_exists(env):
    client, *_ = env
    assert client.app.state.setup_code is None
    assert client.get(f"{API}/session").json()["setup_needed"] is False


# -- review ---------------------------------------------------------------------------------------
def classify(client, **body):
    return client.post(f"{API}/notes/classify", json=body)


def test_review_accept_writes_human_classification(env):
    client, db, kura, runner = env
    kura.notes = {"a.md": FakeNote("my diagnosis", "Health", "classifier")}
    runner.classifier.llm.rule = lambda u, n: "Technical"  # less sensitive than current → M5 review
    runner.run("manual")
    login(client)
    rows = client.get(f"{API}/notes?status=review").json()["rows"]
    assert rows[0]["path"] == "a.md"
    assert {"code": "less_sensitive", "text": "Proposal less sensitive than current"} in rows[0]["motives"]
    llm_calls = runner.classifier.llm.calls
    r = classify(client, path="a.md", action="accept")
    assert r.json()["message"] == "a.md → Technical: saved in Kura as your classification."
    assert kura.notes["a.md"].category == "Technical" and kura.notes["a.md"].class_source == "human"
    assert runner.classifier.llm.calls == llm_calls  # D-39: a human choice never goes through the LLM
    assert client.get(f"{API}/notes?status=review").json()["rows"] == []


def test_review_keep_and_choose(env):
    client, db, kura, runner = env
    kura.notes = {"a.md": FakeNote("x", "Health", "classifier"), "b.md": FakeNote("y", "Health", "classifier")}
    runner.classifier.llm.rule = lambda u, n: "Technical"
    runner.run("manual")
    login(client)
    classify(client, path="a.md", action="keep")
    classify(client, path="b.md", action="choose", category="Finance")
    assert (kura.notes["a.md"].category, kura.notes["a.md"].class_source) == ("Health", "human")
    assert (kura.notes["b.md"].category, kura.notes["b.md"].class_source) == ("Finance", "human")


def test_review_conflict_is_explained(env):
    client, db, kura, runner = env
    kura.notes = {"a.md": FakeNote("x", "Health", "classifier")}
    runner.classifier.llm.rule = lambda u, n: "Technical"
    runner.run("manual")
    kura.notes["a.md"].content = "edited in Obsidian"
    login(client)
    r = classify(client, path="a.md", action="accept")
    message = r.json()["message"]
    assert r.status_code == 409 and message.startswith("Not applied to a.md. The note was edited")  # the cause
    assert "Run now" in message  # and what to do
    assert kura.notes["a.md"].category == "Health"


def test_unknown_category_refused(env):
    client, db, kura, runner = env
    kura.notes = {"a.md": FakeNote("x", "Health", "classifier")}
    runner.classifier.llm.rule = lambda u, n: "Technical"
    runner.run("manual")
    login(client)
    r = classify(client, path="a.md", action="choose", category="OldPrivate")
    assert r.status_code == 400 and "Unknown note or category" in r.json()["message"] and kura.writes == []
    assert client.get(f"{API}/notes?status=nope").status_code == 400


def test_disagreements_list_human_conflicts(env):
    client, db, kura, runner = env
    kura.notes = {"h.md": FakeNote("my diagnosis", "Technical", "human")}
    runner.run("manual")
    login(client)
    rows = client.get(f"{API}/notes?status=disagreement").json()["rows"]
    assert [(x["path"], x["current"], x["proposed"]) for x in rows] == [("h.md", "Technical", "Health")]


def test_errors_are_listed_with_their_motive(env):
    client, db, kura, runner = env
    kura.notes = {"big.md": FakeNote("x")}
    kura.fail_read["big.md"] = KuraError("invalid_argument", "Note trop volumineuse (> 200000 octets)")
    runner.run("manual")
    login(client)
    rows = client.get(f"{API}/notes?status=error").json()["rows"]
    assert rows[0]["path"] == "big.md" and rows[0]["motives"][0]["code"] == "too_large"


# -- runs -----------------------------------------------------------------------------------------
def test_run_now_starts_a_run(env):
    client, db, kura, runner = env
    kura.notes = {"a.md": FakeNote("docker")}
    login(client)
    r = client.post(f"{API}/runs", json={"kind": "manual"})
    assert r.json()["message"] == f"Run #{r.json()['id']} started."
    wait(runner)
    data = client.get(f"{API}/runs").json()
    assert data["runs"][0]["status"] == "success" and data["counts"] == {"ok": 1}
    assert client.post(f"{API}/runs", json={"kind": "everything"}).status_code == 400


def test_overview_follows_a_run(env):
    client, db, kura, runner = env
    login(client)
    data = client.get(f"{API}/overview").json()
    data.pop("footer")  # its own tests below
    assert data == {"counts": {}, "configured": True, "busy": False, "run": None}


# -- Administration -------------------------------------------------------------------------------
def settings_body(client: TestClient, **over) -> dict:
    """The form as the front sends it: current values, secrets empty (= keep)."""
    values = client.get(f"{API}/settings").json()["values"]
    return {"values": {**values, **over}, "clear": []}


def test_admin_shows_versions_and_hides_secrets(env):
    client, *_ = env
    login(client)
    r = client.get(f"{API}/settings")
    data = r.json()
    assert data["kura"] == {"version": "0.6.0", "cause": None} and data["ollama"]["version"] is None
    assert "kura_secret_token" not in r.text and data["secrets_set"]["kura_token"] is True
    assert {"name": "qwen3.5:9b", "label": "qwen3.5:9b — 9.7B · Q4_K_M · 6.6 GB"} in data["ollama"]["models"]  # U5


# -- footer (skill: footer of web admins) ---------------------------------------------------------
def test_footer_no_version_before_login(env):
    client, *_ = env
    assert "version" not in client.get(f"{API}/session").json()
    assert client.get("/healthz").json() == {"status": "ok"}
    for path in ("/about", "/changelog", "/openapi.json"):
        assert client.get(f"{API}{path}").status_code == 401, path


def test_footer_version_and_commit_written_at_build(env, monkeypatch):
    client, *_ = env
    login(client)
    assert client.get(f"{API}/about").json() == {"version": __version__, "commit": "dev"}
    monkeypatch.setenv("CLASSY_REVISION", "916dbe9")
    assert client.get(f"{API}/about").json()["commit"] == "916dbe9"


def test_footer_last_and_next_run_in_the_user_zone(env):
    """The clock is 31 Dec 23:30 in Paris: the next run on 1 Jan is "tomorrow", not a UTC day."""
    client, _, _, runner = env
    login(client)
    assert client.get(f"{API}/overview").json()["footer"] == {
        "last_run": None,
        "last_check": None,
        "next_run": "tomorrow 03:00",
    }
    runner.run("manual")
    last = client.get(f"{API}/overview").json()["footer"]["last_run"]
    assert (last["status"], last["when"]) == ("success", "today 23:30")


def test_D44_footer_shows_the_last_scheduled_check_even_when_the_run_is_not_kept(env):
    client, db, _, runner = env
    login(client)
    runner.run("scheduled")  # empty vault: nothing done, so no line in the history
    footer = client.get(f"{API}/overview").json()["footer"]
    assert footer["last_run"] is None and footer["last_check"] == "today 23:30"


def test_footer_whats_new_from_the_shipped_changelog(env):
    client, *_ = env
    login(client)
    data = client.get(f"{API}/changelog").json()
    assert data["versions"][0]["version"] == __version__  # the running version has its notes
    assert 1 <= len(data["versions"]) <= 5 and "### " in data["versions"][0]["text"]
    assert data["history_url"].endswith("/CHANGELOG.md")


def test_d26_admin_saves_settings_for_the_next_run(env, saved):
    client, db, *_ = env
    login(client)
    body = settings_body(
        client,
        model="qwen3.5:9b",
        schedules=[{"cron": "30 2 * * *", "enabled": True}, {"cron": "0 13 * * 1-5", "enabled": False},
                   {"cron": "", "enabled": True}],
    )  # fmt: skip
    r = client.put(f"{API}/settings", json=body)
    assert r.status_code == 200 and r.json()["message"].startswith("Settings saved")
    s = SettingsStore(db).get()
    assert (s.model, s.kura_token) == ("qwen3.5:9b", "kura_secret_token")
    assert [(x.cron, x.enabled) for x in s.schedules] == [("30 2 * * *", True), ("0 13 * * 1-5", False)]
    assert saved[-1].enabled_crons == ["30 2 * * *"]  # schedules and logs applied at once
    r = client.put(f"{API}/settings", json=settings_body(client))
    assert r.json() == {"changed": [], "message": "Nothing changed."}


def test_d26_secret_is_kept_when_empty_and_removed_on_request(env):
    client, db, *_ = env
    login(client)
    client.put(f"{API}/settings", json=settings_body(client, kura_token=""))
    assert SettingsStore(db).get().kura_token == "kura_secret_token"
    body = settings_body(client)
    body["clear"] = ["kura_token"]
    client.put(f"{API}/settings", json=body)
    assert SettingsStore(db).get().kura_token == ""


def test_d26_admin_refuses_an_invalid_value_and_saves_nothing(env, saved):
    client, db, *_ = env
    login(client)
    r = client.put(f"{API}/settings", json=settings_body(client, model="qwen3.5:9b", passes="0"))
    assert r.status_code == 400 and r.json() == {"code": "invalid", "message": "Passes per note: 1 to 9"}
    assert SettingsStore(db).get().model == "qwen3.5:4b" and saved == []


def test_d26_not_configured(env):
    client, db, *_ = env
    SettingsStore(db).save(Settings())
    r = client.post(f"{API}/session/login", json={"password": PASSWORD})
    assert r.json() == {"configured": False}  # the front opens Administration
    assert client.get(f"{API}/overview").json()["configured"] is False


def test_admin_explains_why_kura_is_unreachable(env, status):
    client, *_ = env
    login(client)
    status.kura_check = lambda: (None, "token refused (HTTP 401/403): check the Kura token")
    data = client.get(f"{API}/settings").json()
    assert data["kura"] == {"version": None, "cause": "token refused (HTTP 401/403): check the Kura token"}


def test_u8_test_alert_uses_the_form_values_and_saves_nothing(env, status):
    client, db, *_ = env
    sent = []
    status.send_test_alert = sent.append
    login(client)
    r = client.post(f"{API}/settings/test-alert", json=settings_body(client))
    assert r.status_code == 400 and "No Telegram bot set" in r.json()["message"] and sent == []
    body = settings_body(client, telegram_bot_token="b0t", telegram_chat_id="42")
    r = client.post(f"{API}/settings/test-alert", json=body)
    assert "Test alert sent" in r.json()["message"]
    assert (sent[0].telegram_bot_token, sent[0].telegram_chat_id) == ("b0t", "42")
    assert SettingsStore(db).get().telegram_bot_token == ""  # not saved

    def boom(s):
        raise RuntimeError("telegram down")

    status.send_test_alert = boom
    r = client.post(f"{API}/settings/test-alert", json=body)
    assert r.status_code == 502 and "RuntimeError" in r.json()["message"]


def test_u3_every_setting_and_group_has_help_as_plain_text(env):
    """D-33: the API gives the help as written (light markup); the front renders it (formatting: e2e)."""
    from classy.config import FIELDS, GROUPS
    from classy.web.help import HELP

    assert {f.name for f in FIELDS} | {f"group:{g}" for g in GROUPS} == set(HELP)
    client, *_ = env
    login(client)
    data = client.get(f"{API}/settings").json()
    assert all(f["help"] for f in data["fields"]) and all(g["help"] for g in data["groups"])
    sched = next(f["help"] for f in data["fields"] if f["name"] == "schedules")
    assert "- `0 3 * * *` = every day at 03:00" in sched and "<" not in sched  # markup, no HTML


def test_u5_no_model_list_when_ollama_is_silent(env, status):
    client, *_ = env
    status.ollama_models = list
    login(client)
    data = client.get(f"{API}/settings").json()
    assert data["ollama"]["models"] == [] and data["values"]["model"] == "qwen3.5:4b" and data["max_context"] is None


def test_u6_context_above_the_model_maximum_is_refused(env, status):
    client, db, *_ = env
    status.max_context = lambda model: 32768 if model == "qwen3.5:4b" else None
    login(client)
    assert client.get(f"{API}/settings").json()["max_context"] == 32768
    assert client.get(f"{API}/settings/max-context?model=qwen3.5:9b").json()["max_context"] is None
    r = client.put(f"{API}/settings", json=settings_body(client, num_ctx="65536"))
    assert r.status_code == 400 and "at most 32768 for qwen3.5:4b" in r.json()["message"]
    assert SettingsStore(db).get().num_ctx == 16384


# -- Home, front, icons ---------------------------------------------------------------------------
def test_h1_home_gives_raw_figures(env):
    client, db, kura, runner = env
    kura.notes = {"a.md": FakeNote("x", "Health", "classifier"), "b.md": FakeNote("docker")}
    runner.classifier.llm.rule = lambda u, n: "Technical"
    runner.run("manual")
    login(client)
    data = client.get(f"{API}/home").json()
    assert data["total"] == 2 and data["last_run"]["status"] == "success" and data["runs"][0]["done"] == 2
    assert {c["name"]: c["level"] for c in data["categories"]}["Health"] == 4 and data["agreement"]["all"] == 2


def test_front_is_served_as_built_for_every_page(env):
    """D-33: the back serves the built front as is; the theme lives in the front (public/theme.js)."""
    from classy.web import app as webapp

    if webapp.DIST is None:
        pytest.skip("front not built (make web)")
    client, *_ = env
    for path in ("/", "/review", "/admin", "/login"):
        r = client.get(path)
        assert r.status_code == 200 and '<div id="root"></div>' in r.text, path
    client.cookies.set("classy_theme", "dark")  # the former server-side theme cookie changes nothing
    assert client.get("/").text == (webapp.DIST / "index.html").read_text(encoding="utf-8")
    r = client.get("/theme.js")  # runs before the first paint, before login too
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    asset = re.search(r'src="(/assets/[^"]+\.js)"', client.get("/").text).group(1)
    r = client.get(asset)
    assert r.status_code == 200 and "immutable" in r.headers["cache-control"]


def test_icons_are_served_without_login(env):
    client, *_ = env
    for path, kind in (("/images/favicon.ico", "image/"), ("/images/icon.svg", "image/svg"),
                       ("/images/apple-touch-icon.png", "image/png")):  # fmt: skip
        r = client.get(path)
        assert r.status_code == 200 and r.headers["content-type"].startswith(kind), path


def test_openapi_describes_the_api(env):
    client, *_ = env
    login(client)
    paths = client.get(f"{API}/openapi.json").json()["paths"]
    assert {r.path for r in ROUTES if r.path.startswith(API)} - {f"{API}/openapi.json"} <= set(paths)


def test_D39_the_server_keeps_answering_while_kura_writes_a_human_choice(env):
    """The write ran in the event loop: every page froze until Kura answered."""
    client, db, kura, runner = env
    kura.notes = {"a.md": FakeNote("x", "Health", "classifier")}
    runner.classifier.llm.rule = lambda u, n: "Technical"
    runner.run("manual")
    login(client)
    in_loop = []
    write = kura.set_classification

    def spy(*args):
        try:
            asyncio.get_running_loop()
            in_loop.append(True)
        except RuntimeError:
            in_loop.append(False)
        return write(*args)

    kura.set_classification = spy
    assert classify(client, path="a.md", action="accept").status_code == 200
    assert in_loop == [False]


@pytest.mark.parametrize(
    ("code", "cause"),
    [("not_found", "moved, renamed or deleted"), ("forbidden", "read-only folder"), ("rate_limited", "quota"),
     ("unauthorized", "token"), ("invalid_argument", "front matter"), ("brand_new", "code: brand_new")],
)  # fmt: skip
def test_D39_each_refusal_gives_its_cause(env, code, cause):
    client, db, kura, runner = env
    kura.notes = {"a.md": FakeNote("x", "Health", "classifier")}
    runner.classifier.llm.rule = lambda u, n: "Technical"
    runner.run("manual")
    login(client)

    def refuse(*_):
        raise KuraError(code, "refus")

    kura.set_classification = refuse
    r = classify(client, path="a.md", action="accept")
    assert (
        r.status_code == 502 and r.json()["message"].startswith("Not applied to a.md.") and cause in r.json()["message"]
    )
    assert len(client.get(f"{API}/notes?status=review").json()["rows"]) == 1  # still to review
