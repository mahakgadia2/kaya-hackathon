"""Stress-test slider: worst-day flow as the system's resistance is scaled, and the margin before each pump fails.

Expected values are closed form (CLAUDE.md demo case): Q = sqrt(H0 / (a + K)); the pump drops below Q_min when
K > H0 / Q_min^2 - a. Worst day: K = 0.0045, allowed 91-105 m3/h. Spool adds 0.0001 to C's K.
"""
import math

import pytest
from fastapi.testclient import TestClient

from equiva import config, db, llm

PUMPS = {"A": (55, 0.002), "B": (45, 0.001), "C": (65, 0.003)}
K, QMIN, SPOOL = 0.0045, 91.0, 0.0001


def margin_pct(h0, a, dk=0.0):
    return (((h0 / QMIN ** 2 - a - dk) / K) - 1) * 100


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path / "cache")
    db.set_engine(db.get_engine("sqlite://"))
    from equiva.api.main import app
    return TestClient(app)


def _verified(client):
    b = client.post("/api/demo/reset").json()
    cid = b["case_id"]
    client.post(f"/api/cases/{cid}/extract", json={"document_id": b["spec_document_id"], "force_fixture": True})
    client.post(f"/api/cases/{cid}/discover")
    client.post(f"/api/cases/{cid}/submittals")
    client.post(f"/api/cases/{cid}/verify")
    return cid


def test_sweep_matches_closed_form_and_changes_nothing(client):
    cid = _verified(client)
    before = {c["label"]: c["classification"] for c in client.get(f"/api/cases/{cid}").json()["candidates"]}
    r = client.get(f"/api/cases/{cid}/stress-test")
    assert r.status_code == 200
    x = r.json()
    assert x["available"] and x["scenario"]["name"] == "High resistance"
    assert x["scenario"]["q_min"] == QMIN and 1.0 in x["factors"]
    by = {p["label"].split()[0]: p for p in x["pumps"]}
    for lab, (h0, a) in PUMPS.items():
        p = by[lab]
        assert p["flow_at_worst_day"] == pytest.approx(math.sqrt(h0 / (a + K)), abs=0.01)
        assert p["margin_pct"] == pytest.approx(margin_pct(h0, a), abs=0.05)
        i = x["factors"].index(1.0)
        assert p["flows"][i] == pytest.approx(math.sqrt(h0 / (a + K)), abs=0.01)
    assert by["B"]["margin_pct"] < 0 < by["A"]["margin_pct"] < by["C"]["margin_pct"]   # B already fails
    # a what-if never touches the verdicts
    after = {c["label"]: c["classification"] for c in client.get(f"/api/cases/{cid}").json()["candidates"]}
    assert after == before


def test_applied_spool_is_part_of_the_system(client):
    cid = _verified(client)
    C = f"{cid}_cfg_C"
    h = {"X-Demo-Role": "ENGINEER", "X-Demo-User": "test-engineer"}
    assert client.post(f"/api/cases/{cid}/candidates/{C}/modification/apply", json={}, headers=h).status_code == 200
    c = next(p for p in client.get(f"/api/cases/{cid}/stress-test").json()["pumps"] if p["label"].split()[0] == "C")
    assert c["modification"] == "discharge_spool"
    assert c["flow_at_worst_day"] == pytest.approx(math.sqrt(65 / (0.003 + K + SPOOL)), abs=0.01)   # 92.48
    assert c["margin_pct"] == pytest.approx(margin_pct(65, 0.003, SPOOL), abs=0.05)                 # about +5.5 %


def test_unknown_case_is_404(client):
    assert client.get("/api/cases/nope/stress-test").status_code == 404
