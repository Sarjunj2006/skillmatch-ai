import itertools
import os
import tempfile

# Must be set before the app is imported.
_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["DEMO_MODE"] = "1"
os.environ["SECRET_KEY"] = "test-secret-key-test-secret-key-test"
os.environ["ADMIN_TOKEN"] = "admin-secret"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.security import throttle  # noqa: E402

JD = """AI Engineer - Acme Labs
Requirements:
- 2+ years of Python and FastAPI experience
- Hands-on with RAG, LLM applications, LangChain and vector databases (pgvector or Pinecone)
- Strong SQL and PostgreSQL skills; REST API design
- Docker and AWS deployment experience
- Kubernetes in production
- Kubernetes operators are a plus
Nice to have:
- MLflow, Terraform
"""
CV = """Sarjun J
sarjun@example.com | +91 98765 43210
Summary: AI engineer building RAG and LLM apps.
Skills: Python, FastAPI, LangChain, LangGraph, PostgreSQL, Git, GitHub, Docker, SQL, LLM, RAG
Projects:
RAG Reliability Platform - built retrieval pipeline with FastAPI and LangChain
"""
_n = itertools.count(1)


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _reset_throttle():
    throttle.fails.clear()


def make_user(client, org="Acme", password="supersecret1"):
    """Register a new owner (new organisation) and return (headers, email)."""
    email = f"user{next(_n)}@example.com"
    r = client.post("/api/auth/register", json={"email": email, "password": password, "org_name": org})
    assert r.status_code == 201, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}, email


@pytest.fixture
def user(client):
    return make_user(client)[0]
