"""Spec §15: the 21-step synthetic demonstration, end to end through the REST API (FIXTURE mode, offline).

Expected numbers are closed-form: Q = sqrt(H0 / (a + K)).
"""
import math

import pytest
from fastapi.testclient import TestClient

from equiva import config, db, llm


def Q(h0, a, k):
    return math.sqrt(h0 / (a + k))


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path / "cache")
    db.set_engine(db.get_engine("sqlite://"))
    from equiva.api.main import app
    return TestClient(app)


def h(role):
    return {"X-Demo-Role": role, "X-Demo-User": f"test-{role.lower()}"}


def ops(case, cid):
    c = next(x for x in case["candidates"] if x["id"] == cid)
    return {o["scenario"]: o["q_m3h"] for o in c["engineering"]["operating_points"]}, c


def test_demo_21_steps(client):
    # 1. create case (reset seeds project + case + documents)
    b = client.post("/api/demo/reset").json()
    cid = b["case_id"]
    A, B, C = f"{cid}_cfg_A", f"{cid}_cfg_B", f"{cid}_cfg_C"
    # 2. extract requirements
    r = client.post(f"/api/cases/{cid}/extract", json={"document_id": b["spec_document_id"], "force_fixture": True}).json()
    assert r["mode"] == "FIXTURE" and len(r["scenarios"]) == 3
    # 3. discover candidates
    assert set(client.post(f"/api/cases/{cid}/discover").json()["shortlisted"]) == {"cfg_A", "cfg_B", "cfg_C"}
    client.post(f"/api/cases/{cid}/submittals")
    client.post(f"/api/cases/{cid}/verify")
    # 4-5. RFQs (human approval) + simulated replies
    for rid in client.post(f"/api/cases/{cid}/rfqs/draft").json()["rfq_ids"]:
        assert client.post(f"/api/rfqs/{rid}/approve-send", headers=h("PROCUREMENT")).status_code == 200
    client.post(f"/api/cases/{cid}/sim/advance", json={"days": 2})
    case = client.get(f"/api/cases/{cid}").json()
    assert case["state"] == "ENGINEERING_REVIEW"
    # 6. all pumps satisfy nominal duty
    for x in (A, B, C):
        assert ops(case, x)[0]["Nominal"] == pytest.approx(100.0, abs=0.01)
    # 7-8. high resistance: B fails (90.45 < 91), A and C pass
    assert ops(case, A)[0]["High resistance"] == pytest.approx(Q(55, 0.002, 0.0045), abs=0.01)
    qb = ops(case, B)[0]["High resistance"]
    assert qb == pytest.approx(Q(45, 0.001, 0.0045), abs=0.01) and qb < 91
    assert ops(case, C)[0]["High resistance"] == pytest.approx(Q(65, 0.003, 0.0045), abs=0.01)
    assert ops(case, B)[1]["classification"].endswith("INCOMPATIBLE")
    # 9. C's interface mismatch (undeclared) and missing NPSHr
    sub = {l["requirement_key"]: l for l in ops(case, C)[1]["submittal"]["lines"]}
    assert sub["discharge_orientation"]["compliance"] == "DEVIATES" and sub["npshr_curve"]["compliance"] == "MISSING"
    # manager cannot approve the cheapest, incompatible pump B
    bad = client.post(f"/api/cases/{cid}/approvals", headers=h("MANAGER"),
                      json={"kind": "COMMERCIAL", "decision": "APPROVED", "candidate_id": B})
    assert bad.status_code == 409 and any("FAIL" in x for x in bad.json()["reasons"])
    # 10-11. apply the permitted spool modification and recompute
    sim = client.post(f"/api/cases/{cid}/candidates/{C}/modification/simulate", json={}).json()
    assert sim["evaluation"]["result"]["delta"]["High resistance"]["q_after"] == pytest.approx(Q(65, 0.003, 0.0046), abs=0.01)
    assert client.post(f"/api/cases/{cid}/candidates/{C}/modification/apply", json={}, headers=h("MANAGER")).status_code == 409
    client.post(f"/api/cases/{cid}/candidates/{C}/modification/apply", json={}, headers=h("ENGINEER"))
    # 12-13. clarification to the simulated vendor; reply updates evidence and reverifies
    clr = client.post(f"/api/cases/{cid}/candidates/{C}/clarification", headers=h("ENGINEER")).json()
    client.post(f"/api/rfqs/{clr['rfq_id']}/approve-send", headers=h("ENGINEER"))
    adv = client.post(f"/api/cases/{cid}/sim/advance", json={"days": 1}).json()
    assert adv["processed"][0]["configuration_updated"] is True
    case = client.get(f"/api/cases/{cid}").json()
    qc, c = ops(case, C)
    assert c["configuration_revision"] == 2 and c["classification"].endswith("CONDITIONAL_EQUIVALENT")
    assert qc["Nominal"] == pytest.approx(Q(65, 0.003, 0.0036), abs=0.01)          # 99.24 with spool
    assert qc["Low resistance"] == pytest.approx(Q(65, 0.003, 0.0026), abs=0.01)
    # 14. cost and readiness, from the real PO release day (L27): decisions happen on simulated day 3, so the PO
    # cannot go out before day 3. A: 3 + 35 (quoted 33-37) + 2 install + 1 test = 41.
    # C: max(3 + 14 (quoted 12-16), spool ready day 15) + 3 = 20. Installed C 290,000 vs A 280,000.
    cm = client.post(f"/api/cases/{cid}/commercial").json()
    assert cm["pending"] == []
    ca, cc = cm["candidates"][A], cm["candidates"][C]
    assert ca["installed_cost"]["result"]["installed_total_inr"] == 280000
    assert cc["installed_cost"]["result"]["installed_total_inr"] == 290000
    assert cm["release_day_assumed"] == 3
    assert ca["readiness"]["result"]["ready_day"] == 3 + 35 + 3 and cc["readiness"]["result"]["ready_day"] == max(3 + 14, 15) + 3
    assert cm["leveling"]["result"]["award"]["candidate_id"] == C
    # 15. engineer recommends C (conditional: unsupported analyses still open)
    t = client.post(f"/api/cases/{cid}/approvals", headers=h("ENGINEER"),
                    json={"kind": "TECHNICAL", "decision": "APPROVED", "candidate_id": C, "comments": "recommend C"})
    assert t.status_code == 200, t.json()
    # 16. manager approves expenditure
    m = client.post(f"/api/cases/{cid}/approvals", headers=h("MANAGER"),
                    json={"kind": "COMMERCIAL", "decision": "APPROVED", "candidate_id": C, "comments": "ok"})
    assert m.status_code == 200, m.json()
    client.post(f"/api/cases/{cid}/approvals", headers=h("PROCUREMENT"),
                json={"kind": "PROCUREMENT", "decision": "APPROVED", "candidate_id": C, "comments": "quote verified"})
    assert client.post(f"/api/cases/{cid}/po/draft", headers=h("PROCUREMENT")).status_code == 200
    # 17. an unresolved mandatory technical check blocks release (backend gate)
    rel = client.post(f"/api/cases/{cid}/po/release", headers=h("PROCUREMENT")).json()
    assert rel["released"] is False and any("nozzle" in x.lower() for x in rel["blocking_reasons"])
    # 18. engineer records clearance inputs for every open UNKNOWN + approves the modification
    case = client.get(f"/api/cases/{cid}").json()
    _, c = ops(case, C)
    for k in c["engineering"]["checks"]:
        if k["status"].endswith("UNKNOWN"):
            ref = k["requirement_key"] + (f"@{k['scenario']}" if k["scenario"] else "")
            x = client.post(f"/api/cases/{cid}/approvals", headers=h("ENGINEER"), json={
                "kind": "ENGINEERING_CLEARANCE", "decision": "APPROVED", "candidate_id": C, "check_id": ref,
                "comments": "Synthetic demo clearance: reviewed by responsible engineer"})
            assert x.status_code == 200, x.json()
    assert client.post(f"/api/cases/{cid}/approvals", headers=h("ENGINEER"), json={
        "kind": "MODIFICATION", "decision": "APPROVED", "candidate_id": C, "comments": "spool routing approved"}).status_code == 200
    # 19-20. final approvals hold -> simulated PO released
    rel = client.post(f"/api/cases/{cid}/po/release", headers=h("PROCUREMENT")).json()
    assert rel["released"] is True, rel["blocking_reasons"]
    case = client.get(f"/api/cases/{cid}").json()
    assert case["state"] == "ORDERED_SIMULATED"
    assert any(p["status"] == "RELEASED_SIMULATED" for p in case["purchase_orders"])
    # goods receipt (L23): the delivered unit's nameplate matches the approved configuration revision
    gr = client.post(f"/api/cases/{cid}/delivery/verify", headers=h("PROCUREMENT"), json={"fields": {
        "manufacturer": "DEMO-MFR-CHARLIE", "model": "CHL-HS 100-260", "motor_kw": "15", "voltage_v": "415",
        "frequency_hz": "50", "phases": "3", "speed_rpm": "1450", "full_load_current_a": "27.2"}}).json()
    assert gr["result"] == "CONFORMS" and gr["po_status"] == "RECEIVED_SIMULATED"
    # 21. vendor changes the motor -> approvals voided, case reopened, candidate re-verified at revision 3
    rfq = next(r for r in client.get(f"/api/cases/{cid}/rfqs").json() if r["candidate_id"] == C and r["kind"] == "rfq")
    ev = client.post(f"/api/cases/{cid}/supplier-event", json={"rfq_id": rfq["id"]}).json()
    assert ev and ev[0]["config_change"]["updates"]["motor_kw"] == 18.5
    voided = {v["kind"] for v in ev[0]["impact"]["voided"]}
    assert {"TECHNICAL", "COMMERCIAL", "PROCUREMENT"} <= voided
    case = client.get(f"/api/cases/{cid}").json()
    assert case["state"] in ("ENGINEERING_REVIEW", "MANAGER_APPROVAL_PENDING")
    assert ops(case, C)[1]["configuration_revision"] == 3
    # cost refreshes automatically: 242,000 equipment + 20,000 install/commissioning + 40,000 spool = 302,000,
    # now over the 300,000 budget -> the manager is told, nobody decides on stale numbers
    assert ev[0]["commercial_refreshed"]["installed_total_inr"] == 302000
    assert case["commercial"]["candidates"][C]["installed_cost"]["result"]["installed_total_inr"] == 302000
    notes = client.get(f"/api/notifications?role=MANAGER&case_id={cid}").json()
    assert any("over the INR 300,000 budget" in n["message"] for n in notes)
    # the dossier renders from persisted records
    assert client.get(f"/api/cases/{cid}/dossier.html").status_code == 200
