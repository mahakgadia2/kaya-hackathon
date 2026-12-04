import pytest

from equiva import config, db, llm


@pytest.fixture
def no_llm(monkeypatch, tmp_path):
    """Offline + deterministic: no API key and an empty LLM cache -> every agent runs in FIXTURE mode."""
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path / "llm_cache")
    yield


@pytest.fixture
def mem_db():
    eng = db.get_engine("sqlite://")
    db.set_engine(eng)
    yield eng


@pytest.fixture
def demo_case(no_llm, mem_db):
    """Steps 1-7 of the demo in FIXTURE mode: case, extraction, discovery, submittals, verification, RFQs sent,
    replies received (day 2)."""
    from equiva.workflow import orchestrator as o
    b = o.bootstrap_demo()
    cid = b["case_id"]
    o.run_extraction(cid, b["spec_document_id"], force_fixture=True)
    o.run_discovery(cid)
    o.review_submittals(cid, force_fixture=True)
    o.verify_candidates(cid)
    for r in o.draft_rfqs(cid):
        o.approve_and_send(cid, r, "demo-proc", "PROCUREMENT")
    adv = o.advance_clock(cid, 2, force_fixture=True)
    return {"case_id": cid, "boot": b, "advance": adv}
