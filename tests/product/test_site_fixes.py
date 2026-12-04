"""Regressions found by cross-checking the web app against the engineering core (5 Dec)."""
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from equiva import config, db, llm
from equiva.agents import spec_intel

SPEC = "data/demo/spec_alpha.pdf"
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def client(no_llm, mem_db):
    from equiva.api.main import app
    return TestClient(app)


def test_unmarked_design_data_is_mandatory_and_marked_items_are_not(no_llm):
    by = {r.key: r for r in spec_intel.extract(SPEC)["requirements"]}
    assert by["static_pressure"].mandatory          # spec 5.1, unmarked design data (ground truth: mandatory)
    assert by["static_pressure"].conflict           # Rev A 300 vs Rev B 350 still flagged
    assert not by["max_footprint"].mandatory        # "(preferred)"
    assert not by["existing_pump_flow"].mandatory   # "(informative)"
    assert by["duty_flow"].mandatory


def test_unknown_case_or_candidate_is_404_not_500(client):
    b = client.post("/api/demo/reset").json()
    client.post("/api/cases/case_chwp001/extract", json={"document_id": b["spec_document_id"], "force_fixture": True})
    client.post("/api/cases/case_chwp001/discover")
    h ={"X-Demo-Role": "ENGINEER", "X-Demo-User": "t"}
    assert client.get("/api/cases/nope/audit").status_code == 404
    assert client.post("/api/cases/case_chwp001/candidates/cfg_C/clarification", headers=h).status_code == 404
    assert client.post("/api/cases/case_chwp001/candidates/nope/modification/simulate", json={}).status_code == 404
    assert client.get("/api/cases/case_chwp001/candidates/nope/envelope").status_code == 404
    assert client.get("/api/cases/case_chwp001/candidates/case_chwp001_cfg_C/envelope").status_code == 200


def test_replayed_model_output_is_labelled_cached_not_live(monkeypatch, tmp_path):
    """No API key + a recorded Gemini response in the cache -> mode CACHED, never LIVE."""
    cache = tmp_path / "llm_cache"
    shutil.copytree(ROOT / ".llm_cache", cache)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "GEMINI_MODEL", "gemini-2.5-flash")
    monkeypatch.setattr(llm, "CACHE_DIR", cache)
    out = spec_intel.extract(SPEC)
    if out["mode"] == "FIXTURE":
        pytest.skip("no recorded response matches the current prompt")
    assert out["mode"] == "CACHED"
    by = {r.key: r for r in out["requirements"]}
    assert by["static_pressure"].mandatory
