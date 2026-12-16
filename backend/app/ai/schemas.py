"""Pydantic models. These double as OpenAI Structured Output schemas,
so every field is required (no defaults / constraints) to stay strict-mode friendly.
Older stored data may lack newer fields: always pass stored profiles through normalize_profile()."""
from typing import Literal

from pydantic import BaseModel


# ---------- Job description extraction ----------
class JDSkill(BaseModel):
    name: str
    category: Literal[
        "language", "framework", "tool", "cloud", "database",
        "concept", "soft_skill", "domain", "other",
    ]
    requirement: Literal["required", "preferred"]
    mentions: int  # how many times the skill (or a synonym) appears in the posting
    evidence: str  # short phrase copied from the posting


class JDExtraction(BaseModel):
    job_title: str
    company: str
    seniority: str
    skills: list[JDSkill]


# ---------- Resume ----------
class ExperienceItem(BaseModel):
    title: str
    company: str
    dates: str
    bullets: list[str]


class ProjectItem(BaseModel):
    name: str
    tech: str          # the "Tech: ..." line under a project title, without the "Tech:" prefix
    bullets: list[str]


class EducationItem(BaseModel):
    degree: str
    school: str        # include grade/CGPA text here, e.g. "College name, City | CGPA: 75%"
    dates: str


class SkillGroup(BaseModel):
    label: str         # e.g. "Technical Skills", "Tools & Technologies"
    items: list[str]


class ResumeProfile(BaseModel):
    name: str
    headline: str      # the line under the name, e.g. "AI Engineer | Python & LLM Application Developer"
    email: str
    phone: str
    location: str
    links: list[str]
    summary: str
    skills: list[str]            # flat list of every skill (used for matching); rebuilt from skill_groups when present
    skill_groups: list[SkillGroup]
    experience: list[ExperienceItem]
    projects: list[ProjectItem]
    education: list[EducationItem]
    certifications: list[str]


def normalize_profile(d: dict) -> dict:
    """Fill fields missing from older stored data and keep `skills` in sync with `skill_groups`."""
    d = dict(d)
    d.setdefault("headline", "")
    d["skill_groups"] = [g for g in (d.get("skill_groups") or []) if g.get("items")]
    d["projects"] = [{"tech": "", **p} for p in d.get("projects", [])]
    if d["skill_groups"]:
        seen, flat = set(), []
        for g in d["skill_groups"]:
            for s in g["items"]:
                if s.lower() not in seen:
                    seen.add(s.lower())
                    flat.append(s)
        d["skills"] = flat
    return d


# ---------- Learning plan ----------
class LearningItem(BaseModel):
    skill: str
    why_it_matters: str
    what_to_learn: list[str]
    time_estimate: str
    practice_project: str


class LearningPlan(BaseModel):
    summary: str
    items: list[LearningItem]


# ---------- Tailored resume ----------
class TailoredResume(BaseModel):
    resume: ResumeProfile
    changes: list[str]
    keywords_added: list[str]
    warnings: list[str]


# ---------- One-section rewrites ----------
class SummaryRewrite(BaseModel):
    summary: str
    changes: list[str]
    keywords_added: list[str]


class SkillsRewrite(BaseModel):
    skill_groups: list[SkillGroup]
    changes: list[str]
    keywords_added: list[str]


class ProjectsRewrite(BaseModel):
    projects: list[ProjectItem]
    changes: list[str]
    keywords_added: list[str]


class ExperienceRewrite(BaseModel):
    experience: list[ExperienceItem]
    changes: list[str]
    keywords_added: list[str]


REWRITE_SCHEMAS = {"summary": SummaryRewrite, "skills": SkillsRewrite, "projects": ProjectsRewrite, "experience": ExperienceRewrite}
