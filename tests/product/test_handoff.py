"""L35 order handoff: Equiva says exactly what may be ordered (or why not); the buying agent places the order.

Walks the synthetic demo through the REST API (FIXTURE mode, offline) and checks each handoff state:
BLOCKED (no order lines) -> READY (exact configuration, clauses, decide-by day) -> ALREADY_ORDERED -> CHANGED_AFTER_ORDER.
"""
import pytest
from fastapi.testclient import TestClient

from equiva import config, db, llm


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path / "cache")
    db.set_engine(db.get_engine("sqlite://"))
    from equiva.api.main import app
    return TestClient(app)


def h(role):
    return {"X-Demo-Role": role, "X-Demo-User": f"test-{role.lower()}"}


def _hand(client, cid):
    r = client.get(f"/api/cases/{cid}/order-handoff")
    assert r.status_code == 200, r.text
    return r.json()


def _to_quotes_and_spool(client):
    b = client.post("/api/demo/reset").json()
    cid = b["case_id"]
    client.post(f"/api/cases/{cid}/extract", json={"document_id": b["spec_document_id"], "force_fixture": True})
    client.post(f"/api/cases/{cid}/discover")
    client.post(f"/api/cases/{cid}/submittals")
    client.post(f"/api/cases/{cid}/verify")
    for rid in client.post(f"/api/cases/{cid}/rfqs/draft").json()["rfq_ids"]:
        client.post(f"/api/rfqs/{rid}/approve-send", headers=h("PROCUREMENT"))
    client.post(f"/api/cases/{cid}/sim/advance", json={"days": 2})
    C = f"{cid}_cfg_C"
    client.post(f"/api/cases/{cid}/candidates/{C}/modification/apply", json={}, headers=h("ENGINEER"))
    clr = client.post(f"/api/cases/{cid}/candidates/{C}/clarification", headers=h("ENGINEER")).json()
    client.post(f"/api/rfqs/{clr['rfq_id']}/approve-send", headers=h("ENGINEER"))
    client.post(f"/api/cases/{cid}/sim/advance", json={"days": 1})
    return cid, C


def test_handoff_lifecycle(client):
    cid, C = _to_quotes_and_spool(client)

    # nothing recommended yet -> blocked, nothing to order
    x = _hand(client, cid)
    assert x["status"] == "BLOCKED" and x["ready_to_order"] is False and x["order"] is None

    # the supplier only reports stock: procurement asks for a written hold (ven_3 confirms to day 8, HOLD-S3-0117)
    hold = client.post(f"/api/cases/{cid}/candidates/{C}/hold", headers=h("PROCUREMENT")).json()
    client.post(f"/api/rfqs/{hold['rfq_id']}/approve-send", headers=h("PROCUREMENT"))
    client.post(f"/api/cases/{cid}/sim/advance", json={"days": 1})

    client.post(f"/api/cases/{cid}/commercial")
    for role, kind in (("ENGINEER", "TECHNICAL"), ("MANAGER", "COMMERCIAL"), ("PROCUREMENT", "PROCUREMENT")):
        r = client.post(f"/api/cases/{cid}/approvals", headers=h(role),
                        json={"kind": kind, "decision": "APPROVED", "candidate_id": C, "comments": "ok"})
        assert r.status_code == 200, r.json()
    assert client.post(f"/api/cases/{cid}/po/draft", headers=h("PROCUREMENT")).status_code == 200

    # approvals recorded but the nozzle-load check is still UNKNOWN -> blocked, and it is the engineer's move
    x = _hand(client, cid)
    assert x["status"] == "BLOCKED" and x["order"] is None
    assert any("nozzle" in r.lower() for r in x["blocking_reasons"])
    assert "ENGINEER" in [s["role"] for s in x["next_steps"]]
    # timing is carried even while blocked (no order lines): the written hold ends on day 8, before quote validity
    assert x["deadlines"]["decide_by_day"] == 8
    from equiva.reports import memo
    html = memo.render_memo(cid)
    assert "not orderable yet" in html and "Decide by day 8" in html

    case = client.get(f"/api/cases/{cid}").json()
    c = next(k for k in case["candidates"] if k["id"] == C)
    for k in c["engineering"]["checks"]:
        if k["status"].endswith("UNKNOWN"):
            ref = k["requirement_key"] + (f"@{k['scenario']}" if k["scenario"] else "")
            client.post(f"/api/cases/{cid}/approvals", headers=h("ENGINEER"), json={
                "kind": "ENGINEERING_CLEARANCE", "decision": "APPROVED", "candidate_id": C, "check_id": ref,
                "comments": "Synthetic demo clearance"})
    client.post(f"/api/cases/{cid}/approvals", headers=h("ENGINEER"),
                json={"kind": "MODIFICATION", "decision": "APPROVED", "candidate_id": C, "comments": "spool ok"})

    # every gate passes -> the exact order package
    x = _hand(client, cid)
    assert x["status"] == "READY" and x["ready_to_order"] is True, x.get("blocking_reasons")
    o = x["order"]
    code = "CHL-HS100-260/IMP262/1450/15kW/415V50Hz/SIDE"
    assert o["item"]["configuration_code"] == code and o["item"]["locked_fields"]["motor_kw"] == 15
    assert o["supplier"]["contact_email"].endswith(".demo.invalid")
    assert o["price"]["unit_price_inr"] == 230000
    assert o["reservation"]["status"] == "HOLD_CONFIRMED" and o["reservation"]["reference"] == "HOLD-S3-0117"
    assert any(code in cl for cl in x["po_clauses"]) and any("written approval" in cl for cl in x["po_clauses"])
    assert any("HOLD-S3-0117" in cl for cl in x["po_clauses"])
    # decide-by = the earliest of quote validity and the written hold (day 8), whichever comes first
    d = x["deadlines"]
    expected = min(day for day in (o["quote"]["valid_until_day"], 8) if day is not None)
    assert d["decide_by_day"] == expected
    assert any("discharge_spool" in s for s in x["internal_conditions"])
    assert any(s.startswith("Accepted on engineering clearance") for s in x["internal_conditions"])
    assert x["goods_receipt"]["approved_configuration"]["motor_kw"] == 15
    assert {a["kind"] for a in x["approvals"]} >= {"TECHNICAL", "COMMERCIAL", "PROCUREMENT", "MODIFICATION"}
    assert "never" in x["label"] and "SIMULATED" in x["label"]
    # the dossier (JSON over MCP, and HTML) carries the same handoff and the reservation evidence
    dj = client.get(f"/api/cases/{cid}/dossier.json").json()
    assert dj["order_handoff"]["status"] == "READY" and dj["order_handoff"]["deadlines"]["decide_by_day"] == 8
    dh = client.get(f"/api/cases/{cid}/dossier.html").text
    assert "Order handoff" in dh and "HOLD-S3-0117" in dh and "Decide by day <b>8</b>" in dh

    # the order goes out -> do not order again
    assert client.post(f"/api/cases/{cid}/po/release", headers=h("PROCUREMENT")).json()["released"] is True
    x = _hand(client, cid)
    assert x["status"] == "ALREADY_ORDERED" and x["ready_to_order"] is False and x["po_id"]

    # supplier swaps the motor after the order -> changed, nothing to order, amend through engineering
    rfq = next(r for r in client.get(f"/api/cases/{cid}/rfqs").json() if r["candidate_id"] == C and r["kind"] == "rfq")
    client.post(f"/api/cases/{cid}/supplier-event", json={"rfq_id": rfq["id"]})
    x = _hand(client, cid)
    assert x["status"] == "CHANGED_AFTER_ORDER" and x["order"] is None
    assert x["changes_since_order"]["motor_kw"] == {"ordered": 15, "now_offered": 18.5}
    assert any("second order" in m for s in x["next_steps"] for m in s["must_resolve"])


def test_handoff_mcp_tool_envelope(client):
    from equiva.mcp_server import TOOLS
    from equiva.services import product_svc
    assert product_svc.prepare_order_handoff in TOOLS
    b = client.post("/api/demo/reset").json()
    r = product_svc.prepare_order_handoff(b["case_id"])
    assert r.status.value == "NEEDS_HUMAN" and r.requires_human_review and r.result["order"] is None
    assert any(f.severity == "blocking" for f in r.findings)
    assert product_svc.prepare_order_handoff("no_such_case").status.value == "ERROR"
