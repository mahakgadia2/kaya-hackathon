"""L29 reservation evidence: reported stock is not a hold; only a written hold with an expiry counts."""
import pytest

from equiva import db
from equiva.agents.sourcing import reservation as rsv
from equiva.schemas import AvailabilityKind as A, Reservation


def test_stock_reported_is_not_a_hold():
    r = rsv.parse("Availability: 1 unit in stock at our works; delivery 12-16 days from PO.",
                  availability=A.SUPPLIER_REPORTED_STOCK, current_day=2)
    assert r.status == "STOCK_REPORTED" and r.hold_until_day is None and "unconfirmed" in r.note


def test_written_hold_until_a_day_with_reference():
    r = rsv.parse("We confirm a hold on 1 no. pump, serial X-1, until project day 9. Reservation reference HOLD-AB-12.",
                  availability=A.SUPPLIER_REPORTED_STOCK, current_day=3)
    assert (r.status, r.hold_until_day, r.reference, r.quantity) == ("HOLD_CONFIRMED", 9, "HOLD-AB-12", 1)
    assert r.evidence and "until project day 9" in r.evidence[0].excerpt


def test_hold_for_n_days_counts_from_today():
    r = rsv.parse("We have reserved the unit for you for 5 working days.", current_day=4)
    assert r.status == "HOLD_CONFIRMED" and r.hold_until_day == 9


def test_hold_without_expiry_is_not_confirmed():
    r = rsv.parse("We confirm we will try to hold the unit for you as long as possible.",
                  availability=A.SUPPLIER_REPORTED_STOCK, current_day=1)
    assert r.status == "STOCK_REPORTED"            # no end date -> not a hold


def test_declined_hold():
    r = rsv.parse("Unfortunately we cannot hold stock without a purchase order.", current_day=1)
    assert r.status == "HOLD_DECLINED"


def test_reallocation_releases_the_earlier_unit():
    prev = Reservation(status="HOLD_CONFIRMED", hold_until_day=8, configuration_code="X/15kW")
    r = rsv.parse("The stocked unit has been allocated to another order. We can offer an 18.5 kW unit from stock.",
                  availability=A.SUPPLIER_REPORTED_STOCK, configuration_code="X/18.5kW", previous=prev)
    assert r.status == "STOCK_REPORTED" and "X/15kW" in r.note and "released" in r.note


def test_hold_flow_through_the_simulated_supplier(demo_case):
    """Offer = stock reported; procurement asks for a written hold; supplier confirms until day 8 (HOLD-S3-0117);
    later the unit is allocated to another order -> the hold is released and the new 18.5 kW offer is only stock."""
    from equiva.workflow import orchestrator as o
    cid = demo_case["case_id"]
    C = f"{cid}_cfg_C"
    with db.session() as s:
        assert o.current_quote(s, cid, C).reservation.status == "STOCK_REPORTED"
    with pytest.raises(o.WorkflowError):
        o.request_hold(cid, C, "e", "ENGINEER")                       # procurement's call
    r = o.request_hold(cid, C, "p", "PROCUREMENT")
    assert r.kind == "hold_request" and "not a purchase order" in r.payload["body"]
    o.approve_and_send(cid, r.id, "p", "PROCUREMENT")
    out = o.advance_clock(cid, 1, force_fixture=True)
    assert any(p.get("trigger") == "hold_request" for p in out["processed"])
    with db.session() as s:
        q = o.current_quote(s, cid, C)
    assert (q.reservation.status, q.reservation.hold_until_day, q.reservation.reference) == ("HOLD_CONFIRMED", 8, "HOLD-S3-0117")
    with pytest.raises(o.WorkflowError):
        o.request_hold(cid, C, "p", "PROCUREMENT")                    # already held
    with db.session() as s:
        from sqlmodel import select
        rfq = s.exec(select(db.RFQ).where(db.RFQ.candidate_id == C, db.RFQ.kind == "rfq")).first()
    o.push_supplier_event(cid, rfq.id, force_fixture=True)
    with db.session() as s:
        q2 = o.current_quote(s, cid, C)
    assert q2.reservation.status == "STOCK_REPORTED" and "released" in q2.reservation.note


def test_hold_sent_with_the_clarification_keeps_the_day_3_numbers(demo_case):
    """VIDEO_SCRIPT click path: the hold request goes out with the clarification (day 2), so both replies land on
    day 3 and the readiness numbers quoted in the video stay: C = max(3 + 14, 15) + 3 = 20, hold to day 8."""
    from equiva.workflow import orchestrator as o
    cid = demo_case["case_id"]
    C = f"{cid}_cfg_C"
    o.apply_modification(cid, C, "e", "ENGINEER")
    clr = o.request_clarification(cid, C, "e", "ENGINEER", polish=False)
    o.approve_and_send(cid, clr.id, "e", "ENGINEER")
    h = o.request_hold(cid, C, "p", "PROCUREMENT")
    o.approve_and_send(cid, h.id, "p", "PROCUREMENT")
    out = o.advance_clock(cid, 1, force_fixture=True)
    assert {p.get("trigger") for p in out["processed"]} >= {"clarification", "hold_request"}
    cm = o.run_commercial(cid)
    assert cm["release_day_assumed"] == 3
    assert cm["candidates"][C]["readiness"]["result"]["ready_day"] == max(3 + 14, 15) + 3
    with db.session() as s:
        assert o.current_quote(s, cid, C).reservation.hold_until_day == 8
