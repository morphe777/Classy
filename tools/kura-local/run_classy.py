"""Classy (real code) against a local Kura 0.6 on a fixture vault, scripted LLM. Prints metadata only."""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.fakes import ListAlerter, ScriptedLlm, now

from classy.classifier import Classifier
from classy.db import Database
from classy.kura import KuraClient, KuraError
from classy.runner import Runner

W = Path(sys.argv[1])
kura = KuraClient("http://127.0.0.1:8443/mcp", (W / "token").read_text())
print("kura", kura.initialize())


def rule(user, n):
    u = user.lower()
    if "santé" in u or "health" in u or "médecin" in u:
        return "Health"
    if "finance" in u or "banque" in u:
        return "Personal"
    return "Technical"


llm = ScriptedLlm(rule)
db = Database(Path(tempfile.mkdtemp()) / "c.db")
alerts = ListAlerter()
r = Runner(db, kura, Classifier(llm, "fake", 3, 8192, seed=1), alerts, 0.66, "", now)
cats = kura.list_categories()
print("categories", [(c.name, c.level, c.replaced_by) for c in cats])
res = r.run("manual")
print("run1", res.status, res.stats, res.error)
print("status counts", db.status_counts())
for row in db.notes_by_status("ok", "review", "disagreement", "error"):
    print(
        f"  {row.status:12} {row.rule or '':5} {row.action:28} cur={row.kura_category} src={row.class_source} prop={row.proposed} {row.motives}"
    )
idx = {i.path: i for i in kura.list_index()}
written = [p for p in idx if idx[p].class_source == "classifier"]
print("kura notes with source=classifier:", len(written))
llm.calls = 0
res2 = r.run("manual")
print("run2", res2.status, {k: res2.stats.get(k) for k in ("to_classify", "unchanged", "done")}, "llm calls", llm.calls)
# human classification then a classifier write must be refused by Kura
p = written[0]
r.human_classify(p, "Health")
try:
    kura.set_classification(p, "Technical", 1.0, "classifier", idx[p].hash)
    print("ERROR: classifier overwrote human")
except KuraError as e:
    print("human protected:", e.code)
# stale hash refused
try:
    kura.set_classification(written[1], "Health", 1.0, "classifier", "0" * 64)
except KuraError as e:
    print("stale hash:", e.code)
res3 = r.run("manual")
print("run3", res3.status, {k: res3.stats.get(k) for k in ("to_classify", "done")}, "llm", llm.calls)
print("alerts:", len(alerts.messages))
