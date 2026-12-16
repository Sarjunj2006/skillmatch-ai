"""Business logic shared by the routers: quota, usage metering, and the analysis pipeline."""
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
from .models import Tenant, UsageLog, User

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
    q = select(func.count(UsageLog.id)).where(UsageLog.tenant_id == tenant_id, UsageLog.created_at >= month_start())
    if user_id is not None:
        q = q.where(UsageLog.user_id == user_id)
    return db.scalar(q) or 0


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
    }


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
