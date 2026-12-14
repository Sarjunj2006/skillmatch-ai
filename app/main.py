import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

load_dotenv()

from . import docs, matching  # noqa: E402
from . import schemas as S  # noqa: E402
from .llm import LLM, Usage  # noqa: E402

logging.basicConfig(level=logging.INFO)
app = FastAPI(title="SkillMatch AI", version="0.1.0")
llm = LLM()
STATIC = Path(__file__).parent / "static"


class AnalyzeRequest(BaseModel):
    job_description: str
    resume_text: str


class TailorRequest(BaseModel):
    job_description: str
    job_title: str
    skills: list[dict]          # the `skills` array returned by /api/analyze
    profile: S.ResumeProfile    # the `profile` returned by /api/analyze


def _check(text: str, label: str) -> str:
    text = (text or "").strip()
    if len(text) < 80:
        raise HTTPException(400, f"{label} is too short. Paste the full text.")
    if len(text) > 30000:
        raise HTTPException(400, f"{label} is too long (max 30,000 characters).")
    return text


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


@app.get("/api/health")
def health():
    return {"ok": True, "mode": llm.mode, "models": {"fast": llm.fast, "smart": llm.smart}}


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(400, "File too large (max 5 MB).")
    try:
        text = docs.extract_text(file.filename or "", data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        raise HTTPException(400, "Could not read that file. Try pasting the text instead.")
    if len(text) < 30:
        raise HTTPException(400, "No readable text found (scanned PDF?). Paste the text instead.")
    return {"text": text}


@app.post("/api/analyze")
def analyze(req: AnalyzeRequest):
    jd_text = _check(req.job_description, "Job description")
    resume_text = _check(req.resume_text, "Resume")
    usage = Usage()
    try:
        with ThreadPoolExecutor(max_workers=2) as ex:      # run both extractions in parallel
            f_jd = ex.submit(llm.extract_jd, jd_text, usage)
            f_cv = ex.submit(llm.parse_resume, resume_text, usage)
            jd, profile = f_jd.result(), f_cv.result()

        results = matching.compare([s.model_dump() for s in jd.skills], profile.skills, resume_text)
        gaps = [{"skill": r["name"], "priority": r["priority"], "requirement": r["requirement"], "status": r["status"]}
                for r in results if r["status"] != "matched"]
        plan = llm.learning_plan(gaps[:15], profile.skills, usage) if gaps else S.LearningPlan(
            summary="No gaps found. Your resume already covers this job's skills.", items=[])
    except HTTPException:
        raise
    except Exception as e:  # surface a readable error instead of a 500 page
        logging.exception("analyze failed")
        raise HTTPException(502, f"AI request failed: {e}")

    count = lambda f: sum(1 for r in results if f(r))  # noqa: E731
    return {
        "mode": llm.mode,
        "job": {"title": jd.job_title, "company": jd.company, "seniority": jd.seniority},
        "score": matching.match_score(results),
        "skills": results,
        "summary": {
            "total": len(results),
            "matched": count(lambda r: r["status"] == "matched"),
            "partial": count(lambda r: r["status"] == "partial"),
            "missing": count(lambda r: r["status"] == "missing"),
            "high": count(lambda r: r["priority"] == "high"),
            "medium": count(lambda r: r["priority"] == "medium"),
            "low": count(lambda r: r["priority"] == "low"),
        },
        "learning_plan": plan.model_dump(),
        "profile": profile.model_dump(),
        "usage": usage.dict(),
    }


@app.post("/api/resume")
def tailor(req: TailorRequest):
    usage = Usage()
    try:
        out = llm.tailor_resume(req.profile, req.job_title, _check(req.job_description, "Job description"), req.skills, usage)
    except HTTPException:
        raise
    except Exception as e:
        logging.exception("tailor failed")
        raise HTTPException(502, f"AI request failed: {e}")
    return {**out.model_dump(), "usage": usage.dict()}


@app.post("/api/resume/docx")
def resume_docx(profile: S.ResumeProfile):
    data = docs.build_docx(profile.model_dump())
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": 'attachment; filename="tailored-resume.docx"'},
    )
