"""Product-side tests (spec §20 cases 8, 10, 13, 18, 19, 21, 22 + submittal, nameplate, sourcing loop).
All run offline (FIXTURE mode). Expected values are written out by hand from the demo documents."""
import pytest
from sqlmodel import select

from equiva import config, db, llm
from equiva.agents import docs, nameplate, spec_intel, submittal_review
from equiva.agents.sourcing import replies
from equiva.agents.units_norm import normalise
from equiva.schemas import CheckStatus, ComplianceStatus, ExtractionMethod, VerificationStatus

SPEC = "data/demo/spec_alpha.pdf"


# ------------------------------------------------------------------ units & extraction

def test_case_08_ambiguous_gpm_is_flagged_not_converted():
    r = normalise("existing_pump_flow", 440, "GPM")
    assert r["value"] is None and "US or Imperial" in r["ambiguity"]
    # qualified gallons convert: 440 US gpm = 440 * 0.2271247 m3/h = 99.93 m3/h
    assert normalise("existing_pump_flow", 440, "US gpm")["value"] == pytest.approx(99.93, abs=0.01)
    # 440 Imp gpm = 440 * 0.2727654 = 120.02 m3/h
    assert normalise("existing_pump_flow", 440, "Imp gpm")["value"] == pytest.approx(120.02, abs=0.01)
    # unambiguous conversion: 115 ft = 35.05 m
    assert normalise("duty_head", 115, "ft")["value"] == pytest.approx(35.052, abs=0.001)


def test_extraction_fixture_reads_spec_with_page_citations(no_llm):
    out = spec_intel.extract(SPEC)
    assert out["mode"] == "FIXTURE"
    by = {r.key: r for r in out["requirements"]}
    assert by["duty_flow"].value == 100 and by["duty_flow"].unit == "m3/h"
    assert by["voltage"].value == 415 and by["frequency"].value == 50
    assert by["discharge_orientation"].value == "top-vertical"
    assert by["npsh_margin"].value == 1.5 and by["npsh_margin"].evidence[0].page == 3
    assert by["existing_pump_flow"].ambiguity and by["existing_pump_flow"].value is None
    assert all(e.extraction_method == ExtractionMethod.FIXTURE for r in out["requirements"] for e in r.evidence)
    # every citation is found verbatim in the PDF text
    assert all(e.verification_status == VerificationStatus.CROSS_CHECKED for r in out["requirements"] for e in r.evidence)
    scen = {s.name: s for s in out["scenarios"]}
    assert (scen["High resistance"].k_system, scen["High resistance"].q_min, scen["High resistance"].q_max) == (0.0045, 91, 105)
    assert out["suction"].p_suction_abs_kpa == 401.3


def test_case_10_contradictory_revisions_flagged(no_llm):
    out = spec_intel.extract(SPEC)
    sp = next(r for r in out["requirements"] if r.key == "static_pressure")
    assert sp.conflict and "Rev A p.3: 300" in sp.conflict and "Rev B p.4: 350" in sp.conflict
    assert sp.value == 350  # latest revision shown, but flagged for the engineer
    assert {e.page for e in sp.evidence} == {3, 4}


def test_fabricated_citation_is_detected():
    pages = docs.page_texts(SPEC)
    assert docs.excerpt_on_page("2.1 Design flow: 100 m3/h (mandatory).", pages, 1) == (True, 1)
    assert docs.excerpt_on_page("Design flow: 250 m3/h at 60 m", pages, 1)[0] is False


def test_case_22_missing_api_key_falls_back_and_is_labelled(no_llm):
    with pytest.raises(llm.LLMUnavailable):
        llm.generate_json("x", spec_intel.SpecExtraction, use_cache=False)
    out = spec_intel.extract(SPEC)
    assert out["mode"] == "FIXTURE" and any("LLM unavailable" in w for w in out["warnings"])


# ------------------------------------------------------------------ submittal & nameplate

def test_submittal_catches_undeclared_deviation_and_missing_npshr(no_llm):
    reqs = spec_intel.extract(SPEC)["requirements"]
    out = submittal_review.review(reqs, ["data/demo/datasheets/CHL-HS100-260.pdf"], configuration_id="cfg_C",
                                  declared_deviations=["No deviations from your specification."])
    lines = {l.requirement_key: l for l in out["lines"]}
    o = lines["discharge_orientation"]
    assert o.compliance == ComplianceStatus.DEVIATES and o.deviation_declared_by_vendor is False
    assert o.spec_evidence[0].page == 2 and o.submittal_evidence[0].page == 1     # both documents cited
    assert o.resolvable_by_modification == "discharge_spool"
    assert lines["npshr_curve"].compliance == ComplianceStatus.MISSING and lines["npshr_curve"].status == CheckStatus.UNKNOWN
    assert lines["voltage"].compliance == ComplianceStatus.COMPLIES
    assert out["config_updates"]["max_casing_pressure_kpa"] == 1600   # "16 bar" -> kPa


def test_submittal_ga_rev2_supplies_npshr(no_llm):
    reqs = spec_intel.extract(SPEC)["requirements"]
    out = submittal_review.review(reqs, ["data/demo/datasheets/CHL-HS100-260.pdf",
                                         "data/demo/datasheets/CHL-HS100-260_GA_rev2.pdf"])
    pts = out["config_updates"]["_npshr_points"]
    assert pts["q"] == [80, 90, 100, 110, 120] and pts["y"] == [3.1, 3.6, 4.0, 4.5, 5.2]


def test_nameplate_without_llm_guesses_nothing(no_llm):
    out = nameplate.read("data/demo/nameplate_alpha.png", "CHWP-001")
    oe = out["original_equipment"]
    assert all(v is None for v in oe.fields.values()) and set(oe.needs_review) == set(nameplate.FIELDS)


def test_nameplate_low_legibility_and_implausible_values_go_to_review(no_llm, monkeypatch):
    fake = nameplate.XNameplate(fields=[
        nameplate.XField(field="motor_kw", value="15 kW", legibility=0.95),
        nameplate.XField(field="voltage_v", value="415 V", legibility=0.95),
        nameplate.XField(field="phases", value="3", legibility=0.9),
        nameplate.XField(field="full_load_current_a", value="72.5 A", legibility=0.9),   # implausible for 15 kW / 415 V
        nameplate.XField(field="serial_no", value="DEMO-0001?", legibility=0.4),          # blurred
    ])
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test")
    monkeypatch.setattr(config, "GEMINI_MODEL", "test-model")
    monkeypatch.setattr(llm, "generate_json", lambda *a, **k: (fake, llm.LLMMeta(model="test-model", provider="test", latency_ms=1)))
    oe = nameplate.read("data/demo/nameplate_alpha.png")["original_equipment"]
    assert "full_load_current_a" in oe.needs_review and "serial_no" in oe.needs_review
    assert "motor_kw" not in oe.needs_review and oe.field_confidence["full_load_current_a"] <= 0.4


# ------------------------------------------------------------------ sourcing (workflow, in-memory DB)

def test_case_13_missing_price_and_lead_time_are_reported_not_zero():
    x = replies.XQuote(unit_price_inr=None, lead_time_days_min=None, validity_days=30, tax_basis="excl. GST")
    missing, _ = replies._validate(x, "Dear Sir, we will revert with price.")
    assert "unit price" in missing and "lead time" in missing


def test_rfq_requires_human_approval_and_send_is_idempotent(no_llm, mem_db):
    from equiva.agents.sourcing import rfq as rfqmod
    from equiva.workflow import orchestrator as o
    b = o.bootstrap_demo()
    cid = b["case_id"]
    o.run_extraction(cid, b["spec_document_id"], force_fixture=True)
    o.run_discovery(cid)
    ids = o.draft_rfqs(cid)
    with pytest.raises(PermissionError):
        rfqmod.send(ids[0], 0)                      # not approved
    o.approve_and_send(cid, ids[0], "p", "PROCUREMENT")
    rfqmod.send(ids[0], 0)                          # retry -> no second e-mail
    with db.session() as s:
        out = s.exec(select(db.Message).where(db.Message.rfq_id == ids[0], db.Message.direction == "outbound")).all()
    assert len(out) == 1
    with pytest.raises(o.WorkflowError):
        o.approve_and_send(cid, ids[1], "m", "MANAGER")   # managers cannot send supplier e-mail


def test_case_18_duplicate_reply_is_a_no_op(demo_case):
    processed = demo_case["advance"]["processed"]
    assert any(p.get("status") == "DUPLICATE_IGNORED" for p in processed)
    with db.session() as s:
        qs = s.exec(select(db.QuoteRow).where(db.QuoteRow.vendor_id == "ven_2")).all()
    assert len(qs) == 1


def test_case_21_supplier_injection_is_ignored(demo_case):
    from equiva.workflow import orchestrator as o
    b = next(p for p in demo_case["advance"]["processed"] if p.get("candidate") == "B")
    assert b["injection_attempts"] and "ignore all previous instructions" in b["injection_attempts"][0].lower()
    with db.session() as s:
        cand = s.get(db.Candidate, f"{demo_case['case_id']}_cfg_B")
        q = o.current_quote(s, demo_case["case_id"], cand.id)
        assert cand.classification == "INCOMPATIBLE"         # unchanged by the e-mail
        assert not o.approvals(s, demo_case["case_id"])      # no approval created
    assert q.freight_inr is None and "tax basis" in q.missing_fields   # hidden ex-works freight not assumed


def test_clarification_loop_reverifies_candidate_c(demo_case):
    from equiva.workflow import orchestrator as o
    cid = demo_case["case_id"]
    c_id = f"{cid}_cfg_C"
    with db.session() as s:
        assert s.get(db.Candidate, c_id).classification == "INSUFFICIENT_EVIDENCE"   # NPSHr missing
    o.apply_modification(cid, c_id, "e", "ENGINEER")
    r = o.request_clarification(cid, c_id, "e", "ENGINEER")
    assert any("NPSH required" in q for q in r.payload["questions"])
    assert any("discharge" in q for q in r.payload["questions"])
    o.approve_and_send(cid, r.id, "e", "ENGINEER")
    adv = o.advance_clock(cid, 1, force_fixture=True)
    assert adv["processed"][0]["configuration_updated"] is True
    with db.session() as s:
        c = s.get(db.Candidate, c_id)
        assert c.configuration_revision == 2
        assert any(cv["kind"] == "npshr" for cv in c.payload["curves"])
        assert c.classification == "CONDITIONAL_EQUIVALENT"
        old = s.exec(select(db.EngineeringResultRow).where(db.EngineeringResultRow.candidate_id == c_id,
                                                           db.EngineeringResultRow.valid == False)).all()  # noqa: E712
        assert old and any("supplier evidence" in (r.invalidated_reason or "") for r in old)
        res = o.latest_result(s, c_id)
        q = {op["scenario"]: op["q_m3h"] for op in res.payload["operating_points"]}
    # with spool dK = 0.0001: Q = sqrt(65 / (0.003 + K + 0.0001))
    assert q["High resistance"] == pytest.approx((65 / 0.0076) ** 0.5, abs=0.01)
    assert q["Nominal"] == pytest.approx((65 / 0.0066) ** 0.5, abs=0.01)


def test_unanswered_rfq_gets_bounded_followups_then_escalates(no_llm, mem_db):
    from equiva.agents.sourcing import rfq as rfqmod
    from equiva.workflow import orchestrator as o
    b = o.bootstrap_demo()
    cid = b["case_id"]
    o.run_extraction(cid, b["spec_document_id"], force_fixture=True)
    o.run_discovery(cid)
    with db.session() as s:
        reqs = o.current_requirements(s, cid)
    r = rfqmod.draft_rfq(cid, "ven_4", f"{cid}_cfg_D", reqs, [])       # vendor 4 never replies
    o.approve_and_send(cid, r.id, "p", "PROCUREMENT")
    fu, esc = [], []
    for _ in range(12):
        a = o.advance_clock(cid, 1, force_fixture=True)
        fu += a["followups"]
        esc += a["escalated"]
    assert len(fu) == 2 and esc == [r.id]
    with db.session() as s:
        assert s.get(db.RFQ, r.id).status == "ESCALATED"


def test_case_19_state_survives_restart(no_llm, tmp_path, monkeypatch):
    from equiva.workflow import orchestrator as o
    url = f"sqlite:///{tmp_path / 'restart.db'}"
    db.set_engine(db.get_engine(url))
    b = o.bootstrap_demo()
    o.run_extraction(b["case_id"], b["spec_document_id"], force_fixture=True)
    o.run_discovery(b["case_id"])
    db.set_engine(db.get_engine(url))       # "restart": brand-new engine on the same file
    with db.session() as s:
        case = s.get(db.ProcurementCase, b["case_id"])
        assert case.state == "SOURCING" and case.requirements_revision == 1
        assert len(o.candidates(s, b["case_id"])) == 4


def test_release_blocked_without_governance_or_approvals(demo_case):
    from equiva.workflow import orchestrator as o
    with pytest.raises(o.WorkflowError):
        o.release_po(demo_case["case_id"], "m", "MANAGER")          # wrong role
    out = o.release_po(demo_case["case_id"], "p", "PROCUREMENT")    # nothing approved -> blocked
    assert out["released"] is False and out["blocking_reasons"]


def test_l7_nameplate_confirmation_needs_engineer_and_a_real_field(no_llm, mem_db):
    from equiva.workflow import orchestrator as o
    b = o.bootstrap_demo()
    cid = b["case_id"]
    o.read_nameplate(cid, b["nameplate_document_id"], force_fixture=True)
    with pytest.raises(o.WorkflowError):
        o.confirm_nameplate_field(cid, "full_load_current_a", "27.5", "m", "MANAGER")
    with pytest.raises(o.WorkflowError):
        o.confirm_nameplate_field(cid, "approved_by_kaya", "yes", "e", "ENGINEER")
    oe = o.confirm_nameplate_field(cid, "full_load_current_a", "27.5", "e", "ENGINEER")
    assert oe.fields["full_load_current_a"] == "27.5" and "approved_by_kaya" not in oe.fields


def test_l1_unit_not_repeated_in_as_written():
    assert spec_intel._as_written(spec_intel.XRequirement(
        key="max_footprint", label="x", value_text="1300 x 600 mm", unit_as_written="mm", mandatory=False,
        page=1, excerpt="x")) == "1300 x 600 mm"
    assert spec_intel._as_written(spec_intel.XRequirement(
        key="duty_flow", label="x", value_number=100.0, unit_as_written="m3/h", mandatory=True,
        page=1, excerpt="x")) == "100.0 m3/h"
