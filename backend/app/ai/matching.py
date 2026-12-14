"""Deterministic skill matching + High/Medium/Low prioritisation.

The LLM extracts skills; *code* decides match status and priority so results are
explainable, repeatable and free. (Next step: add embedding similarity.)"""
import re
from difflib import SequenceMatcher

ALIASES = {
    "js": "javascript", "node": "node.js", "nodejs": "node.js", "node js": "node.js",
    "ts": "typescript", "py": "python", "postgres": "postgresql", "k8s": "kubernetes",
    "ml": "machine learning", "genai": "generative ai", "gen ai": "generative ai",
    "llms": "llm", "large language models": "llm", "large language model": "llm",
    "retrieval augmented generation": "rag", "retrieval-augmented generation": "rag",
    "sklearn": "scikit-learn", "scikit learn": "scikit-learn", "tf": "tensorflow",
    "amazon web services": "aws", "gcp": "google cloud", "google cloud platform": "google cloud",
    "fast api": "fastapi", "reactjs": "react", "react.js": "react", "vuejs": "vue",
    "vue.js": "vue", "golang": "go", "c sharp": "c#", "cicd": "ci/cd", "ci cd": "ci/cd",
    "nlp": "natural language processing", "dl": "deep learning", "rest": "rest api",
    "restful apis": "rest api", "restful api": "rest api", "rest apis": "rest api",
    "mongo": "mongodb", "github actions": "github actions", "lang chain": "langchain",
    "lang graph": "langgraph", "openai api": "openai", "huggingface": "hugging face",
}


def norm(s: str) -> str:
    s = (s or "").lower().strip()
    s = re.sub(r"\(.*?\)", "", s)           # drop "(optional)" style notes
    s = re.sub(r"[^\w\s\.\+#/\-]", " ", s)  # keep + # . / - (c++, c#, node.js, ci/cd)
    s = re.sub(r"\s+", " ", s).strip()
    return ALIASES.get(s, s)


def _word_in(needle: str, haystack: str) -> bool:
    if not needle:
        return False
    return re.search(r"(?<![\w])" + re.escape(needle) + r"(?![\w])", haystack) is not None


def match_skill(name: str, resume_skills: set[str], resume_text: str) -> tuple[str, str]:
    """Return (status, matched_with). status: matched | partial | missing."""
    n = norm(name)
    if n in resume_skills:
        return "matched", n
    for r in resume_skills:
        if len(n) >= 4 and len(r) >= 4 and SequenceMatcher(None, n, r).ratio() >= 0.88:
            return "matched", r
        if _word_in(n, r):          # JD "machine learning" inside resume "applied machine learning"
            return "matched", r
    # evidence anywhere in the resume body (experience / project bullets)
    text = resume_text.lower()
    if _word_in(n, text):
        return "matched", "mentioned in resume text"
    for r in resume_skills:
        if len(r) >= 3 and _word_in(r, n):   # resume "sql" vs JD "sql databases" -> related
            return "partial", r
    return "missing", ""


def priority_for(requirement: str, mentions: int, status: str) -> str | None:
    """High/Medium/Low only applies to gaps (missing or partial).

    High   : required skill that is missing, OR any missing skill repeated 3+ times
    Medium : required but only partially covered, OR preferred skill mentioned 2+ times
    Low    : preferred / nice-to-have mentioned once (or partially covered)
    """
    if status == "matched":
        return None
    required = requirement == "required"
    if status == "missing":
        if required or mentions >= 3:
            return "high"
        return "medium" if mentions >= 2 else "low"
    # partial
    if required:
        return "medium"
    return "low"


def compare(jd_skills: list[dict], resume_skills: list[str], resume_text: str) -> list[dict]:
    rs = {norm(s) for s in resume_skills if s and s.strip()}
    out = []
    seen = set()
    for s in jd_skills:
        key = norm(s["name"])
        if key in seen:
            continue
        seen.add(key)
        status, with_ = match_skill(s["name"], rs, resume_text)
        out.append({
            **s,
            "mentions": max(1, int(s.get("mentions") or 1)),
            "status": status,
            "matched_with": with_,
            "priority": priority_for(s["requirement"], max(1, int(s.get("mentions") or 1)), status),
        })
    order = {"high": 0, "medium": 1, "low": 2, None: 3}
    out.sort(key=lambda x: (order[x["priority"]], x["requirement"] != "required", -x["mentions"]))
    return out


def match_score(results: list[dict]) -> int:
    """Weighted coverage 0-100. Required skills count 3x (4x if repeated 3+ times)."""
    total = got = 0.0
    for r in results:
        w = 3 if r["requirement"] == "required" else 1
        if r["mentions"] >= 3:
            w += 1
        total += w
        got += w * {"matched": 1.0, "partial": 0.5, "missing": 0.0}[r["status"]]
    return round(100 * got / total) if total else 0
