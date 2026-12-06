"""Settings loaded from .env (all optional)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(REPO_ROOT / ".env")

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "").strip()
# EQUIVA_LLM_CACHE=off: neither replay nor write .llm_cache/, so every language step calls the configured model
# (use it to test your own key on the demo inputs, whose recorded outputs would otherwise be replayed).
LLM_CACHE_ON = os.environ.get("EQUIVA_LLM_CACHE", "on").strip().lower() != "off"
LIVE_EMAIL_ENABLED = os.environ.get("LIVE_EMAIL_ENABLED", "false").lower() == "true"
LIVE_EMAIL_ALLOWLIST = [e.strip() for e in os.environ.get("LIVE_EMAIL_ALLOWLIST", "").split(",") if e.strip()]
DEMO_DIR = REPO_ROOT / "data" / "demo"


def llm_available() -> bool:
    return bool(GEMINI_API_KEY and GEMINI_MODEL)
