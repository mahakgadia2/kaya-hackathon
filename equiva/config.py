"""Settings loaded from .env (all optional)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(REPO_ROOT / ".env")

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "").strip()
LIVE_EMAIL_ENABLED = os.environ.get("LIVE_EMAIL_ENABLED", "false").lower() == "true"
LIVE_EMAIL_ALLOWLIST = [e.strip() for e in os.environ.get("LIVE_EMAIL_ALLOWLIST", "").split(",") if e.strip()]
DEMO_DIR = REPO_ROOT / "data" / "demo"


def llm_available() -> bool:
    return bool(GEMINI_API_KEY and GEMINI_MODEL)
