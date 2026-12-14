"""Keyword-based fallback used when no OPENAI_API_KEY is set (DEMO_MODE).
Lets you click through the whole product without spending tokens. Not meant for production."""
import re

from . import schemas as S

LEXICON = {
    "language": ["Python", "JavaScript", "TypeScript", "Java", "C++", "C#", "Go", "Rust", "SQL", "Bash", "R", "Scala", "Kotlin"],
    "framework": ["FastAPI", "Django", "Flask", "React", "Next.js", "Node.js", "Express", "Spring Boot", "LangChain",
                  "LangGraph", "PyTorch", "TensorFlow", "scikit-learn", "Pandas", "NumPy", "Hugging Face", "Vue", "Angular"],
    "tool": ["Git", "GitHub", "Docker", "Kubernetes", "Jenkins", "GitHub Actions", "Terraform", "Airflow", "Kafka",
             "Celery", "Postman", "Jira", "Linux", "Grafana", "Prometheus", "MLflow", "Langfuse", "LangSmith", "OpenAI"],
    "cloud": ["AWS", "Azure", "Google Cloud", "Vercel", "Render", "Heroku"],
    "database": ["PostgreSQL", "MySQL", "MongoDB", "Redis", "SQLite", "Elasticsearch", "pgvector", "Pinecone", "ChromaDB",
                 "FAISS", "Snowflake", "BigQuery"],
    "concept": ["RAG", "LLM", "Machine Learning", "Deep Learning", "Natural Language Processing", "Generative AI",
                "Prompt Engineering", "Vector Databases", "Embeddings", "Fine-tuning", "REST API", "Microservices",
                "CI/CD", "MLOps", "Data Structures", "Algorithms", "System Design", "Agile", "Unit Testing", "Computer Vision"],
    "soft_skill": ["Communication", "Leadership", "Problem Solving", "Teamwork", "Collaboration"],
}
FLAT = [(s, c) for c, items in LEXICON.items() for s in items]
PREFERRED_HDR = re.compile(r"(preferred|nice to have|nice-to-have|bonus|good to have|a plus|plus points)", re.I)
REQUIRED_HDR = re.compile(r"(requirements?|required|must have|must-have|qualifications|responsibilities|what you.ll (do|need)|you have)", re.I)


def _count(text: str, skill: str) -> int:
    return len(re.findall(r"(?<![\w])" + re.escape(skill.lower()) + r"(?![\w])", text.lower()))


def extract_jd(text: str) -> S.JDExtraction:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    section = "required"
    sec_counts: dict[str, dict[str, int]] = {}
    for line in lines:
        if len(line) < 70 and PREFERRED_HDR.search(line):
            section = "preferred"
        elif len(line) < 70 and REQUIRED_HDR.search(line):
            section = "required"
        sec = "preferred" if (section == "preferred" or PREFERRED_HDR.search(line)) else "required"
        for skill, _ in FLAT:
            n = _count(line, skill)
            if n:
                sec_counts.setdefault(skill, {"required": 0, "preferred": 0})[sec] += n
    cat = dict(FLAT)
    skills = []
    for skill, c in sec_counts.items():
        total = c["required"] + c["preferred"]
        skills.append(S.JDSkill(
            name=skill, category=cat[skill],
            requirement="required" if c["required"] else "preferred",
            mentions=total, evidence=f"mentioned {total}x in the posting",
        ))
    title = lines[0][:80] if lines else "Job"
    return S.JDExtraction(job_title=title, company="", seniority="", skills=skills)


def parse_resume(text: str) -> S.ResumeProfile:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    email = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)
    phone = re.search(r"\+?\d[\d\s\-()]{8,}\d", text)
    skills = [s for s, _ in FLAT if _count(text, s)]
    return S.ResumeProfile(
        name=lines[0][:60] if lines else "", email=email.group(0) if email else "",
        phone=phone.group(0).strip() if phone else "", location="", links=[], summary="",
        skills=skills,
        experience=[S.ExperienceItem(title="(Demo mode: resume text, not parsed)", company="", dates="", bullets=lines[1:16])],
        projects=[], education=[], certifications=[],
    )


def learning_plan(gaps: list[dict]) -> S.LearningPlan:
    items = [
        S.LearningItem(
            skill=g["skill"],
            why_it_matters=f"Listed as {g['requirement']} in the job description ({g['priority']} priority gap).",
            what_to_learn=[f"Fundamentals of {g['skill']}", f"Hands-on tutorial with {g['skill']}", "Read the official docs"],
            time_estimate="1-3 weeks (demo estimate)",
            practice_project=f"Build a small project that uses {g['skill']} and add it to your portfolio.",
        ) for g in gaps[:8]
    ]
    return S.LearningPlan(summary="Demo mode: add your OpenAI API key for a personalised plan.", items=items)


def tailor(profile: S.ResumeProfile, jd_skills: list[dict], job_title: str) -> S.TailoredResume:
    have = {s["name"].lower() for s in jd_skills if s["status"] == "matched"}
    skills = sorted(profile.skills, key=lambda s: (s.lower() not in have, s.lower()))
    top = [s for s in skills if s.lower() in have][:5]
    p = profile.model_copy(update={
        "skills": skills,
        "summary": profile.summary or f"Candidate targeting {job_title}, with experience in {', '.join(top) or 'relevant technologies'}.",
    })
    miss = [s["name"] for s in jd_skills if s["status"] == "missing" and s["requirement"] == "required"]
    return S.TailoredResume(
        resume=p,
        changes=["Demo mode: skills reordered so job-relevant ones come first; summary added."],
        keywords_added=[],
        warnings=[f"Not claimed (not found in your resume): {', '.join(miss)}"] if miss else [],
    )
