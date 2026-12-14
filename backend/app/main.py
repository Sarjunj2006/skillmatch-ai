import logging
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import models  # noqa: F401  (registers tables)
from .db import Base, engine
from .routers import admin, analyses, auth, org
from .services import get_llm

logging.basicConfig(level=logging.INFO)

# Creates tables on first run. Before changing models in production, add Alembic migrations.
Base.metadata.create_all(engine)

app = FastAPI(title="SkillMatch AI", version="1.0.0")
for r in (auth.router, analyses.router, org.router, admin.router):
    app.include_router(r)


@app.get("/api/health")
def health():
    llm = get_llm()
    return {"ok": True, "mode": llm.mode, "models": {"fast": llm.fast, "smart": llm.smart}}


# ---- serve the built React app (frontend/dist) from the same origin ----
DIST = Path(os.getenv("FRONTEND_DIST") or Path(__file__).resolve().parents[2] / "frontend" / "dist").resolve()
if (DIST / "index.html").exists():
    if (DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        f = (DIST / path).resolve()
        if path and f.is_file() and DIST in f.parents:     # never serve files outside dist
            return FileResponse(f)
        return FileResponse(DIST / "index.html")          # client-side routes
