"""EQUIVA_LLM_CACHE=off must stop the recorded-output replay (so a user's own key is really exercised) and must
not write cache entries. No live model is called: the key stays blank (tests/conftest.py)."""
import json

import pytest
from pydantic import BaseModel

from equiva import config, llm


class _S(BaseModel):
    v: int


def _seed(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(config, "GEMINI_MODEL", "test-model")
    key = llm._cache_key("test-model", llm.UNTRUSTED_SYSTEM, "p", _S, [])
    (tmp_path / f"{key}.json").write_text(json.dumps({"model": "test-model", "parsed": {"v": 7}}), encoding="utf-8")


def test_cache_on_replays_recorded_output(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    monkeypatch.setattr(config, "LLM_CACHE_ON", True)
    out, meta = llm.generate_json("p", _S)
    assert out.v == 7 and meta.cached


def test_cache_off_skips_replay(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    monkeypatch.setattr(config, "LLM_CACHE_ON", False)
    with pytest.raises(llm.LLMUnavailable):       # no key in tests, and the recorded entry is ignored
        llm.generate_json("p", _S)
    assert len(list(tmp_path.glob("*.json"))) == 1
