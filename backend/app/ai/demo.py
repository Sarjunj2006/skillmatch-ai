"""Keyword/rule-based fallback used when no OPENAI_API_KEY is set (DEMO_MODE).
Lets you click through the whole product without spending tokens. The resume parser understands the common
layout: name, headline, contact line, then Summary / Skills / Experience / Projects / Education / Certification sections.
With an OpenAI key, the LLM does this job far better and handles any layout."""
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
GENERIC_TITLES = re.compile(r"^(about( the)? (job|role|us|company|position)|job (description|details|summary)|"
                            r"description|overview|position|role|we are hiring|hiring)\b", re.I)


def _count(text: str, skill: str) -> int:
    return len(re.findall(r"(?<![\w])" + re.escape(skill.lower()) + r"(?![\w])", text.lower()))


# ---------------------------------------------------------------- job description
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
    title = next((l[:80] for l in lines[:8] if len(l) < 90 and not GENERIC_TITLES.match(l) and not l.endswith(":")), "")
    return S.JDExtraction(job_title=title or "Job", company="", seniority="", skills=skills)


# ---------------------------------------------------------------- resume parsing
BULLET = re.compile(r"^\s*([•●▪◦*]|[-–—])\s+")
DATE_RANGE = re.compile(r"((?:19|20)\d{2}\s*[–—-]\s*(?:(?:19|20)\d{2}|present|current|ongoing))\s*$", re.I)
PHONE = re.compile(r"\+?\d[\d\s\-()]{7,}\d")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
LINK = re.compile(r"linkedin|github|https?://|www\.|\.com/|portfolio", re.I)
HEADINGS = {
    "summary": "summary", "profile": "summary", "professional summary": "summary", "objective": "summary",
    "career objective": "summary", "about me": "summary",
    "skills": "skills", "technical skills": "skills", "core skills": "skills", "key skills": "skills",
    "experience": "experience", "work experience": "experience", "professional experience": "experience",
    "employment": "experience", "internship": "experience", "internships": "experience",
    "projects": "projects", "project experience": "projects", "academic projects": "projects", "personal projects": "projects",
    "education": "education", "academic background": "education",
    "certification": "certs", "certifications": "certs", "certificates": "certs", "courses": "certs",
}
SKILL_LABELS = {"technical skills", "core skills", "key skills", "tools & technologies", "tools and technologies"}


def _heading(line: str, cur: str | None) -> str | None:
    k = re.sub(r"[:\s]+$", "", line.strip().lower())
    if cur == "skills" and k in SKILL_LABELS:
        return None                      # a sub-label inside the skills section, not a new section
    return HEADINGS.get(k)


def _strip_bullet(line: str) -> str:
    return BULLET.sub("", line).strip()


def _split_items(text: str) -> list[str]:
    return [x.strip() for x in re.split(r"[|,;]", text) if x.strip()]


def _is_continuation(line: str, last_bullet: str | None) -> bool:
    """PDF text wraps long bullets onto the next line: join them back."""
    if not last_bullet:
        return False
    return line[:1].islower() or not re.search(r"[.!?)\]]$", last_bullet.strip())


def _split_sections(lines: list[str]) -> tuple[list[str], dict[str, list[str]]]:
    header, sections, cur = [], {}, None
    for line in lines:
        h = _heading(line, cur)
        if h:
            cur = h
            sections.setdefault(cur, [])
        elif cur is None:
            header.append(line)
        else:
            sections[cur].append(line)
    return header, sections


def _parse_header(header: list[str]) -> dict:
    out = {"name": header[0].strip() if header else "", "headline": "", "email": "", "phone": "", "location": "", "links": []}
    for line in header[1:]:
        is_contact = bool(EMAIL.search(line) or LINK.search(line) or PHONE.search(line))
        if not is_contact:
            if not out["headline"] and len(line) < 120:
                out["headline"] = line.strip()
            continue
        for seg in re.split(r"\s\|\s|\s•\s|\s·\s", line):
            seg = seg.strip()
            if not seg:
                continue
            if EMAIL.search(seg):
                out["email"] = out["email"] or EMAIL.search(seg).group(0)
            elif LINK.search(seg):
                out["links"].append(seg)
            elif PHONE.fullmatch(seg) or (PHONE.search(seg) and not re.search(r"[A-Za-z]{3,}", seg)):
                out["phone"] = out["phone"] or seg
            elif len(seg) < 40 and not out["location"]:
                out["location"] = seg
    return out


def _parse_skills(lines: list[str]) -> list[S.SkillGroup]:
    groups: list[S.SkillGroup] = []
    pending = None                       # a short label line waiting for its items, e.g. "Technical Skills"
    for line in lines:
        m = re.match(r"^([A-Za-z][A-Za-z &/+]{1,40}):\s*(.+)$", line)
        if m:                            # "Languages: Python, Java"
            groups.append(S.SkillGroup(label=m.group(1).strip(), items=_split_items(m.group(2))))
            pending = None
            continue
        if "|" not in line and "," not in line and len(line) < 45:
            pending = line.strip().rstrip(":")
            continue
        items = _split_items(line)
        if pending is not None:
            groups.append(S.SkillGroup(label=pending, items=items))
            pending = None
        elif groups:
            groups[-1].items.extend(items)          # the item list wrapped onto another line
        else:
            groups.append(S.SkillGroup(label="Skills", items=items))
    return [g for g in groups if g.items]


def _entries(lines: list[str], with_tech: bool):
    """Shared parser for projects/experience. Returns list of dicts: title, tech, bullets."""
    entries, cur, last = [], None, None
    for i, line in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if with_tech and re.match(r"^tech(nologies| stack)?\s*:", line, re.I):
            if cur is not None:
                cur["tech"] = re.sub(r"^tech(nologies| stack)?\s*:\s*", "", line, flags=re.I).strip()
            continue
        is_title = (with_tech and re.match(r"^tech(nologies| stack)?\s*:", nxt, re.I) is not None) or \
                   (not BULLET.match(line) and not _is_continuation(line, last))
        if BULLET.match(line):
            if cur is None:
                cur = {"title": "", "tech": "", "bullets": []}
                entries.append(cur)
            cur["bullets"].append(_strip_bullet(line))
            last = cur["bullets"][-1]
        elif is_title:
            cur = {"title": line.strip(), "tech": "", "bullets": []}
            entries.append(cur)
            last = None
        else:
            cur["bullets"][-1] = (cur["bullets"][-1] + " " + line.strip()).strip()
            last = cur["bullets"][-1]
    return entries


def _parse_education(lines: list[str]) -> list[S.EducationItem]:
    items: list[dict] = []
    for line in lines:
        m = DATE_RANGE.search(line)
        if m:
            items.append({"degree": line[:m.start()].strip(" ,|-–"), "school": "", "dates": m.group(1).strip()})
        elif items:
            items[-1]["school"] = (items[-1]["school"] + " | " + line.strip()) if items[-1]["school"] else line.strip()
        else:
            items.append({"degree": line.strip(), "school": "", "dates": ""})
    return [S.EducationItem(**i) for i in items]


def parse_resume(text: str) -> S.ResumeProfile:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    header, sec = _split_sections(lines)
    h = _parse_header(header)

    groups = _parse_skills(sec.get("skills", []))
    flat = [s for g in groups for s in g.items]
    have = {s.lower() for s in flat}
    flat += [s for s, _ in FLAT if s.lower() not in have and _count(text, s)]   # skills evidenced elsewhere in the resume

    experience = []
    for e in _entries(sec.get("experience", []), with_tech=False):
        dates = ""
        m = DATE_RANGE.search(e["title"])
        title = e["title"]
        if m:
            dates, title = m.group(1), title[:m.start()].strip(" ,|-–(")
        parts = re.split(r"\s[—–|-]\s|\s@\s|\sat\s", title, maxsplit=1)
        experience.append(S.ExperienceItem(title=parts[0].strip(), company=parts[1].strip() if len(parts) > 1 else "",
                                           dates=dates, bullets=e["bullets"]))

    projects = [S.ProjectItem(name=e["title"], tech=e["tech"], bullets=e["bullets"]) for e in _entries(sec.get("projects", []), True)]
    certs = [c for c in _split_items(" | ".join(_strip_bullet(l) for l in sec.get("certs", [])).replace(";", "|")) if c]

    return S.ResumeProfile(
        name=h["name"], headline=h["headline"], email=h["email"], phone=h["phone"], location=h["location"], links=h["links"],
        summary=" ".join(sec.get("summary", [])).strip(), skills=flat, skill_groups=groups,
        experience=experience, projects=projects, education=_parse_education(sec.get("education", [])), certifications=certs,
    )


# ---------------------------------------------------------------- plan + tailoring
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
    """Demo mode only reorders skills (job-relevant first). It never rewrites or invents anything."""
    have = {s["name"].lower() for s in jd_skills if s["status"] == "matched"}
    first = lambda items: sorted(items, key=lambda s: s.lower() not in have)  # noqa: E731  (stable sort)
    p = profile.model_copy(update={
        "skills": first(profile.skills),
        "skill_groups": [S.SkillGroup(label=g.label, items=first(g.items)) for g in profile.skill_groups],
    })
    miss = [s["name"] for s in jd_skills if s["status"] == "missing" and s["requirement"] == "required"]
    return S.TailoredResume(
        resume=p,
        changes=["Demo mode: skills the job asks for were moved to the front of each skill group. Everything else is your original text. "
                 "Connect an OpenAI key for AI rewriting of the summary and bullets."],
        keywords_added=[],
        warnings=[f"Not claimed (not found in your resume): {', '.join(miss)}"] if miss else [],
    )


def rewrite_section(section: str, profile: S.ResumeProfile, jd_skills: list[dict]):
    """Demo mode: only skills can be reordered. Text sections come back unchanged (rewriting needs the AI)."""
    note = ["Demo mode: connect an OpenAI key to rewrite this section. Your text was left unchanged."]
    if section == "skills":
        have = {x["name"].lower() for x in jd_skills if x["status"] == "matched"}
        first = lambda items: sorted(items, key=lambda x: x.lower() not in have)  # noqa: E731
        groups = profile.skill_groups or [S.SkillGroup(label="Skills", items=profile.skills)]
        return S.SkillsRewrite(skill_groups=[S.SkillGroup(label=g.label, items=first(g.items)) for g in groups],
                               changes=["Demo mode: skills the job asks for were moved to the front."], keywords_added=[])
    if section == "summary":
        return S.SummaryRewrite(summary=profile.summary, changes=note, keywords_added=[])
    if section == "projects":
        return S.ProjectsRewrite(projects=profile.projects, changes=note, keywords_added=[])
    return S.ExperienceRewrite(experience=profile.experience, changes=note, keywords_added=[])
