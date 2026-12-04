"""FastAPI app: REST API + static frontend. OWNER: Mahak.

Run: uvicorn equiva.api.main:app --reload --port 8000   then open http://127.0.0.1:8000
REST and MCP call the SAME functions in equiva/services (no duplicated business logic).
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from equiva.config import REPO_ROOT, llm_available
from equiva.db import get_engine

app = FastAPI(title="Equiva API", version="0.1.0",
              description="Proof Before Procurement - engineering-aware equipment substitution (hackathon prototype).")


@app.on_event("startup")
def _startup() -> None:
    get_engine()


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "llm_mode": "LIVE" if llm_available() else "FIXTURE",
            "note": "Demo role switcher is not authentication. All demo data is synthetic."}


app.mount("/", StaticFiles(directory=REPO_ROOT / "frontend", html=True), name="frontend")
