"""M2: one-page memo and Excel export are built from stored records and show the decision numbers."""
import io

from openpyxl import load_workbook

from equiva.reports import memo
from equiva.schemas import ApprovalDecision as D, ApprovalKind as K


def _walk(demo_case):
    from equiva.workflow import orchestrator as o
    cid = demo_case["case_id"]
    C = f"{cid}_cfg_C"
    o.apply_modification(cid, C, "e", "ENGINEER")
    r = o.request_clarification(cid, C, "e", "ENGINEER")
    o.approve_and_send(cid, r.id, "e", "ENGINEER")
    o.advance_clock(cid, 1, force_fixture=True)
    o.run_commercial(cid)
    o.record_approval(cid, K.TECHNICAL, D.APPROVED, "e", "ENGINEER", C, "recommend C")
    return cid, C


def test_memo_states_recommendation_cost_and_readiness(demo_case):
    cid, _ = _walk(demo_case)
    html = memo.render_memo(cid)
    assert "Engineering recommendation" in html and "CONDITIONAL EQUIVALENT" in html
    # PO released no earlier than simulated day 3 (L27): C max(3+14, 15)+3 = 20, A 3+35+3 = 41
    assert "₹290,000" in html and "day 20" in html          # C installed cost and point ready day
    assert "21 days earlier for ₹10,000 more" in html      # vs originally specified A (day 41, ₹280,000)
    assert "not viable" in html                             # B
    assert "SCREENING REPORT" in html                       # banner


def test_excel_export_has_matrix_and_leveling(demo_case):
    cid, _ = _walk(demo_case)
    wb = load_workbook(io.BytesIO(memo.export_xlsx(cid)))
    assert wb.sheetnames[:4] == ["Options", "Compliance C", "Submittal review", "Bid leveling - scope"]
    lv = wb["Bid leveling - totals"]
    rows = [[c.value for c in r] for r in lv.iter_rows(min_row=2)]
    b = next(r for r in rows if r[0] == "B")
    assert "freight excluded: INR 12,000" in b[5]           # hidden ex-works freight plugged, labelled assumption
    award = next(r for r in rows if r and r[0] == "Award")
    assert award[1] == "C" and "INCOMPATIBLE" in (award[7] or "")
    comp = wb["Compliance C"]
    statuses = {r[7].value for r in comp.iter_rows(min_row=2)}
    assert "UNKNOWN" in statuses                            # unsupported analyses never shown as PASS


def test_excel_never_stores_untrusted_text_as_a_formula(demo_case, monkeypatch):
    """Supplier text such as '=HYPERLINK(...)' must stay text in the manager's workbook."""
    cid, _ = _walk(demo_case)
    from equiva import db
    from sqlmodel import select
    with db.session() as s:
        row = s.exec(select(db.RequirementRow).where(db.RequirementRow.case_id == cid,
                                                     db.RequirementRow.key == "casing_material")).first()
        row.payload = {**row.payload, "value": '=HYPERLINK("http://example.invalid","x")', "ambiguity": "+cmd|' /C calc'!A0"}
        s.add(row)
        s.commit()
    wb = load_workbook(io.BytesIO(memo.export_xlsx(cid)))
    cells = [c for r in wb["Requirements"].iter_rows(min_row=2) for c in r
             if isinstance(c.value, str) and c.value[:1] in ("=", "+")]
    assert cells and all(c.data_type == "s" for c in cells)


def test_l9_deviation_notice_cites_both_documents_and_flags_undeclared(demo_case):
    """Before the clarification, C's side discharge is an UNDECLARED deviation ("No deviations" in the offer);
    after the supplier's clarification reply it is declared."""
    from equiva.reports import dossier, submittal_docs
    cid = demo_case["case_id"]
    C = f"{cid}_cfg_C"
    dv = submittal_docs.deviations(next(c for c in dossier.build(cid)["candidates"] if c["id"] == C))
    d = next(x for x in dv["deviations"] if x["item"] == "discharge_orientation")
    assert d["declared"] is False and "p.2" in d["spec_source"] and "p.1" in d["submittal_source"]
    assert any(m["item"] == "npshr_curve" for m in dv["missing"])
    html = submittal_docs.render_deviation_notice(cid, C)
    assert "NO, not declared" in html and "DRAFT" in html and "AIA A201" in html
    cid, C = _walk(demo_case)
    dv2 = submittal_docs.deviations(next(c for c in dossier.build(cid)["candidates"] if c["id"] == C))
    assert next(x for x in dv2["deviations"] if x["item"] == "discharge_orientation")["declared"] is True


def test_l9_performance_failure_listed_for_incompatible_pump(demo_case):
    from equiva.reports import submittal_docs
    cid, _ = _walk(demo_case)
    html = submittal_docs.render_deviation_notice(cid, f"{cid}_cfg_B")
    assert "operating flow" in html and "90.45" in html          # B below the 91 m3/h high-resistance minimum


def test_l8_substitution_request_compares_and_lists_coordination(demo_case):
    from equiva.reports import submittal_docs
    cid, C = _walk(demo_case)
    r = submittal_docs.substitution_request(cid, C)
    q = {x["label"]: x for x in r["qualities"]}
    assert q["Discharge orientation"]["original"] == "top-vertical" and q["Discharge orientation"]["substitute"] == "side-horizontal"
    perf = {p["scenario"]: p for p in r["performance"]}
    assert perf["High resistance"]["original"] == 91.99 and perf["High resistance"]["substitute"] == 92.48
    trades = {(x["trade"], x["item"]) for x in r["coordination"]}
    assert ("Mechanical (piping)", "discharge_orientation") in trades and ("Mechanical (piping)", "discharge_spool") in trades
    assert r["schedule"]["original"] == 3 + 35 + 3 and r["schedule"]["substitute"] == max(3 + 14, 15) + 3
    assert r["cost"]["original"] == 280000 and r["cost"]["substitute"] == 290000
    html = submittal_docs.render_substitution_request(cid, C)
    assert "Section 01 25 00" in html and "+₹10,000" in html and "does not sign" in html


def test_l17_coordination_shows_spec_rows_and_differences_from_original(demo_case):
    """Spec-based rows (L10) plus original-vs-substitute differences not already covered; after the motor swap
    the 15 -> 18.5 kW motor and 27.2 -> 33.5 A current appear against the specified product's 15 kW / 27.5 A."""
    from equiva.reports import submittal_docs
    from equiva.workflow import orchestrator as o
    cid, C = _walk(demo_case)
    from equiva import db
    from sqlmodel import select
    with db.session() as s:
        rfq = s.exec(select(db.RFQ).where(db.RFQ.candidate_id == C, db.RFQ.kind == "rfq")).first()
    o.push_supplier_event(cid, rfq.id, force_fixture=True)
    r = submittal_docs.substitution_request(cid, C)
    bases = {x["basis"] for x in r["coordination"]}
    assert "vs specification" in bases and "vs specified product" in bases
    motor = next(x for x in r["coordination"] if x["item"] == "motor_kw" and x["basis"] == "vs specified product")
    assert (motor["original"], motor["substitute"]) == (15.0, 18.5)
    items = [(x["item"], x["basis"]) for x in r["coordination"]]
    assert len(items) == len(set(items))          # nothing listed twice under the same basis


def test_memo_names_what_drives_the_slow_case(demo_case):
    cid, _ = _walk(demo_case)
    ctx = memo.memo_context(cid)
    d = ctx["sel"]["slow_driver"]
    assert d and d["mean_days_slow"] > d["mean_days_all"]
    assert "In the slowest 10 % of simulated runs" in memo.render_memo(cid)
