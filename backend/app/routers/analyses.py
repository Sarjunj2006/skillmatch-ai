from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import files
from ..ai import schemas as S
from ..ai.schemas import normalize_profile
from ..ai.llm import Usage
from ..db import get_db
from ..deps import current_user
from ..models import Analysis, ResumeVersion, Tenant, User
from ..services import (SECTION_LABELS, apply_rewrite, check_text, ensure_quota, get_llm, get_patterns, iso, log_usage,
                        pattern_notes, rewrite_sections, run_analysis, run_rewrites, section_value)

router = APIRouter(prefix="/api", tags=["analyses"])


class AnalysisIn(BaseModel):
    job_description: str
    resume_text: str | None = None     # omit to use the resume saved on the account
    save_resume: bool = False          # also store resume_text as the account's default resume


def _get(db: Session, user: User, analysis_id: int) -> Analysis:
    """Tenant AND user scoped: a user can only ever load their own rows."""
    a = db.scalar(select(Analysis).where(Analysis.id == analysis_id, Analysis.tenant_id == user.tenant_id,
                                         Analysis.user_id == user.id))
    if not a:
        raise HTTPException(404, "Analysis not found.")
    return a


def _latest_resume(db: Session, a: Analysis) -> ResumeVersion | None:
    return db.scalar(select(ResumeVersion).where(ResumeVersion.analysis_id == a.id, ResumeVersion.tenant_id == a.tenant_id)
                     .order_by(ResumeVersion.id.desc()))


def _detail(db: Session, a: Analysis) -> dict:
    rv = _latest_resume(db, a)
    result = {**a.result, "profile": normalize_profile(a.result["profile"])}     # older rows may lack newer fields
    resume = {**rv.data, "resume": normalize_profile(rv.data["resume"])} if rv else None
    return {"id": a.id, "job_title": a.job_title, "company": a.company, "score": a.score, "created_at": iso(a.created_at),
            "jd_text": a.jd_text, "result": result, "resume": resume}


@router.post("/upload")
async def upload(file: UploadFile = File(...), user: User = Depends(current_user)):
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(400, "File too large (max 5 MB).")
    try:
        text = files.extract_text(file.filename or "", data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        raise HTTPException(400, "Could not read that file. Try pasting the text instead.")
    if len(text) < 30:
        raise HTTPException(400, "No readable text found (scanned PDF?). Paste the text instead.")
    return {"text": text}


@router.post("/analyses", status_code=201)
def create_analysis(body: AnalysisIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ensure_quota(db, db.get(Tenant, user.tenant_id))
    jd = check_text(body.job_description, "Job description")
    resume = check_text((body.resume_text or "").strip() or user.resume_text, "Resume")
    result, usage = run_analysis(jd, resume, user)
    a = Analysis(tenant_id=user.tenant_id, user_id=user.id, job_title=result["job"]["title"][:200],
                 company=result["job"]["company"][:200], score=result["score"], jd_text=jd, resume_text=resume, result=result)
    db.add(a)
    log_usage(db, user, "analyze", usage, result["mode"])
    if body.save_resume:
        user.resume_text = resume
    db.commit()
    return _detail(db, a)


@router.get("/analyses")
def list_analyses(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Analysis).where(Analysis.tenant_id == user.tenant_id, Analysis.user_id == user.id)
                      .order_by(Analysis.id.desc()).limit(200)).all()
    return [{"id": a.id, "job_title": a.job_title, "company": a.company, "score": a.score,
             "created_at": iso(a.created_at), "summary": a.result.get("summary", {})} for a in rows]


@router.get("/analyses/{analysis_id}")
def get_analysis(analysis_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _detail(db, _get(db, user, analysis_id))


@router.delete("/analyses/{analysis_id}", status_code=204)
def delete_analysis(analysis_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _get(db, user, analysis_id)
    db.execute(delete(ResumeVersion).where(ResumeVersion.analysis_id == a.id))
    db.delete(a)
    db.commit()


def _missing_warning(a: Analysis) -> list[str]:
    missing = [x["name"] for x in a.result["skills"] if x["status"] == "missing" and x["requirement"] == "required"]
    return [f"Not claimed (not found in your resume): {', '.join(missing)}"] if missing else []


@router.post("/analyses/{analysis_id}/resume", status_code=201)
def tailor_resume(analysis_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Generate with AI: rewrites ONLY the sections ticked in Settings, following the user's writing patterns.
    Everything else (contact, headline, education, certifications, unticked sections) stays exactly as written."""
    a = _get(db, user, analysis_id)
    ticked = rewrite_sections(db, user)
    if not ticked:
        raise HTTPException(400, "No sections are ticked in Settings > AI rewrite sections. Tick at least one, or use 'Start my resume (free)'.")
    ensure_quota(db, db.get(Tenant, user.tenant_id))
    profile = normalize_profile(a.result["profile"])
    sections = [x for x in ticked if (profile["skill_groups"] or profile["skills"] if x == "skills" else profile[x])]
    usage = Usage()
    changes, keywords, notes = [], [], []
    if sections:
        profile, changes, keywords, notes = run_rewrites(profile, sections, a.job_title, a.jd_text, a.result["skills"],
                                                         get_patterns(db, user), usage)
    data = {"resume": profile, "changes": changes, "keywords_added": keywords, "warnings": _missing_warning(a), "pattern_notes": notes}
    rv = ResumeVersion(tenant_id=user.tenant_id, user_id=user.id, analysis_id=a.id, data=data)
    db.add(rv)
    log_usage(db, user, "tailor", usage, get_llm().mode)
    db.commit()
    return rv.data


@router.post("/analyses/{analysis_id}/resume/start", status_code=201)
def start_resume(analysis_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Free, no AI: start the editable resume from your own parsed resume. Rewrite sections one by one afterwards."""
    a = _get(db, user, analysis_id)
    existing = _latest_resume(db, a)
    if existing:
        return existing.data
    data = {"resume": normalize_profile(a.result["profile"]), "changes": [], "keywords_added": [], "warnings": _missing_warning(a)}
    rv = ResumeVersion(tenant_id=user.tenant_id, user_id=user.id, analysis_id=a.id, data=data)
    db.add(rv)
    db.commit()
    return rv.data


class RewriteIn(BaseModel):
    section: str


@router.post("/analyses/{analysis_id}/resume/rewrite")
def rewrite_resume_section(analysis_id: int, body: RewriteIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """AI rewrite of ONE section of the current resume. Much cheaper than regenerating everything."""
    a = _get(db, user, analysis_id)
    section = body.section
    if section not in SECTION_LABELS:
        raise HTTPException(400, "Unknown section.")
    if section not in rewrite_sections(db, user):
        raise HTTPException(400, f"AI rewrite is turned off for {SECTION_LABELS[section]}. Turn it on in Settings.")
    rv = _latest_resume(db, a)
    if not rv:
        raise HTTPException(404, "Start the resume first.")
    profile = normalize_profile(rv.data["resume"])
    has_content = (profile["skill_groups"] or profile["skills"]) if section == "skills" else profile[section]
    if not has_content:
        raise HTTPException(400, f"There is nothing in {SECTION_LABELS[section]} to rewrite.")
    ensure_quota(db, db.get(Tenant, user.tenant_id))
    usage = Usage()
    try:
        patterns = get_patterns(db, user)
        out = get_llm().rewrite_section(section, S.ResumeProfile(**profile), a.job_title, a.jd_text, a.result["skills"], usage, patterns)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"AI request failed: {e}")
    new_profile = apply_rewrite(profile, section, out)
    old = rv.data
    label = SECTION_LABELS[section]
    kw = list(old.get("keywords_added", []))
    kw += [k for k in out.keywords_added if k.lower() not in {x.lower() for x in kw}]
    notes = [n for n in old.get("pattern_notes", []) if not n.startswith(label + ":")] + pattern_notes(section, new_profile, patterns)
    rv.data = {**old, "resume": new_profile, "keywords_added": kw, "pattern_notes": notes,
               "changes": [*old.get("changes", []), *[f"{label}: {c}" for c in out.changes]],
               "last_rewrite": {"section": section, "before": section_value(profile, section),
                                "changes": old.get("changes", []), "keywords_added": old.get("keywords_added", []),
                                "pattern_notes": old.get("pattern_notes", [])}}
    log_usage(db, user, "rewrite", usage, get_llm().mode)
    db.commit()
    return rv.data


@router.post("/analyses/{analysis_id}/resume/undo")
def undo_rewrite(analysis_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Put back the section as it was before the last AI rewrite."""
    a = _get(db, user, analysis_id)
    rv = _latest_resume(db, a)
    last = rv.data.get("last_rewrite") if rv else None
    if not last:
        raise HTTPException(404, "Nothing to undo.")
    profile = {**normalize_profile(rv.data["resume"]), **last["before"]}
    data = {k: v for k, v in rv.data.items() if k != "last_rewrite"}
    rv.data = {**data, "resume": normalize_profile(profile), "changes": last["changes"], "keywords_added": last["keywords_added"],
               "pattern_notes": last.get("pattern_notes", [])}
    db.commit()
    return rv.data


def _clean(v):
    """Trim strings, drop empty list items and entries whose fields are all empty."""
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, list):
        items = [_clean(i) for i in v]
        return [i for i in items if i not in ("", None) and not (isinstance(i, dict) and not any(i.values()))]
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    return v


@router.put("/analyses/{analysis_id}/resume")
def edit_resume(analysis_id: int, body: S.ResumeProfile, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Save manual edits to the latest tailored resume. No AI call, so it does not use a run."""
    a = _get(db, user, analysis_id)
    rv = _latest_resume(db, a)
    if not rv:
        raise HTTPException(404, "Generate a tailored resume first.")
    if len(body.model_dump_json()) > 100_000:
        raise HTTPException(400, "Resume is too large.")
    kept = {k: v for k, v in rv.data.items() if k != "last_rewrite"}        # a manual edit ends the "undo" chance
    rv.data = {**kept, "resume": normalize_profile(_clean(body.model_dump())), "edited": True}   # new dict so the JSON change is saved
    db.commit()
    return rv.data


@router.get("/analyses/{analysis_id}/resume.docx")
def download_resume(analysis_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _get(db, user, analysis_id)
    rv = _latest_resume(db, a)
    if not rv:
        raise HTTPException(404, "Generate a tailored resume first.")
    return Response(
        content=files.build_docx(normalize_profile(rv.data["resume"])),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": 'attachment; filename="tailored-resume.docx"'},
    )
