"""Pydantic models. These double as OpenAI Structured Output schemas,
so every field is required (no defaults / constraints) to stay strict-mode friendly."""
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
    bullets: list[str]


class EducationItem(BaseModel):
    degree: str
    school: str
    dates: str


class ResumeProfile(BaseModel):
    name: str
    email: str
    phone: str
    location: str
    links: list[str]
    summary: str
    skills: list[str]
    experience: list[ExperienceItem]
    projects: list[ProjectItem]
    education: list[EducationItem]
    certifications: list[str]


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
