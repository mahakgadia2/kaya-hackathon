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
    assert "₹290,000" in html and "day 18" in html          # C installed cost and point ready day
    assert "20 days earlier for ₹10,000 more" in html      # vs originally specified A (day 38, ₹280,000)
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
