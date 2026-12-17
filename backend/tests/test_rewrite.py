"""One-section AI rewrite: settings, free start, enforced safety rules, undo, quota weight. Fake OpenAI, no spending."""
from pathlib import Path
from types import SimpleNamespace

from app import config, services
from app.ai.llm import LLM
from tests.conftest import JD, make_user
from tests.test_cost import FakeCompletions

REAL_CV = (Path(__file__).parent / "sample_resume_pattern.txt").read_text(encoding="utf-8")


def setup(client, monkeypatch, mode="good"):
    llm = LLM(); llm.demo = False
    comp = FakeCompletions(); comp.mode = mode
    llm.client = SimpleNamespace(chat=SimpleNamespace(completions=comp))
    monkeypatch.setattr(services, "_llm", llm)
    h, _ = make_user(client, org="Rewrite Co " + mode)
    aid = client.post("/api/analyses", headers=h, json={"job_description": JD, "resume_text": REAL_CV}).json()["id"]
    return h, aid, comp


def test_settings_default_and_save(client):
    h, _ = make_user(client, org="Settings Co")
    assert client.get("/api/me", headers=h).json()["rewrite_sections"] == list(config.REWRITE_SECTIONS)
    r = client.put("/api/me/settings", headers=h, json={"rewrite_sections": ["summary"]})
    assert r.json()["rewrite_sections"] == ["summary"]
    assert client.get("/api/me", headers=h).json()["rewrite_sections"] == ["summary"]
    assert client.put("/api/me/settings", headers=h, json={"rewrite_sections": ["nonsense"]}).status_code == 400
    assert client.put("/api/me/settings", headers=h, json={"rewrite_sections": []}).json()["rewrite_sections"] == []


def test_start_is_free_and_rewrite_only_touches_one_section(client, monkeypatch):
    h, aid, comp = setup(client, monkeypatch)
    runs = lambda: client.get("/api/me", headers=h).json()["tenant"]["runs_used"]  # noqa: E731
    before = runs()
    start = client.post(f"/api/analyses/{aid}/resume/start", headers=h)
    assert start.status_code == 201 and runs() == before          # no AI, no run used
    orig = start.json()["resume"]
    comp.calls.clear()

    r = client.post(f"/api/analyses/{aid}/resume/rewrite", headers=h, json={"section": "summary"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["resume"]["summary"] == "Built end-to-end LLM apps. Sharper summary for this job."
    assert d["resume"]["projects"] == orig["projects"] and d["resume"]["skill_groups"] == orig["skill_groups"]   # nothing else changed
    assert any(c.startswith("Summary:") for c in d["changes"]) and "RAG" in d["keywords_added"]
    sent = comp.calls[0]["user"]
    assert "retrieval pipeline" not in sent                                 # the projects were not sent for a summary rewrite
    assert comp.calls[0]["max"]                                             # output is capped

    u = client.post(f"/api/analyses/{aid}/resume/undo", headers=h).json()
    assert u["resume"]["summary"] == orig["summary"] and u["changes"] == [] and "last_rewrite" not in u
    assert client.post(f"/api/analyses/{aid}/resume/undo", headers=h).status_code == 404


def test_skills_rewrite_cannot_invent_or_drop(client, monkeypatch):
    h, aid, _ = setup(client, monkeypatch)
    orig = client.post(f"/api/analyses/{aid}/resume/start", headers=h).json()["resume"]
    d = client.post(f"/api/analyses/{aid}/resume/rewrite", headers=h, json={"section": "skills"}).json()
    flat_new = sorted(x.lower() for g in d["resume"]["skill_groups"] for x in g["items"])
    flat_old = sorted(x.lower() for g in orig["skill_groups"] for x in g["items"])
    assert flat_new == flat_old and not any("invented" in x.lower() for x in flat_new)
    assert sorted(x.lower() for x in d["resume"]["skills"]) == flat_old


def test_project_rewrite_keeps_names_and_tech_and_rejects_wrong_count(client, monkeypatch):
    h, aid, comp = setup(client, monkeypatch)
    orig = client.post(f"/api/analyses/{aid}/resume/start", headers=h).json()["resume"]
    d = client.post(f"/api/analyses/{aid}/resume/rewrite", headers=h, json={"section": "projects"}).json()
    p0, o0 = d["resume"]["projects"][0], orig["projects"][0]
    assert p0["name"] == o0["name"] and p0["tech"] == o0["tech"]            # the AI tried to rename it: ignored
    assert p0["bullets"] == ["Engineered a worked on retrieval pipeline"]
    comp.mode = "bad"                                                       # now the AI adds a project
    r = client.post(f"/api/analyses/{aid}/resume/rewrite", headers=h, json={"section": "projects"})
    assert r.status_code == 502 and "nothing was changed" in r.json()["detail"]
    assert client.get(f"/api/analyses/{aid}", headers=h).json()["resume"]["resume"]["projects"] == d["resume"]["projects"]


def test_rules_turned_off_missing_empty_and_manual_edit(client, monkeypatch):
    h, aid, _ = setup(client, monkeypatch)
    assert client.post(f"/api/analyses/{aid}/resume/rewrite", headers=h, json={"section": "summary"}).status_code == 404   # not started
    client.post(f"/api/analyses/{aid}/resume/start", headers=h)
    assert client.post(f"/api/analyses/{aid}/resume/rewrite", headers=h, json={"section": "bogus"}).status_code == 400
    assert client.post(f"/api/analyses/{aid}/resume/rewrite", headers=h, json={"section": "experience"}).status_code == 400   # none to rewrite
    client.put("/api/me/settings", headers=h, json={"rewrite_sections": ["skills"]})
    off = client.post(f"/api/analyses/{aid}/resume/rewrite", headers=h, json={"section": "summary"})
    assert off.status_code == 400 and "Settings" in off.json()["detail"]
    client.put("/api/me/settings", headers=h, json={"rewrite_sections": ["summary"]})
    d = client.post(f"/api/analyses/{aid}/resume/rewrite", headers=h, json={"section": "summary"}).json()
    assert "last_rewrite" in d
    edited = client.put(f"/api/analyses/{aid}/resume", headers=h, json=d["resume"]).json()
    assert "last_rewrite" not in edited                                     # a manual edit ends undo


def test_four_rewrites_count_as_one_run(client, monkeypatch):
    h, aid, _ = setup(client, monkeypatch)
    client.post(f"/api/analyses/{aid}/resume/start", headers=h)
    runs = lambda: client.get("/api/me", headers=h).json()["tenant"]["runs_used"]  # noqa: E731
    base = runs()
    for _ in range(4):
        assert client.post(f"/api/analyses/{aid}/resume/rewrite", headers=h, json={"section": "summary"}).status_code == 200
    assert runs() == base + 1


def test_demo_mode_rewrite_is_safe(client):
    h, _ = make_user(client, org="Demo Rewrite")
    aid = client.post("/api/analyses", headers=h, json={"job_description": JD, "resume_text": REAL_CV}).json()["id"]
    orig = client.post(f"/api/analyses/{aid}/resume/start", headers=h).json()["resume"]
    d = client.post(f"/api/analyses/{aid}/resume/rewrite", headers=h, json={"section": "summary"}).json()
    assert d["resume"]["summary"] == orig["summary"] and "Demo mode" in d["changes"][0]


# ---------- writing patterns ----------
def test_patterns_are_saved_validated_and_kept_when_ticks_change(client):
    h, _ = make_user(client, org="Pattern Co")
    me = client.get("/api/me", headers=h).json()
    assert me["patterns"] == {k: "" for k in config.PATTERN_KEYS}
    r = client.put("/api/me/settings", headers=h, json={"patterns": {"summary": "Role | skills | goal", "use_words": "end-to-end"}})
    assert r.status_code == 200 and r.json()["patterns"]["summary"] == "Role | skills | goal" and r.json()["patterns"]["projects"] == ""
    client.put("/api/me/settings", headers=h, json={"rewrite_sections": ["summary"]})          # a different card saves: patterns survive
    assert client.get("/api/me", headers=h).json()["patterns"]["use_words"] == "end-to-end"
    assert client.put("/api/me/settings", headers=h, json={"patterns": {"hack": "x"}}).status_code == 400
    assert client.put("/api/me/settings", headers=h, json={"patterns": {"summary": "x" * 1001}}).status_code == 400


def test_patterns_reach_the_prompt_and_are_checked_after(client, monkeypatch):
    h, aid, comp = setup(client, monkeypatch)
    client.post(f"/api/analyses/{aid}/resume/start", headers=h)
    client.put("/api/me/settings", headers=h, json={"patterns": {
        "summary": "Role | main skills | aim", "projects": "Action verb + what + tech + result",
        "use_words": "end-to-end, production-ready", "avoid_words": "worked on"}})
    comp.calls.clear()
    d = client.post(f"/api/analyses/{aid}/resume/rewrite", headers=h, json={"section": "summary"}).json()
    system = comp.calls[0]["system"]
    assert "Role | main skills | aim" in system and "end-to-end" in system and "worked on" in system
    assert "Action verb + what + tech + result" not in system                  # another section's pattern is not sent
    assert any("uses your words: end-to-end" in n for n in d["pattern_notes"])       # the report says which words made it in
    assert not any("avoid" in n for n in d["pattern_notes"])
    d = client.post(f"/api/analyses/{aid}/resume/rewrite", headers=h, json={"section": "projects"}).json()
    assert any("still contains words you wanted to avoid: worked on" in n for n in d["pattern_notes"])   # the fake AI used one
    assert any(n.startswith("Summary:") for n in d["pattern_notes"])             # the earlier summary note is kept
    u = client.post(f"/api/analyses/{aid}/resume/undo", headers=h).json()
    assert not any(n.startswith("Projects:") for n in u["pattern_notes"])


def test_generate_follows_ticks_and_patterns(client, monkeypatch):
    h, aid, comp = setup(client, monkeypatch)
    orig = client.post(f"/api/analyses/{aid}/resume/start", headers=h).json()["resume"]
    assert client.delete(f"/api/analyses/{aid}", headers=h).status_code == 204
    aid = client.post("/api/analyses", headers=h, json={"job_description": JD, "resume_text": REAL_CV}).json()["id"]
    client.put("/api/me/settings", headers=h, json={"rewrite_sections": ["summary", "projects"],
                                                    "patterns": {"summary": "Role | skills | aim"}})
    comp.calls.clear()
    d = client.post(f"/api/analyses/{aid}/resume", headers=h).json()
    assert sorted(c["schema"] for c in comp.calls) == ["ProjectsRewrite", "SummaryRewrite"]      # only the ticked sections were sent
    r = d["resume"]
    assert r["summary"].startswith("Built end-to-end") and r["projects"][0]["bullets"] == ["Engineered a worked on retrieval pipeline"]
    assert r["projects"][0]["name"] == orig["projects"][0]["name"]                              # names stay
    assert r["skill_groups"] == orig["skill_groups"] and r["education"] == orig["education"]    # unticked / untouched sections identical
    assert any(c.startswith("Summary:") for c in d["changes"]) and any(c.startswith("Projects:") for c in d["changes"])
    # an unusable answer for one section keeps the original text for that section only
    comp.mode = "bad"
    d2 = client.post(f"/api/analyses/{aid}/resume", headers=h).json()
    assert d2["resume"]["projects"] == orig["projects"] and d2["resume"]["summary"].startswith("Built end-to-end")
    assert any("not usable" in n for n in d2["pattern_notes"])
    # nothing ticked: clear message, no AI call
    client.put("/api/me/settings", headers=h, json={"rewrite_sections": []})
    comp.calls.clear()
    r = client.post(f"/api/analyses/{aid}/resume", headers=h)
    assert r.status_code == 400 and "Settings" in r.json()["detail"] and not comp.calls
