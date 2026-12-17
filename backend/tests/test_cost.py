"""Cost controls: answer cache, input limits and output caps. Uses a fake OpenAI client, so no key and no spending."""
import json
from types import SimpleNamespace

from sqlalchemy import func, select

from app import services
from app.ai import demo, schemas as S
from app.ai.llm import LLM, OUT_PLAN
from app.db import SessionLocal
from app.models import AICache
from tests.conftest import CV, JD, make_user


class FakeCompletions:
    """Stands in for client.chat.completions. mode="bad" makes section rewrites misbehave (extra project)."""
    mode = "good"

    def __init__(self):
        self.calls = []

    def parse(self, model, messages, response_format, max_completion_tokens=None):
        text = messages[1]["content"]
        self.calls.append({"model": model, "system": messages[0]["content"], "user": text, "schema": response_format.__name__,
                           "max": max_completion_tokens})
        if response_format is S.JDExtraction:
            parsed = demo.extract_jd(text)
        elif response_format is S.ResumeProfile:
            parsed = demo.parse_resume(text)
        elif response_format is S.LearningPlan:
            parsed = S.LearningPlan(summary="start here", items=[])
        else:
            sec = json.loads(text)["section_to_rewrite"]
            if response_format is S.SummaryRewrite:
                parsed = S.SummaryRewrite(summary="Built end-to-end LLM apps. Sharper summary for this job.", changes=["Reworded"], keywords_added=["RAG"])
            elif response_format is S.SkillsRewrite:
                groups = sec["skill_groups"]
                items = ["Kubernetes (invented)"] + list(reversed(groups[0]["items"]))[:-1]     # invents one, drops one
                parsed = S.SkillsRewrite(skill_groups=[S.SkillGroup(label=groups[0]["label"], items=items)], changes=["Reordered"], keywords_added=[])
            elif response_format is S.ProjectsRewrite:
                if self.mode == "bad":
                    prj = [S.ProjectItem(**x) for x in sec["projects"]] + [S.ProjectItem(name="Invented", tech="", bullets=["x"])]
                else:
                    prj = [S.ProjectItem(name="CHANGED NAME", tech="Invented tech", bullets=["Engineered a worked on retrieval pipeline"])
                           for _ in sec["projects"]]
                parsed = S.ProjectsRewrite(projects=prj, changes=["Stronger verbs"], keywords_added=[])
            else:
                parsed = S.ExperienceRewrite(experience=[], changes=[], keywords_added=[])
        usage = SimpleNamespace(prompt_tokens=100, completion_tokens=50)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=parsed, refusal=None))], usage=usage)


def fake_llm(monkeypatch):
    llm = LLM()
    llm.demo = False
    comp = FakeCompletions()
    llm.client = SimpleNamespace(chat=SimpleNamespace(completions=comp))
    monkeypatch.setattr(services, "_llm", llm)
    return comp


def test_same_input_is_answered_from_cache(client, monkeypatch):
    comp = fake_llm(monkeypatch)
    h, _ = make_user(client, org="Cache Co")
    body = {"job_description": JD, "resume_text": CV}
    first = client.post("/api/analyses", headers=h, json=body)
    assert first.status_code == 201, first.text
    assert len(comp.calls) == 3 and first.json()["result"]["cache_hits"] == 0      # jd + resume + learning plan

    second = client.post("/api/analyses", headers=h, json=body)
    assert second.status_code == 201
    assert len(comp.calls) == 3                                                    # nothing new was paid for
    assert second.json()["result"]["cache_hits"] == 3
    assert second.json()["result"]["score"] == first.json()["result"]["score"]

    # another user with the same text does not share the cache (resume content is personal)
    h2, _ = make_user(client, org="Other Co")
    client.post("/api/analyses", headers=h2, json=body)
    assert len(comp.calls) == 6


def test_resume_is_not_reparsed_for_a_new_job(client, monkeypatch):
    comp = fake_llm(monkeypatch)
    h, _ = make_user(client, org="Reparse Co")
    client.post("/api/analyses", headers=h, json={"job_description": JD, "resume_text": CV})
    comp.calls.clear()
    other_jd = JD.replace("AI Engineer - Acme Labs", "ML Engineer - Beta Corp")
    client.post("/api/analyses", headers=h, json={"job_description": other_jd, "resume_text": CV})
    assert [c["schema"] for c in comp.calls].count("ResumeProfile") == 0          # resume came from the cache


def test_generate_is_never_cached_and_outputs_are_capped(client, monkeypatch):
    comp = fake_llm(monkeypatch)
    h, _ = make_user(client, org="Tailor Co")
    client.put("/api/me/settings", headers=h, json={"rewrite_sections": ["skills"]})
    aid = client.post("/api/analyses", headers=h, json={"job_description": JD, "resume_text": CV}).json()["id"]
    assert all(c["max"] for c in comp.calls)                                       # every call has an output cap
    assert [c for c in comp.calls if c["schema"] == "LearningPlan"][0]["max"] == OUT_PLAN
    comp.calls.clear()
    assert client.post(f"/api/analyses/{aid}/resume", headers=h).status_code == 201
    assert client.post(f"/api/analyses/{aid}/resume", headers=h).status_code == 201
    assert [c["schema"] for c in comp.calls] == ["SkillsRewrite", "SkillsRewrite"]   # "generate again" is a fresh attempt, only the ticked section


def test_long_text_is_trimmed_before_sending(client, monkeypatch):
    comp = fake_llm(monkeypatch)
    h, _ = make_user(client, org="Long Co")
    client.post("/api/analyses", headers=h, json={"job_description": JD + "filler words " * 2000, "resume_text": CV})
    jd_call = [c for c in comp.calls if c["schema"] == "JDExtraction"][0]
    assert len(jd_call["user"]) <= 6000 + 50


def test_cache_is_removed_with_the_account(client, monkeypatch):
    fake_llm(monkeypatch)
    h, _ = make_user(client, org="Gone Co")
    client.post("/api/analyses", headers=h, json={"job_description": JD, "resume_text": CV})
    uid = client.get("/api/me", headers=h).json()["id"]
    count = lambda: SessionLocal().scalar(select(func.count(AICache.id)).where(AICache.user_id == uid))  # noqa: E731
    assert count() == 3
    assert client.delete("/api/me", headers=h).status_code == 204
    assert count() == 0
