"""Suite-wide guard: tests never reach a live model, even when a developer's .env holds a real key.

Three layers:
1. The process environment gets GEMINI_API_KEY="" before equiva.config is imported. python-dotenv never overrides
   a variable that is already set, so .env cannot bring the key back, and every subprocess inherits the blank
   (the MCP stdio server too: equiva.mcp_server.stdio_server_params passes GEMINI_* through).
2. config.GEMINI_API_KEY is blanked for every test. Tests that need a key-present code path set a dummy value
   themselves with monkeypatch.
3. The run fails if any test added a file to .llm_cache/. A cache entry is only written after a live call, so this
   catches a leak that layers 1–2 missed. It happened once (5 Dec), when a subprocess re-read .env.
"""
import os

os.environ["GEMINI_API_KEY"] = ""          # before any equiva import (layer 1)

from pathlib import Path  # noqa: E402

import pytest  # noqa: E402

from equiva import config  # noqa: E402

_CACHE = Path(__file__).resolve().parents[1] / ".llm_cache"


def _cache_files() -> set[str]:
    return {p.name for p in _CACHE.glob("*.json")} if _CACHE.exists() else set()


@pytest.fixture(autouse=True)
def _never_call_a_live_model(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    yield


@pytest.fixture(autouse=True, scope="session")
def _no_new_llm_cache_entries():
    before = _cache_files()
    yield
    added = sorted(_cache_files() - before)
    assert not added, (f"tests wrote {len(added)} new .llm_cache entries ({', '.join(added[:3])}...): "
                       "some test reached a live model")
