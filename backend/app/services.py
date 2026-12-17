"""Business logic shared by the routers: quota, usage metering, and the analysis pipeline."""
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import config
from .ai import matching
from .ai import schemas as S
from .ai.schemas import normalize_profile
from .ai.llm import LLM, Usage
from .models import Tenant, UsageLog, User, UserSettings

_llm: LLM | None = None


def get_llm() -> LLM:
    global _llm
    if _llm is None:
        _llm = LLM()
    return _llm


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:                       # SQLite returns naive datetimes; everything we store is UTC
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def check_text(text: str | None, label: str) -> str:
    text = (text or "").strip()
    if len(text) < 80:
        raise HTTPException(400, f"{label} is too short. Paste the full text.")
    if len(text) > 30000:
        raise HTTPException(400, f"{label} is too long (max 30,000 characters).")
    return text


# ---------- plans & usage ----------
def month_start() -> datetime:
    return datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def plan_limit(tenant: Tenant) -> int:
    return config.PLANS.get(tenant.plan, config.PLANS["free"])["runs"]


def runs_this_month(db: Session, tenant_id: int, user_id: int | None = None) -> int:
    """AI runs used. Single-section rewrites are cheap, so config.REWRITES_PER_RUN of them count as one run."""
    q = select(func.count(UsageLog.id)).where(UsageLog.tenant_id == tenant_id, UsageLog.created_at >= month_start())
    if user_id is not None:
        q = q.where(UsageLog.user_id == user_id)
    full = db.scalar(q.where(UsageLog.action != "rewrite")) or 0
    rewrites = db.scalar(q.where(UsageLog.action == "rewrite")) or 0
    return full + -(-rewrites // config.REWRITES_PER_RUN)


def ensure_quota(db: Session, tenant: Tenant) -> None:
    if runs_this_month(db, tenant.id) >= plan_limit(tenant):
        raise HTTPException(402, f"Your organisation has used all {plan_limit(tenant)} AI runs on the "
                                 f"{tenant.plan.title()} plan this month. Upgrade your plan to continue.")


def log_usage(db: Session, user: User, action: str, usage: Usage, mode: str) -> None:
    db.add(UsageLog(tenant_id=user.tenant_id, user_id=user.id, action=action, input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens, cost_usd=usage.cost_usd, mode=mode))


def me_payload(db: Session, user: User) -> dict:
    tenant = db.get(Tenant, user.tenant_id)
    return {
        "id": user.id, "email": user.email, "role": user.role, "resume_text": user.resume_text,
        "tenant": {"id": tenant.id, "name": tenant.name, "plan": tenant.plan,
                   "runs_used": runs_this_month(db, tenant.id), "runs_limit": plan_limit(tenant)},
        "ai_mode": get_llm().mode,
        "rewrite_sections": rewrite_sections(db, user),
        "patterns": get_patterns(db, user),
    }


def rewrite_sections(db: Session, user: User) -> list[str]:
    """Resume sections this user allows the AI to rewrite (Settings page). Default: all of them."""
    row = db.get(UserSettings, user.id)
    chosen = (row.data or {}).get("rewrite_sections") if row else None
    if chosen is None:
        return list(config.REWRITE_SECTIONS)
    return [x for x in config.REWRITE_SECTIONS if x in chosen]


def _save_setting(db: Session, user: User, key: str, value) -> None:
    row = db.get(UserSettings, user.id)
    if row is None:
        db.add(UserSettings(user_id=user.id, data={key: value}))
    else:
        row.data = {**(row.data or {}), key: value}      # new dict so the JSON change is saved
    db.commit()


def set_rewrite_sections(db: Session, user: User, sections: list[str]) -> list[str]:
    clean = [x for x in config.REWRITE_SECTIONS if x in sections]
    _save_setting(db, user, "rewrite_sections", clean)
    return clean


def get_patterns(db: Session, user: User) -> dict:
    """The user's writing patterns (Settings > Writing patterns). Always returns every key, empty when not set."""
    row = db.get(UserSettings, user.id)
    saved = (row.data or {}).get("patterns", {}) if row else {}
    return {k: str(saved.get(k, "")) for k in config.PATTERN_KEYS}


def set_patterns(db: Session, user: User, patterns: dict) -> dict:
    if any(k not in config.PATTERN_KEYS for k in patterns):
        raise HTTPException(400, "Unknown pattern field.")
    clean = {k: str(patterns.get(k, "")).strip() for k in config.PATTERN_KEYS}
    if any(len(v) > config.PATTERN_MAX for v in clean.values()):
        raise HTTPException(400, f"Each pattern can be at most {config.PATTERN_MAX} characters.")
    _save_setting(db, user, "patterns", clean)
    return clean


def _words(text: str) -> list[str]:
    return [w.strip() for w in re.split(r"[,\n]", text or "") if w.strip()][:50]


# ---------- one-section rewrite ----------
SECTION_LABELS = {"summary": "Summary", "skills": "Skills", "projects": "Projects", "experience": "Experience"}


def section_value(profile: dict, section: str) -> dict:
    if section == "skills":
        return {"skill_groups": profile["skill_groups"], "skills": profile["skills"]}
    return {section: profile[section]}


def apply_rewrite(profile: dict, section: str, out) -> dict:
    """Merge the AI's answer into the profile, enforcing that it cannot invent or drop anything it should not touch."""
    bad = HTTPException(502, "The AI returned an unexpected result, so nothing was changed. Please try again.")
    p = dict(profile)
    if section == "summary":
        if not out.summary.strip():
            raise bad
        p["summary"] = out.summary.strip()
    elif section == "skills":
        had_groups = bool(p["skill_groups"])
        orig = p["skill_groups"] or [{"label": "Skills", "items": p["skills"]}]
        by_label = {g.label.strip().lower(): g.items for g in out.skill_groups}
        groups = []
        for g in orig:
            canon = {x.lower(): x for x in g["items"]}
            ordered, seen = [], set()
            for x in by_label.get(g["label"].strip().lower(), []):
                k = x.strip().lower()
                if k in canon and k not in seen:          # only skills that were already there, each once
                    seen.add(k)
                    ordered.append(canon[k])
            ordered += [x for x in g["items"] if x.lower() not in seen]   # anything the AI dropped goes back at the end
            groups.append({"label": g["label"], "items": ordered})
        if had_groups:
            p["skill_groups"] = groups
        else:                                             # a plain skills list stays a plain list, only reordered
            p["skills"] = groups[0]["items"]
    else:                                                 # projects / experience: same entries, new bullets only
        new = getattr(out, section)
        if len(new) != len(p[section]):
            raise bad
        merged = []
        for old, n in zip(p[section], new):
            bullets = [b.strip() for b in n.bullets if b.strip()]
            merged.append({**old, "bullets": bullets or old["bullets"]})
        p[section] = merged
    return normalize_profile(p)


# ---------- analysis pipeline ----------
def run_analysis(jd_text: str, resume_text: str, user: User | None = None) -> tuple[dict, Usage]:
    llm = get_llm()
    usage = Usage(tenant_id=user.tenant_id, user_id=user.id) if user else Usage()   # with a user, repeated inputs are answered from the cache
    try:
        with ThreadPoolExecutor(max_workers=2) as ex:           # both extractions run in parallel
            f_jd = ex.submit(llm.extract_jd, jd_text, usage)
            f_cv = ex.submit(llm.parse_resume, resume_text, usage)
            jd, profile = f_jd.result(), f_cv.result()
        profile_d = normalize_profile(profile.model_dump())
        results = matching.compare([s.model_dump() for s in jd.skills], profile_d["skills"], resume_text)
        gaps = [{"skill": r["name"], "priority": r["priority"], "requirement": r["requirement"], "status": r["status"]}
                for r in results if r["status"] != "matched"]
        plan = llm.learning_plan(gaps[:15], profile_d["skills"], usage) if gaps else S.LearningPlan(
            summary="No gaps found. Your resume already covers this job's skills.", items=[])
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"AI request failed: {e}")

    n = lambda f: sum(1 for r in results if f(r))  # noqa: E731
    result = {
        "mode": llm.mode,
        "job": {"title": jd.job_title, "company": jd.company, "seniority": jd.seniority},
        "score": matching.match_score(results),
        "skills": results,
        "summary": {"total": len(results), "matched": n(lambda r: r["status"] == "matched"),
                    "partial": n(lambda r: r["status"] == "partial"), "missing": n(lambda r: r["status"] == "missing"),
                    "high": n(lambda r: r["priority"] == "high"), "medium": n(lambda r: r["priority"] == "medium"),
                    "low": n(lambda r: r["priority"] == "low")},
        "learning_plan": plan.model_dump(),
        "profile": profile_d,
        "cache_hits": usage.cache_hits,
    }
    return result, usage



def pattern_notes(section: str, profile: dict, patterns: dict) -> list[str]:
    """After a rewrite: which of the user's 'words to use' made it in, and which 'words to avoid' are still there."""
    if section == "skills":
        return []
    if section == "summary":
        text = profile["summary"]
    else:
        text = " ".join(b for item in profile[section] for b in item["bullets"])
    low = text.lower()
    use = [w for w in _words(patterns.get("use_words", "")) if w.lower() in low]
    bad = [w for w in _words(patterns.get("avoid_words", "")) if w.lower() in low]
    label = SECTION_LABELS[section]
    notes = []
    if use:
        notes.append(f"{label}: uses your words: {', '.join(use)}")
    if bad:
        notes.append(f"{label}: still contains words you wanted to avoid: {', '.join(bad)}. Edit them out if needed.")
    return notes


def run_rewrites(profile: dict, sections: list[str], job_title: str, jd_text: str, jd_skills: list[dict],
                 patterns: dict, usage: Usage) -> tuple[dict, list[str], list[str], list[str]]:
    """Rewrite several sections in parallel, merge them safely. Returns (profile, changes, keywords, notes).
    A section whose answer is unusable keeps the user's original text and says so in the notes."""
    llm = get_llm()
    prof = S.ResumeProfile(**profile)
    try:
        with ThreadPoolExecutor(max_workers=max(1, min(4, len(sections)))) as ex:
            futures = {s: ex.submit(llm.rewrite_section, s, prof, job_title, jd_text, jd_skills, usage, patterns) for s in sections}
            outs = {s: f.result() for s, f in futures.items()}
    except Exception as e:
        raise HTTPException(502, f"AI request failed: {e}")
    merged, changes, keywords, notes = dict(profile), [], [], []
    for sec in sections:
        try:
            merged = apply_rewrite(merged, sec, outs[sec])
        except HTTPException:
            notes.append(f"{SECTION_LABELS[sec]}: the AI's answer was not usable, so your original text was kept.")
            continue
        changes += [f"{SECTION_LABELS[sec]}: {c}" for c in outs[sec].changes]
        keywords += [k for k in outs[sec].keywords_added if k.lower() not in {x.lower() for x in keywords}]
        notes += pattern_notes(sec, merged, patterns)
    return merged, changes, keywords, notes
