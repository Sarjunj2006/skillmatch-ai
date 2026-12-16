"""All LLM calls live here. Uses OpenAI Structured Outputs so responses always match the schemas.

Two model tiers (override in .env):
  MODEL_FAST  - cheap extraction (job description + resume parsing)
  MODEL_SMART - reasoning / writing (learning plan + tailored resume)
"""
import json
import logging
import os
import threading
from dataclasses import dataclass, field

from . import cache, demo
from . import schemas as S

log = logging.getLogger("skillmatch")

# USD per 1M tokens (input, output). Verify at https://developers.openai.com/api/docs/pricing
PRICES = {
    "gpt-6-luna": (0.10, 0.50),
    "gpt-6.1-terra": (1.00, 5.00),
    "gpt-6.2-sol": (2.00, 10.00),
    "gpt-6.2-astra": (8.00, 40.00),
    "gpt-5.4-nano": (0.20, 1.25),
    "gpt-5.4-mini": (0.75, 4.50),
}

# Cost guards. Everything can be changed in Render > Environment without touching code.
DEFAULT_MAX_JD_CHARS = 6000       # job description text sent to the AI
DEFAULT_MAX_RESUME_CHARS = 8000   # resume text sent to the AI
# Upper limits on the AI's answer length (generous: they only stop a runaway answer, they do not shorten normal ones)
OUT_JD, OUT_RESUME, OUT_PLAN, OUT_TAILOR, OUT_SECTION = 4000, 6000, 8000, 8000, 4000


def _int_env(name: str, default: int) -> int:
    try:
        return max(500, int(os.getenv(name, "")))
    except ValueError:
        return default


@dataclass
class Usage:
    """Per-request token/cost meter. Persist this per tenant later to bill clients."""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    calls: int = 0
    cache_hits: int = 0
    tenant_id: int | None = None      # set both to turn the answer cache on for this request
    user_id: int | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add(self, model: str, usage) -> None:
        i = getattr(usage, "prompt_tokens", 0) or 0
        o = getattr(usage, "completion_tokens", 0) or 0
        p_in, p_out = PRICES.get(model, (0.0, 0.0))
        with self._lock:
            self.input_tokens += i
            self.output_tokens += o
            self.cost_usd += (i * p_in + o * p_out) / 1_000_000
            self.calls += 1

    def hit(self) -> None:
        with self._lock:
            self.cache_hits += 1

    def dict(self) -> dict:
        return {"input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
                "cost_usd": round(self.cost_usd, 5), "calls": self.calls, "cache_hits": self.cache_hits}


JD_SYSTEM = """You are an expert technical recruiter. Extract the skills from a job posting.
- List every distinct skill, technology, tool, methodology or qualification that matters for the hire.
- Use canonical names ("JavaScript" not "JS", "PostgreSQL" not "Postgres"). Merge synonyms into one entry.
- requirement = "preferred" ONLY if the text says preferred / nice to have / bonus / a plus; otherwise "required".
- mentions = how many times the skill or a synonym appears in the posting (minimum 1).
- evidence = a short phrase (max 15 words) copied from the posting.
- Skip generic fluff ("fast-paced environment"). Maximum 40 skills."""

RESUME_SYSTEM = """You parse resumes into structured data. Be faithful: copy what is written, never invent, summarise or reword anything.
Follow the resume's own structure:
- name = the name at the top. headline = the line right under the name (e.g. "AI Engineer | Python & LLM Application Developer"). Then email, phone, location, links (LinkedIn/GitHub/portfolio).
- summary = the Summary/Profile paragraph, as one paragraph.
- skill_groups = each labelled group exactly as written (e.g. "Technical Skills", "Tools & Technologies") with its items. skills = a flat list of all of them,
  plus any skill clearly evidenced elsewhere in the resume.
- Sections called "Project Experience" / "Projects" go in `projects`, NEVER in `experience`. Each project: name = the title line, tech = the "Tech:" line without the "Tech:" prefix,
  bullets = its bullet points. `experience` is only for real jobs or internships; leave it [] if there are none.
- Bullets that wrap across several lines in the source are ONE bullet: join them. Keep each bullet's wording verbatim.
- education: degree, school (keep any CGPA/grade text with the school, e.g. "College, City | CGPA: 75%"), dates.
- certifications: one list item per certification, keeping provider and year (split items that share a line).
Use "" or [] for anything not present."""

PLAN_SYSTEM = """You are a senior engineering mentor writing a practical upskilling plan.
You get skill gaps (with priority) for a target job plus the candidate's current skills.
For each gap, in the same order given: why it matters for THIS job, 3-5 concrete topics to learn (build on what the candidate already knows),
a realistic time estimate, and one specific portfolio project that proves the skill. No URLs. 'summary' = 2-3 sentences on where to start."""

TAILOR_SYSTEM = """You tailor a resume to a job posting while staying 100% truthful.
HARD RULES:
- NEVER add a skill, tool, employer, job title, degree, certification, date or metric that is not in the original resume.
- Skills the resume lacks must NOT be claimed. List the important ones in 'warnings' instead.
- KEEP THE STRUCTURE of the original: same headline, same skill_groups labels, same projects (with their `tech` line), education and certifications.
  Never move projects into `experience` and never invent experience entries.
You MAY: rewrite the summary for this role (it must only state things the resume supports); reorder items inside each skill group and reorder projects so the most relevant
come first; rephrase bullets with strong action verbs and the job's own terminology ONLY where the original bullet genuinely supports it; tighten wording.
Do not delete projects or bullets unless they are clearly irrelevant, and never shorten the resume to fewer than the original number of projects.
Fill 'changes' with a short list of what you changed and 'keywords_added' with job keywords you worked in that the resume already supported.
Return `skills` as the flat union of all skill_groups items."""

REWRITE_BASE = """You improve ONE section of a resume for a specific job, staying 100% truthful.
HARD RULES: never add a skill, tool, employer, job title, degree, certification, date, number or metric that is not in the resume facts you are given.
Skills the resume lacks must NOT be claimed. Return only the requested section. 'changes' = 1-3 short notes on what you did;
'keywords_added' = job keywords you worked in that the resume already supports (empty list if none)."""

REWRITE_RULES = {
    "summary": "Rewrite the summary (2-4 sentences, resume style, no 'I') for this job using the job's own terminology. State only what the resume facts support.",
    "skills": "Reorder the items inside each skill group so the skills this job asks for come first. Keep every group label and EXACTLY the same items: no additions, no removals, no renaming.",
    "projects": "Keep every project in the same order with the same name and tech line. Rephrase bullets with strong action verbs and the job's terminology ONLY where the original bullet supports it. Add no new facts and keep the same number of bullets.",
    "experience": "Keep every position in the same order with the same title, company and dates. Rephrase bullets with strong action verbs and the job's terminology ONLY where the original bullet supports it. Add no new facts and keep the same number of bullets.",
}


class LLM:
    def __init__(self) -> None:
        key = os.getenv("OPENAI_API_KEY", "").strip()
        self.demo = (not key) or os.getenv("DEMO_MODE") == "1"
        self.fast = os.getenv("MODEL_FAST", "gpt-6-luna")
        self.smart = os.getenv("MODEL_SMART", "gpt-6.1-terra")
        self.max_jd = _int_env("MAX_JD_CHARS", DEFAULT_MAX_JD_CHARS)
        self.max_resume = _int_env("MAX_RESUME_CHARS", DEFAULT_MAX_RESUME_CHARS)
        self.client = None
        if not self.demo:
            from openai import OpenAI
            self.client = OpenAI(api_key=key, timeout=90, max_retries=2)

    @property
    def mode(self) -> str:
        return "demo" if self.demo else "openai"

    def _parse(self, model: str, system: str, user: str, schema, usage: Usage, max_out: int, cacheable: bool = True):
        key = None
        if cacheable and usage.user_id is not None and usage.tenant_id is not None:
            key = cache.make_key(model, system, user, schema.__name__)
            saved = cache.get(usage.user_id, key)
            if saved is not None:
                try:
                    out = schema.model_validate(saved)
                    usage.hit()
                    log.info("llm cache hit model=%s schema=%s", model, schema.__name__)
                    return out
                except Exception:
                    log.warning("ignoring a cached answer that no longer fits the schema")
        resp = self.client.chat.completions.parse(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format=schema,
            max_completion_tokens=max_out,
        )
        msg = resp.choices[0].message
        if getattr(msg, "refusal", None):
            raise RuntimeError(f"Model refused the request: {msg.refusal}")
        if resp.usage:
            usage.add(model, resp.usage)
        log.info("llm model=%s in=%s out=%s", model, getattr(resp.usage, "prompt_tokens", "?"), getattr(resp.usage, "completion_tokens", "?"))
        parsed = msg.parsed
        if key and parsed is not None:
            cache.put(usage.tenant_id, usage.user_id, key, parsed.model_dump(mode="json"))
        return parsed

    # ---- pipeline steps ----
    def extract_jd(self, text: str, usage: Usage) -> S.JDExtraction:
        text = text[:self.max_jd]
        if self.demo:
            return demo.extract_jd(text)
        return self._parse(self.fast, JD_SYSTEM, f"JOB POSTING:\n\n{text}", S.JDExtraction, usage, OUT_JD)

    def parse_resume(self, text: str, usage: Usage) -> S.ResumeProfile:
        text = text[:self.max_resume]
        if self.demo:
            return demo.parse_resume(text)
        return self._parse(self.fast, RESUME_SYSTEM, f"RESUME:\n\n{text}", S.ResumeProfile, usage, OUT_RESUME)

    def learning_plan(self, gaps: list[dict], resume_skills: list[str], usage: Usage) -> S.LearningPlan:
        if self.demo:
            return demo.learning_plan(gaps)
        payload = json.dumps({"gaps": gaps, "candidate_skills": resume_skills[:60]})
        return self._parse(self.smart, PLAN_SYSTEM, payload, S.LearningPlan, usage, OUT_PLAN)

    def tailor_resume(self, profile: S.ResumeProfile, job_title: str, jd_text: str,
                      jd_skills: list[dict], usage: Usage) -> S.TailoredResume:
        if self.demo:
            return demo.tailor(profile, jd_skills, job_title)
        payload = json.dumps({
            "job_title": job_title,
            "job_description": jd_text[:self.max_jd],
            "job_skills": [{k: s[k] for k in ("name", "requirement", "status")} for s in jd_skills],
            "original_resume": profile.model_dump(),
        })
        # not cached: "Generate again" should give a fresh attempt
        return self._parse(self.smart, TAILOR_SYSTEM, payload, S.TailoredResume, usage, OUT_TAILOR, cacheable=False)

    def rewrite_section(self, section: str, profile: S.ResumeProfile, job_title: str, jd_text: str,
                        jd_skills: list[dict], usage: Usage):
        """Rewrite ONE resume section. Sends only that section plus a few facts, so it costs a fraction of a full rewrite."""
        if self.demo:
            return demo.rewrite_section(section, profile, jd_skills)
        p = profile.model_dump()
        current = {"summary": {"summary": p["summary"]}, "skills": {"skill_groups": p["skill_groups"] or [{"label": "Skills", "items": p["skills"]}]},
                   "projects": {"projects": p["projects"]}, "experience": {"experience": p["experience"]}}[section]
        facts = {"skills": p["skills"][:80], "projects": [{"name": x["name"], "tech": x["tech"]} for x in p["projects"]],
                 "experience": [{"title": x["title"], "company": x["company"]} for x in p["experience"]],
                 "education": [x["degree"] for x in p["education"]]}
        payload = json.dumps({
            "job_title": job_title,
            "job_description": jd_text[:self.max_jd],
            "job_skills": [{k: x[k] for k in ("name", "requirement", "status")} for x in jd_skills],
            "resume_facts": facts,
            "section_to_rewrite": current,
        })
        # not cached: "Rewrite again" should give a fresh attempt
        return self._parse(self.smart, REWRITE_BASE + "\n" + REWRITE_RULES[section], payload, S.REWRITE_SCHEMAS[section],
                           usage, OUT_SECTION, cacheable=False)
