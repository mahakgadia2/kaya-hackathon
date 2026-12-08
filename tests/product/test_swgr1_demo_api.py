"""SWGR-1 on the website: GET /api/demo/swgr1 shows the same verdicts JUDGES.md promises.

Expected values are worked out by hand: B's main breaker is 80 %-rated, so with the partner side out it carries
1.25 x 1750 A = 2187.5 A against a 2000 A frame -> INCOMPATIBLE; A is DIRECT; C needs a top-entry pull section ->
CONDITIONAL. Read-only: nothing is written to the case database.
"""
import pytest
from fastapi.testclient import TestClient

from equiva import config, db


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    db.set_engine(db.get_engine("sqlite://"))
    from equiva.api.main import app
    return TestClient(app)


def test_swgr1_demo_verdicts_and_labels(client):
    r = client.get("/api/demo/swgr1")
    assert r.status_code == 200
    d = r.json()
    by = {c["key"]: c for c in d["candidates"]}
    assert by["A"]["verdict"] == "DIRECT_EQUIVALENT"
    assert by["B"]["verdict"] == "INCOMPATIBLE"
    assert by["C"]["verdict"] == "CONDITIONAL_EQUIVALENT"
    duty = 1.25 * 1750
    assert any(f"{duty:g} A" in b and "2000 A" in b for b in by["B"]["blocking"])       # 2187.5 A > 2000 A
    assert by["B"]["configuration"]["main_breaker_100pct_rated"] is False
    assert by["C"]["repair"] is not None
    # the analyses Equiva does not do stay UNKNOWN for every candidate
    for c in d["candidates"]:
        unknown = {k["requirement_key"] for k in c["checks"] if str(k["status"]).endswith("UNKNOWN")}
        assert {"protection_coordination", "arc_flash"} <= unknown
    # supplier prequalification is shown, never decided by the page
    assert {c["supplier"]["overall"] for c in d["candidates"]} <= {"pass", "review", "fail", "not_run"}
    assert d["leadtime_prior"]["source"].startswith("https://")
    assert "SYNTHETIC" in d["label"]
    assert d["requirements"]["required_bus_a"] == 2000 and d["requirements"]["required_sccr_ka"] == 65


def test_swgr1_demo_is_read_only(client):
    before = client.get("/api/projects").json()
    client.get("/api/demo/swgr1")
    assert client.get("/api/projects").json() == before
