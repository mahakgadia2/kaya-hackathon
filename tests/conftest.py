"""Suite-wide guard: tests never reach a live model, even when a developer's .env holds a real key.

Tests that need a key-present code path set a dummy value themselves with monkeypatch.
"""
import pytest

from equiva import config


@pytest.fixture(autouse=True)
def _never_call_a_live_model(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    yield
