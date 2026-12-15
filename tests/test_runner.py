"""Full runs against a fake Kura and a scripted LLM (spec "Cycle d'un run", D-06, D-07, D-12, D-13)."""

from __future__ import annotations

import pytest

from classy.classifier import Classifier
from classy.db import Database
from classy.kura import KuraError
from classy.runner import RunBusy, Runner
from tests.conftest import CATS
from tests.fakes import FakeKura, FakeNote, ListAlerter, ScriptedLlm, keyword_rule, now


@pytest.fixture
def env():
    db = Database(":memory:")
    kura = FakeKura(CATS)
    llm = ScriptedLlm(keyword_rule)
    alerts = ListAlerter()
    runner = Runner(db, kura, Classifier(llm, "fake:1b", passes=3, num_ctx=4096, seed=1), alerts, 0.67, "", now)
    return db, kura, llm, alerts, runner


def test_run_classifies_new_notes_and_writes(env):
    db, kura, llm, alerts, runner = env
    kura.notes = {"a.md": FakeNote("my family dinner"), "b.md": FakeNote("docker compose")}
    res = runner.run("manual")
    assert res.status == "success" and res.stats["written"] == 2
    assert kura.notes["a.md"].category == "Personal" and kura.notes["a.md"].class_source == "classifier"
    assert db.get_note("b.md").status == "ok" and db.get_note("b.md").confidence == 1.0
    assert llm.calls == 6  # 2 notes × 3 passes
    assert alerts.messages == []  # nothing to review


def test_second_run_without_change_calls_no_llm(env):
    db, kura, llm, _, runner = env
    kura.notes = {"a.md": FakeNote("docker")}
    runner.run("manual")
    llm.calls = 0
    res = runner.run("scheduled")
    assert llm.calls == 0 and res.stats["unchanged"] == 1 and res.stats["to_classify"] == 0


def test_rename_moves_row_without_llm(env):
    db, kura, llm, _, runner = env
    kura.notes = {"old/a.md": FakeNote("docker")}
    runner.run("manual")
    kura.notes = {"new/a.md": kura.notes.pop("old/a.md")}
    llm.calls = 0
    res = runner.run("manual")
    assert llm.calls == 0 and res.stats["renamed"] == 1
    assert db.get_note("old/a.md") is None and db.get_note("new/a.md").kura_category == "Technical"


def test_vanished_note_is_purged(env):
    db, kura, _, _, runner = env
    kura.notes = {"a.md": FakeNote("docker")}
    runner.run("manual")
    kura.notes = {}
    assert runner.run("manual").stats["purged"] == 1 and db.get_note("a.md") is None


def test_edited_note_is_reclassified(env):
    db, kura, llm, _, runner = env
    kura.notes = {"a.md": FakeNote("docker")}
    runner.run("manual")
    kura.notes["a.md"].content = "my diagnosis"
    runner.run("manual")
    assert kura.notes["a.md"].category == "Health"  # M3: more sensitive, written


def test_M1_human_note_never_written_disagreement_alerted_once(env):
    db, kura, _, alerts, runner = env
    kura.notes = {"h.md": FakeNote("my diagnosis", "Technical", "human")}
    runner.run("manual")
    assert kura.writes == [] and db.get_note("h.md").status == "disagreement"
    assert len(alerts.messages) == 1 and "h.md" in alerts.messages[0] and "Disagreements: 1" in alerts.messages[0]
    runner.run("manual")  # unchanged: not reclassified, not alerted again
    assert len(alerts.messages) == 1


def test_M2_low_confidence_writes_fallback_most_sensitive(env):
    db, kura, llm, alerts, runner = env
    llm.rule = lambda u, n: ["Technical", "Personal", "Finance"][n % 3]
    kura.notes = {"a.md": FakeNote("anything")}
    runner.run("manual")
    assert kura.notes["a.md"].category == "Health"  # fallback = most sensitive
    assert kura.writes[0]["confidence"] == 0.0  # D-09
    row = db.get_note("a.md")
    assert row.status == "review" and row.proposed == "Finance"  # tie → most sensitive, Finance < Security alpha
    assert "To review: 1" in alerts.messages[0]


def test_configured_fallback_must_be_active(env):
    db, kura, llm, alerts, runner = env
    runner.fallback_category = "OldPrivate"
    kura.notes = {"a.md": FakeNote("x")}
    res = runner.run("manual")
    assert res.status == "failed" and "not an active" in res.error
    assert "FAILED" in alerts.messages[0]


def test_hash_changed_between_read_and_write_is_error_then_retried(env):
    db, kura, llm, _, runner = env
    kura.notes = {"a.md": FakeNote("docker")}
    kura.change_before_write = {"a.md"}
    runner.run("manual")
    row = db.get_note("a.md")
    assert row.status == "error" and row.action == "error:write:conflict"
    kura.change_before_write = set()
    runner.run("manual")
    assert db.get_note("a.md").status == "ok" and kura.notes["a.md"].category == "Technical"


def test_too_large_note_is_error_with_motive(env):
    db, kura, llm, _, runner = env
    kura.notes = {"big.md": FakeNote("x")}
    kura.fail_read["big.md"] = KuraError(
        "invalid_argument", "Note trop volumineuse (> 200000 octets) : lire par section."
    )
    runner.run("manual")
    row = db.get_note("big.md")
    assert row.status == "error" and row.motives == ("too_large",) and llm.calls == 0


def test_D13_quota_stops_run_incomplete_and_resumes(env):
    db, kura, llm, alerts, runner = env
    kura.notes = {"a.md": FakeNote("docker"), "b.md": FakeNote("family")}
    kura.fail_read["b.md"] = KuraError("rate_limited", "quota", 3600)
    res = runner.run("manual")
    assert res.status == "incomplete" and db.get_note("a.md").status == "ok" and db.get_note("b.md") is None
    del kura.fail_read["b.md"]
    llm.calls = 0
    res = runner.run("manual")  # D-06: resumes with what is left
    assert res.status == "success" and res.stats["to_classify"] == 1 and llm.calls == 3


def test_invalid_llm_answer_is_note_error_run_continues(env):
    db, kura, llm, _, runner = env
    llm.raw = '{"category": "Nope", "reason": "", "mixed": false}'
    kura.notes = {"a.md": FakeNote("docker")}
    res = runner.run("manual")
    assert res.status == "success" and db.get_note("a.md").status == "error"
    assert llm.calls == 2  # one retry


def test_reclassify_all_reclassifies_unchanged(env):
    db, kura, llm, _, runner = env
    kura.notes = {"a.md": FakeNote("docker")}
    runner.run("manual")
    llm.calls = 0
    runner.run("reclassify_all")
    assert llm.calls == 3


def test_one_run_at_a_time(env):
    db, kura, llm, _, runner = env
    runner._lock.acquire()
    with pytest.raises(RunBusy):
        runner.run("manual")
    with pytest.raises(RunBusy):
        runner.start("manual")
    runner._lock.release()


def test_background_start_runs_and_releases_lock(env):
    db, kura, llm, _, runner = env
    kura.notes = {"a.md": FakeNote("docker")}
    run_id = runner.start("manual")
    for _ in range(200):
        if not runner.busy:
            break
        import time

        time.sleep(0.01)
    assert db.runs()[0].id == run_id and db.runs()[0].status == "success"


def test_D06_running_run_left_by_a_stop_becomes_interrupted():
    db = Database(":memory:")
    db.start_run("manual", "2026-12-31T23:00:00+01:00")
    assert db.interrupt_running("2026-12-31T23:59:00+01:00") == 1
    assert db.runs()[0].status == "interrupted"


def test_human_classify_sets_source_human_and_ok(env):
    db, kura, llm, _, runner = env
    kura.notes = {"a.md": FakeNote("my diagnosis", "Technical", "human")}
    runner.run("manual")
    runner.human_classify("a.md", "health")
    assert kura.writes[-1] == {"path": "a.md", "category": "Health", "confidence": 1.0, "source": "human"}
    row = db.get_note("a.md")
    assert row.status == "ok" and row.class_source == "human" and row.kura_category == "Health"
    llm.calls = 0
    runner.run("manual")  # category changed in Kura by us: row is in sync, no reclassification
    assert llm.calls == 0


def test_human_classify_conflict_raises(env):
    db, kura, llm, _, runner = env
    kura.notes = {"a.md": FakeNote("docker", "Health", "classifier")}
    runner.run("manual")
    kura.notes["a.md"].content = "changed"
    with pytest.raises(KuraError) as e:
        runner.human_classify("a.md", "Technical")
    assert e.value.code == "conflict"


def test_D24_passes_of_a_note_send_the_same_prompt_and_catalog_order(env):
    db, kura, llm, _, runner = env
    users = []
    llm.rule = lambda u, n: (users.append(u), "Technical")[1]
    kura.notes = {"a.md": FakeNote("docker"), "b.md": FakeNote("compose")}
    runner.run("manual")
    assert len(set(llm.systems)) == 1  # same system prompt for every note and pass: cacheable prefix
    names = [c.name for c in CATS if not c.replaced_by]
    pos = [llm.systems[0].index(f"- name: {n}\n") for n in names]
    assert pos == sorted(pos)  # catalog order
    assert users[0] == users[1] == users[2] and users[3] == users[4] == users[5]  # same marker per note
    assert users[0] != users[3]  # a new marker for each note
    assert llm.systems[0].index("Rules:") < llm.systems[0].index("Categories")  # rules, then categories


def test_D24_shuffle_option_changes_order_between_passes():
    from classy.classifier import Classifier
    from classy.domain.categories import Catalog

    llm = ScriptedLlm(keyword_rule)
    clf = Classifier(llm, "fake", 5, 8192, seed=1, shuffle=True)
    clf.classify("a.md", "docker", Catalog(CATS))
    assert len(set(llm.systems)) > 1


def test_kura_metadata_keys_never_reach_the_llm(env):
    db, kura, llm, _, runner = env
    seen = []
    llm.rule = lambda u, n: (seen.append(u), "Technical")[1]
    kura.notes = {"a.md": FakeNote("body", frontmatter={"title": "T", "kura_category": "Health"})}
    runner.run("manual")
    assert "title" in seen[0] and "kura_category" not in seen[0]


def test_one_run_at_a_time_across_processes(env, tmp_path):
    db, kura, llm, _, runner = env
    db.start_run("manual", "2026-12-31T23:00:00+01:00")  # another process is running
    with pytest.raises(RunBusy):
        runner.run("manual")
    assert not runner.busy  # the thread lock was released


# -- D-26: settings from Administration apply at the next run ----------------------------------
def test_d26_settings_apply_at_the_next_run_and_are_recorded():
    from classy.config import Settings
    from classy.runner import RunConfig

    db = Database(":memory:")
    kura = FakeKura(CATS, {"a.md": FakeNote("docker")})
    current = {"s": Settings(model="model-a", passes=1)}

    def configure() -> RunConfig:
        s = current["s"]
        clf = Classifier(ScriptedLlm(keyword_rule), s.model, s.passes, s.num_ctx, seed=1)
        return RunConfig(kura, clf, ListAlerter(), s.threshold, "", "", s.run_snapshot())

    runner = Runner(db, kura, Classifier(ScriptedLlm(keyword_rule), "boot", 1, 4096), ListAlerter(), 0.67, "", now,
                    configure=configure)  # fmt: skip
    runner.run("manual")
    current["s"] = Settings(model="model-b", passes=3)
    runner.run("reclassify_all")
    first, second = reversed(db.runs())
    assert (first.config["model"], second.config["model"], second.config["passes"]) == ("model-a", "model-b", 3)
    assert db.get_note("a.md").model == "model-b" and "kura_token" not in second.config


def test_d26_no_run_while_not_configured():
    from classy.runner import NotConfigured

    def configure():
        raise NotConfigured

    db = Database(":memory:")
    runner = Runner(db, FakeKura(CATS), Classifier(ScriptedLlm(keyword_rule), "f", 1, 4096), ListAlerter(), 0.67,
                    "", now, configure=configure)  # fmt: skip
    with pytest.raises(NotConfigured):
        runner.run("manual")
    assert db.runs() == [] and not runner.busy  # the lock is released


# -- R1-R3: resilience ------------------------------------------------------------------------
def test_R1_timeout_on_one_note_is_a_note_error_and_the_run_goes_on(env):
    from classy.llm import LlmTimeout

    db, kura, llm, alerts, runner = env

    def rule(user, n):
        if "huge" in user:
            raise LlmTimeout("ollama: no answer within 300 s (ReadTimeout)")
        return keyword_rule(user, n)

    llm.rule = rule
    kura.notes = {"a.md": FakeNote("docker"), "b.md": FakeNote("huge note"), "c.md": FakeNote("my family")}
    res = runner.run("manual")
    assert res.status == "success" and res.stats["errors"] == 1 and res.stats["written"] == 2
    row = db.get_note("b.md")
    assert row.status == "error" and row.motives == ("timeout",) and row.action == "error:llm:timeout"
    assert llm.calls == 7  # 3 for a, 3 for c, 1 for b: stopped at its first pass, no retry


def test_R3_ollama_down_stops_the_run_as_incomplete(env):
    db, kura, llm, alerts, runner = env
    llm.unavailable = True
    kura.notes = {"a.md": FakeNote("docker")}
    res = runner.run("manual")
    assert res.status == "incomplete" and "Ollama unreachable" in res.error and "next run" in res.error
    assert db.get_note("a.md") is None and "INCOMPLETE" in alerts.messages[0]


# -- D-38: a note whose classification does not change is never written ------------------------
def test_D38_note_classified_since_the_index_was_read_is_not_written_again(env):
    db, kura, llm, _, runner = env

    def rule(user, n):  # while a.md is being classified, b.md gets the category Classy is about to propose
        kura.notes["b.md"].category, kura.notes["b.md"].class_source = "Personal", "classifier"
        return keyword_rule(user, n)

    llm.rule = rule
    kura.notes = {"a.md": FakeNote("docker"), "b.md": FakeNote("my family")}
    res = runner.run("manual")
    assert [w["path"] for w in kura.writes] == ["a.md"] and res.stats["written"] == 1
    row = db.get_note("b.md")
    assert (row.status, row.action, row.kura_category, row.class_source) == ("ok", "kept", "Personal", "classifier")
    assert runner.run("manual").stats["to_classify"] == 0  # the local base is in sync


def test_D38_human_choice_made_since_the_index_was_read_follows_M1(env):
    db, kura, llm, _, runner = env

    def rule(user, n):
        kura.notes["b.md"].category, kura.notes["b.md"].class_source = "Technical", "human"
        return keyword_rule(user, n)

    llm.rule = rule
    kura.notes = {"a.md": FakeNote("docker"), "b.md": FakeNote("my family")}
    runner.run("manual")
    assert [c for c in kura.calls if c == ("set_classification", "b.md")] == []  # not even tried
    assert db.get_note("b.md").status == "disagreement"


def test_D38_reclassify_all_with_the_same_answers_writes_nothing(env):
    db, kura, llm, _, runner = env
    kura.notes = {
        "new.md": FakeNote("docker"),
        "same.md": FakeNote("my family", "personal", "classifier"),  # case differs from the catalog
        "replaced.md": FakeNote("my family", "OldPrivate", "classifier"),
        "lower.md": FakeNote("docker", "Health", "classifier"),
        "human.md": FakeNote("docker", "Health", "human"),
    }
    runner.run("manual")
    assert sorted(w["path"] for w in kura.writes) == ["new.md", "replaced.md"]  # the only real changes
    kura.writes.clear()
    runner.run("reclassify_all")
    runner.run("reclassify_all")
    assert kura.writes == []


def test_D38_keeping_a_human_category_settles_the_disagreement_without_writing(env):
    db, kura, _, _, runner = env
    kura.notes = {"a.md": FakeNote("my diagnosis", "Technical", "human")}
    runner.run("manual")
    runner.human_classify("a.md", "Technical")
    assert kura.writes == [] and db.get_note("a.md").status == "ok"


def test_D38_keeping_a_category_set_by_classy_is_written_as_human(env):
    db, kura, _, _, runner = env
    kura.notes = {"a.md": FakeNote("docker", "Health", "classifier")}
    runner.run("manual")
    runner.human_classify("a.md", "Health")  # the source changes: the choice must be protected in Kura
    assert [w["source"] for w in kura.writes] == ["human"]


def test_D38_keep_is_written_when_kura_no_longer_holds_that_category(env):
    db, kura, _, _, runner = env
    kura.notes = {"a.md": FakeNote("my diagnosis", "Technical", "human")}
    runner.run("manual")
    kura.notes["a.md"].category = "Finance"  # changed in Kura since the last run
    runner.human_classify("a.md", "Technical")
    assert kura.notes["a.md"].category == "Technical"


def test_D38_keep_on_a_changed_note_is_still_a_conflict(env):
    db, kura, _, _, runner = env
    kura.notes = {"a.md": FakeNote("my diagnosis", "Technical", "human")}
    runner.run("manual")
    kura.notes["a.md"].content = "changed"
    with pytest.raises(KuraError) as e:
        runner.human_classify("a.md", "Technical")
    assert e.value.code == "conflict"


def test_D38_keep_on_a_human_note_too_large_to_read_writes_nothing(env):
    db, kura, _, _, runner = env
    kura.notes = {"big.md": FakeNote("x", "Health", "human")}
    kura.fail_read["big.md"] = KuraError("too_large", "too large")
    runner.run("manual")
    runner.human_classify("big.md", "Health")
    assert kura.writes == [] and db.get_note("big.md").status == "ok"
