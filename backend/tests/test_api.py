import io

from app import config
from tests.conftest import CV, JD, make_user


# ---------- auth ----------
def test_register_login_me(client):
    h, email = make_user(client, org="Globex")
    me = client.get("/api/me", headers=h).json()
    assert me["email"] == email and me["role"] == "owner"
    assert me["tenant"]["name"] == "Globex" and me["tenant"]["plan"] == "free"
    r = client.post("/api/auth/login", json={"email": email, "password": "supersecret1"})
    assert r.status_code == 200 and r.json()["access_token"]


def test_password_rules_and_duplicate_email(client):
    bad = client.post("/api/auth/register", json={"email": "short@example.com", "password": "abc"})
    assert bad.status_code == 422
    h, email = make_user(client)
    dup = client.post("/api/auth/register", json={"email": email, "password": "supersecret1"})
    assert dup.status_code == 409


def test_login_failures_and_throttle(client):
    _, email = make_user(client)
    for _ in range(8):
        assert client.post("/api/auth/login", json={"email": email, "password": "wrong-pass"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": email, "password": "supersecret1"}).status_code == 429


def test_auth_required(client):
    for method, path in [("get", "/api/me"), ("get", "/api/analyses"), ("post", "/api/analyses"), ("get", "/api/org")]:
        assert getattr(client, method)(path).status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


# ---------- analysis flow ----------
def test_analysis_flow(client, user):
    r = client.post("/api/analyses", headers=user, json={"job_description": JD, "resume_text": CV, "save_resume": True})
    assert r.status_code == 201, r.text
    a = r.json()
    res = a["result"]
    names = {s["name"]: s for s in res["skills"]}
    assert names["Python"]["status"] == "matched"
    assert names["Kubernetes"]["status"] == "missing" and names["Kubernetes"]["priority"] == "high"
    assert names["MLflow"]["priority"] == "low"
    assert res["summary"]["high"] >= 1 and 0 <= a["score"] <= 100

    # saved resume is reused when resume_text is omitted
    assert client.get("/api/me", headers=user).json()["resume_text"].startswith("Sarjun")
    assert client.post("/api/analyses", headers=user, json={"job_description": JD}).status_code == 201

    lst = client.get("/api/analyses", headers=user).json()
    assert len(lst) == 2 and lst[0]["id"] > lst[1]["id"]

    # tailored resume + docx
    assert client.get(f"/api/analyses/{a['id']}/resume.docx", headers=user).status_code == 404
    t = client.post(f"/api/analyses/{a['id']}/resume", headers=user)
    assert t.status_code == 201 and t.json()["resume"]["name"]
    assert client.get(f"/api/analyses/{a['id']}", headers=user).json()["resume"] is not None
    d = client.get(f"/api/analyses/{a['id']}/resume.docx", headers=user)
    assert d.status_code == 200 and d.content[:2] == b"PK"

    assert client.delete(f"/api/analyses/{a['id']}", headers=user).status_code == 204
    assert client.get(f"/api/analyses/{a['id']}", headers=user).status_code == 404


def test_validation(client, user):
    assert client.post("/api/analyses", headers=user, json={"job_description": "too short", "resume_text": CV}).status_code == 400
    assert client.post("/api/analyses", headers=user, json={"job_description": JD}).status_code == 400   # no resume anywhere


def test_upload(client, user):
    r = client.post("/api/upload", headers=user, files={"file": ("cv.txt", io.BytesIO(CV.encode()), "text/plain")})
    assert r.status_code == 200 and "Sarjun" in r.json()["text"]
    assert client.post("/api/upload", headers=user, files={"file": ("cv.exe", io.BytesIO(b"x" * 50), "x/y")}).status_code == 400
    assert client.post("/api/upload", files={"file": ("cv.txt", io.BytesIO(b"x"), "text/plain")}).status_code == 401


# ---------- multi-tenancy ----------
def test_tenant_isolation(client):
    a, _ = make_user(client, org="Org A")
    b, _ = make_user(client, org="Org B")
    created = client.post("/api/analyses", headers=a, json={"job_description": JD, "resume_text": CV}).json()
    aid = created["id"]
    client.post(f"/api/analyses/{aid}/resume", headers=a)
    # another organisation can neither read, tailor, download nor delete it
    assert client.get(f"/api/analyses/{aid}", headers=b).status_code == 404
    assert client.post(f"/api/analyses/{aid}/resume", headers=b).status_code == 404
    assert client.get(f"/api/analyses/{aid}/resume.docx", headers=b).status_code == 404
    assert client.delete(f"/api/analyses/{aid}", headers=b).status_code == 404
    assert client.get("/api/analyses", headers=b).json() == []
    assert client.get(f"/api/analyses/{aid}", headers=a).status_code == 200


def test_members_cannot_see_each_others_data(client):
    owner, _ = make_user(client, org="Team")
    new = client.post("/api/org/members", headers=owner, json={"email": "teammate@example.com", "password": "teampass123"})
    assert new.status_code == 201
    tok = client.post("/api/auth/login", json={"email": "teammate@example.com", "password": "teampass123"}).json()["access_token"]
    member = {"Authorization": "Bearer " + tok}

    aid = client.post("/api/analyses", headers=owner, json={"job_description": JD, "resume_text": CV}).json()["id"]
    assert client.get(f"/api/analyses/{aid}", headers=member).status_code == 404     # same org, different user
    assert client.get("/api/analyses", headers=member).json() == []
    assert client.get("/api/org", headers=member).status_code == 403                  # owner-only
    assert client.post("/api/org/members", headers=member, json={"email": "x@example.com", "password": "teampass123"}).status_code == 403

    org = client.get("/api/org", headers=owner).json()
    assert {m["email"] for m in org["members"]} >= {"teammate@example.com"}
    assert org["runs_used"] == 1 and org["plan"] == "free"
    # shared quota: the member's runs count toward the same organisation
    client.post("/api/analyses", headers=member, json={"job_description": JD, "resume_text": CV})
    assert client.get("/api/org", headers=owner).json()["runs_used"] == 2


# ---------- quota & plans ----------
def test_quota_and_plan_upgrade(client, monkeypatch):
    monkeypatch.setitem(config.PLANS["free"], "runs", 2)
    h, _ = make_user(client, org="Quota Co")
    body = {"job_description": JD, "resume_text": CV}
    assert client.post("/api/analyses", headers=h, json=body).status_code == 201
    assert client.post("/api/analyses", headers=h, json=body).status_code == 201
    blocked = client.post("/api/analyses", headers=h, json=body)
    assert blocked.status_code == 402 and "Upgrade" in blocked.json()["detail"]

    tid = client.get("/api/me", headers=h).json()["tenant"]["id"]
    assert client.put(f"/api/admin/tenants/{tid}/plan", json={"plan": "pro"}).status_code == 404          # no token
    assert client.put(f"/api/admin/tenants/{tid}/plan", json={"plan": "gold"}, headers={"X-Admin-Token": "admin-secret"}).status_code == 400
    ok = client.put(f"/api/admin/tenants/{tid}/plan", json={"plan": "pro"}, headers={"X-Admin-Token": "admin-secret"})
    assert ok.status_code == 200
    assert client.post("/api/analyses", headers=h, json=body).status_code == 201
    assert any(t["id"] == tid for t in client.get("/api/admin/tenants", headers={"X-Admin-Token": "admin-secret"}).json())


# ---------- account deletion ----------
def test_delete_account(client):
    owner, email = make_user(client, org="Bye Inc")
    client.post("/api/analyses", headers=owner, json={"job_description": JD, "resume_text": CV})
    assert client.delete("/api/me", headers=owner).status_code == 204
    assert client.post("/api/auth/login", json={"email": email, "password": "supersecret1"}).status_code == 401
    assert client.get("/api/me", headers=owner).status_code == 401


def test_owner_cannot_delete_while_members_exist(client):
    owner, _ = make_user(client)
    client.post("/api/org/members", headers=owner, json={"email": "m1@example.com", "password": "teampass123"})
    assert client.delete("/api/me", headers=owner).status_code == 400
    mid = [m for m in client.get("/api/org", headers=owner).json()["members"] if m["role"] == "member"][0]["id"]
    assert client.delete(f"/api/org/members/{mid}", headers=owner).status_code == 204
    assert client.delete("/api/me", headers=owner).status_code == 204


# ---------- manual resume editing ----------
def test_edit_resume(client):
    a, _ = make_user(client, org="Edit Co")
    b, _ = make_user(client, org="Other Co")
    aid = client.post("/api/analyses", headers=a, json={"job_description": JD, "resume_text": CV}).json()["id"]
    body = {"job_description": JD}
    assert client.put(f"/api/analyses/{aid}/resume", headers=a, json={}).status_code == 422          # invalid body
    prof = client.post(f"/api/analyses/{aid}/resume", headers=a).json()["resume"]

    prof["summary"] = "  Hand-written summary.  "
    prof["skills"] = ["Python", "", "  FastAPI  "]
    prof["experience"] = [{"title": "AI Engineer", "company": "X", "dates": "2024", "bullets": ["Built RAG", "  ", "Shipped API"]},
                          {"title": "", "company": "", "dates": "", "bullets": []}]          # empty entry is dropped
    r = client.put(f"/api/analyses/{aid}/resume", headers=a, json=prof)
    assert r.status_code == 200 and r.json()["edited"] is True
    saved = r.json()["resume"]
    assert saved["summary"] == "Hand-written summary." and saved["skills"] == ["Python", "FastAPI"]
    assert len(saved["experience"]) == 1 and saved["experience"][0]["bullets"] == ["Built RAG", "Shipped API"]

    # persisted, shown on the analysis, exported to DOCX, and kept the AI notes (changes/warnings)
    got = client.get(f"/api/analyses/{aid}", headers=a).json()["resume"]
    assert got["resume"]["summary"] == "Hand-written summary." and "changes" in got
    import io, docx
    d = docx.Document(io.BytesIO(client.get(f"/api/analyses/{aid}/resume.docx", headers=a).content))
    assert "Hand-written summary." in "\n".join(p.text for p in d.paragraphs)

    # editing is free: no extra usage row was logged
    assert client.get("/api/me", headers=a).json()["tenant"]["runs_used"] == 2        # analyze + tailor only

    # other organisation cannot edit it
    assert client.put(f"/api/analyses/{aid}/resume", headers=b, json=prof).status_code == 404


def test_edit_requires_existing_resume(client, user):
    aid = client.post("/api/analyses", headers=user, json={"job_description": JD, "resume_text": CV}).json()["id"]
    prof = {"name": "A", "headline": "", "email": "", "phone": "", "location": "", "links": [], "summary": "", "skills": [],
            "skill_groups": [], "experience": [], "projects": [], "education": [], "certifications": []}
    assert client.put(f"/api/analyses/{aid}/resume", headers=user, json=prof).status_code == 404


# ---------- resume layout: headline, grouped skills, projects with Tech lines, CGPA, certifications ----------
def test_resume_pattern_is_kept(client, user):
    from pathlib import Path
    sample = (Path(__file__).parent / "sample_resume_pattern.txt").read_text(encoding="utf-8")
    a = client.post("/api/analyses", headers=user, json={"job_description": JD, "resume_text": sample}).json()
    p = a["result"]["profile"]
    assert p["name"] == "JANE DOE" and p["headline"].startswith("AI Engineer | Python")
    assert p["email"] == "jane.doe@example.com" and p["phone"] == "+91 90000 00000" and p["location"] == "Chennai"
    assert p["links"] == ["linkedin.com/in/jane-doe"]
    assert p["summary"].endswith("delivered through projects.") and "\n" not in p["summary"]      # wrapped lines joined
    assert [g["label"] for g in p["skill_groups"]] == ["Technical Skills", "Tools & Technologies"]
    assert "React" in p["skill_groups"][0]["items"] and "Docker" in p["skill_groups"][1]["items"]
    assert p["experience"] == []                                   # project work is NOT turned into jobs
    assert [x["name"] for x in p["projects"]] == ["DocuChat – Document Q&A Assistant", "Shop Front – E-Commerce Platform"]
    assert p["projects"][0]["tech"] == "FastAPI, LangChain, ChromaDB, React"
    assert len(p["projects"][0]["bullets"]) == 2 and p["projects"][0]["bullets"][1].endswith("pytest and Playwright.")
    assert p["education"][0]["dates"] == "2023 – 2026" and "CGPA: 75%" in p["education"][0]["school"]
    assert p["certifications"] == ["Python for Data Analysis – Udemy (2024)", "Power BI Basics – Example Academy (2025)"]

    # tailored resume keeps the structure, and the DOCX uses the same layout
    t = client.post(f"/api/analyses/{a['id']}/resume", headers=user).json()["resume"]
    assert t["experience"] == [] and len(t["projects"]) == 2 and t["headline"] == p["headline"]
    assert [g["label"] for g in t["skill_groups"]] == ["Technical Skills", "Tools & Technologies"]
    import io, docx
    d = docx.Document(io.BytesIO(client.get(f"/api/analyses/{a['id']}/resume.docx", headers=user).content))
    text = "\n".join(x.text for x in d.paragraphs)
    assert "PROJECT EXPERIENCE" in text and "Tech: FastAPI, LangChain, ChromaDB, React" in text
    assert "Technical Skills: " in text and "EXPERIENCE\n" not in text.replace("PROJECT EXPERIENCE", "")


def test_old_stored_profiles_still_work(client, user):
    """Rows saved before headline/skill_groups/tech existed must still load, tailor and edit."""
    from app.db import SessionLocal
    from app.models import Analysis
    aid = client.post("/api/analyses", headers=user, json={"job_description": JD, "resume_text": CV}).json()["id"]
    db = SessionLocal()
    a = db.get(Analysis, aid)
    old = {k: v for k, v in a.result["profile"].items() if k not in ("headline", "skill_groups")}
    old["projects"] = [{"name": "Old project", "bullets": ["did a thing"]}]
    a.result = {**a.result, "profile": old}
    db.commit(); db.close()
    d = client.get(f"/api/analyses/{aid}", headers=user).json()
    assert d["result"]["profile"]["headline"] == "" and d["result"]["profile"]["projects"][0]["tech"] == ""
    assert client.post(f"/api/analyses/{aid}/resume", headers=user).status_code == 201
