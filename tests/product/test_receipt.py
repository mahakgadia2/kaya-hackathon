"""L23 goods-receipt check: delivered nameplate vs the configuration the released PO approved."""
import pytest

from equiva import db
from equiva.agents import receipt
from equiva.services import product_svc

APPROVED = {"manufacturer": "DEMO-MFR-CHARLIE [SYNTHETIC]", "model": "CHL-HS 100-260", "motor_kw": 15.0,
            "voltage_v": 415, "frequency_hz": 50, "phases": 3, "speed_rpm": 1450, "full_load_current_a": 27.2,
            "configuration_code": "CHL-HS100-260/IMP262/1450/15kW/415V50Hz/SIDE"}
PLATE_OK = {"manufacturer": "DEMO-MFR-CHARLIE", "model": "CHL-HS 100-260", "motor_kw": "15 kW", "voltage_v": "415 V",
            "frequency_hz": "50", "phases": "3", "speed_rpm": "1450", "full_load_current_a": "27.5 A"}


def by(out, f):
    return next(l for l in out["lines"] if l["field"] == f)


def test_matching_unit_conforms_within_tolerances():
    out = receipt.check(APPROVED, PLATE_OK)        # FLA 27.5 vs 27.2 is within 5 %
    assert out["result"] == "CONFORMS" and by(out, "full_load_current_a")["status"] == "PASS"


def test_bigger_motor_is_nonconforming():
    out = receipt.check(APPROVED, {**PLATE_OK, "motor_kw": "18.5 kW", "full_load_current_a": "33.5 A"})
    assert out["result"] == "NONCONFORMING"
    assert by(out, "motor_kw")["status"] == "FAIL" and "18.5" in by(out, "motor_kw")["note"]


def test_unread_critical_field_is_incomplete_not_a_pass():
    plate = {k: v for k, v in PLATE_OK.items() if k != "model"}
    out = receipt.check(APPROVED, plate)
    assert out["result"] == "INCOMPLETE" and by(out, "model")["status"] == "UNKNOWN"


def test_different_manufacturer_fails():
    out = receipt.check(APPROVED, {**PLATE_OK, "manufacturer": "DEMO-MFR-BRAVO"})
    assert out["result"] == "NONCONFORMING"


def test_mcp_tool_wraps_the_check():
    r = product_svc.check_delivered_equipment(APPROVED, {**PLATE_OK, "frequency_hz": "60"})
    assert r.result["result"] == "NONCONFORMING" and r.requires_human_review and r.findings


def _released_case(mem_db):
    from equiva.workflow import orchestrator as o
    b = o.bootstrap_demo()
    cid = b["case_id"]
    o.run_extraction(cid, b["spec_document_id"], force_fixture=True)
    o.run_discovery(cid)
    with db.session() as s:
        case = s.get(db.ProcurementCase, cid)
        case.state = "ORDERED_SIMULATED"
        s.add(case)
        s.add(db.PurchaseOrder(case_id=cid, candidate_id=f"{cid}_cfg_C", quote_revision_id="q", status="RELEASED_SIMULATED",
                               payload={"configuration_code": APPROVED["configuration_code"], "configuration_revision": 2,
                                        "approved_configuration": APPROVED}))
        s.commit()
    return cid


def test_orchestrator_nonconforming_delivery_reopens_and_notifies(no_llm, mem_db):
    from equiva.workflow import orchestrator as o
    cid = _released_case(mem_db)
    with pytest.raises(o.WorkflowError):
        o.verify_delivery(cid, "m", "MANAGER", PLATE_OK)
    r = o.verify_delivery(cid, "p", "PROCUREMENT", {**PLATE_OK, "motor_kw": "18.5"})
    assert r["result"] == "NONCONFORMING" and r["po_status"] == "RECEIVED_NONCONFORMING"
    with db.session() as s:
        assert s.get(db.ProcurementCase, cid).state == "ENGINEERING_REVIEW"
    from sqlmodel import select
    with db.session() as s:
        msgs = [n.message for n in s.exec(select(db.Notification).where(db.Notification.case_id == cid)).all()]
    assert any("Do not install" in m for m in msgs)


def test_orchestrator_conforming_delivery_is_received(no_llm, mem_db):
    from equiva.workflow import orchestrator as o
    cid = _released_case(mem_db)
    r = o.verify_delivery(cid, "p", "PROCUREMENT", PLATE_OK)
    assert r["result"] == "CONFORMS" and r["po_status"] == "RECEIVED_SIMULATED"


def test_l24_partial_or_truncated_text_read_never_conforms():
    """Reported by Udit: 'F 80/1' and 'F 80/160' must not conform to approved 'F 80/160A'; 'F 80/160B' fails."""
    approved = {"manufacturer": "Pedrollo", "model": "F 80/160A", "motor_kw": 22, "voltage_v": 400,
                "frequency_hz": 50, "phases": 3}
    plate = {"manufacturer": "Pedrollo", "motor_kw": "22", "voltage_v": "400", "frequency_hz": "50", "phases": "3"}
    for partial in ("F 80/1", "F 80/160"):
        out = receipt.check(approved, {**plate, "model": partial})
        assert out["result"] == "INCOMPLETE" and by(out, "model")["status"] == "UNKNOWN"
    assert receipt.check(approved, {**plate, "model": "F 80/160B"})["result"] == "NONCONFORMING"
    assert receipt.check(approved, {**plate, "model": "F 80/160 A"})["result"] == "CONFORMS"   # spacing only
