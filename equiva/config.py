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


# Private deployment (T5): EQUIVA_LLM_PROVIDER=ollama sends the language steps to a local Ollama server instead of
# Gemini (no document leaves the machine). Default "gemini" keeps the original behaviour.
LLM_PROVIDER = os.environ.get("EQUIVA_LLM_PROVIDER", "gemini").strip().lower() or "gemini"
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").strip().rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "").strip()


def llm_model() -> str:
    """The model name used for cache keys and logs. Ollama models are prefixed so they never share Gemini's cache."""
    if LLM_PROVIDER == "ollama":
        return f"ollama:{OLLAMA_MODEL}" if OLLAMA_MODEL else "unset"
    return GEMINI_MODEL or "unset"


def llm_available() -> bool:
    if LLM_PROVIDER == "ollama":
        return bool(OLLAMA_MODEL)
    return bool(GEMINI_API_KEY and GEMINI_MODEL)
