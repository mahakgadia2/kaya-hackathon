"""Simulated-PO release gate (spec §12 "Mandatory release conditions"). Decided here, in the backend; the UI only
displays the result. Every unmet condition is returned as a blocking reason."""
from __future__ import annotations

from equiva.governance.approvals import (check_ref, current, engineering_result_issues, mandatory_fails,
                                         uncleared_unknowns)
from equiva.schemas import ApprovalKind as K, CaseSnapshot, Classification, ReleaseGateResult, WorkflowState as S


def check(snap: CaseSnapshot) -> ReleaseGateResult:
    reasons: list[str] = []
    if snap.state in (S.REJECTED, S.RETURNED_FOR_REVISION):
        reasons.append(f"case is {snap.state.value}")
    if snap.state == S.ORDERED_SIMULATED:
        reasons.append("a simulated PO has already been released for this case (duplicate release refused)")
    if snap.candidate_id is None or snap.configuration is None:
        reasons.append("no candidate configuration selected")
        return ReleaseGateResult(allowed=False, blocking_reasons=reasons)

    # 1. engineering checks complete and current
    reasons += engineering_result_issues(snap)
    r = snap.engineering_result
    # 2. no unresolved hard-constraint failure
    reasons += [f"mandatory check FAILS: {check_ref(c)} — {c.message}" for c in mandatory_fails(snap)]
    if r is not None and r.classification == Classification.INCOMPATIBLE:
        reasons.append("candidate is INCOMPATIBLE")
    # 3. every mandatory UNKNOWN (incl. unsupported analyses) has a current engineering clearance
    reasons += [f"unresolved mandatory check (needs evidence or ENGINEERING_CLEARANCE): {check_ref(c)} — "
                f"{c.message}" for c in uncleared_unknowns(snap)]
    # 4. approvals recorded, each pinned to the current revisions
    if current(snap, K.TECHNICAL) is None:
        reasons.append("engineering (technical) approval not recorded for the current configuration/requirements")
    if snap.modification is not None and current(snap, K.MODIFICATION) is None:
        reasons.append("modification approval not recorded for the applied modification")
    if current(snap, K.COMMERCIAL) is None:
        reasons.append("commercial (manager) approval not recorded for the current quote")
    # 5. quote current, valid and for exactly this configuration
    q = snap.quote
    if q is None:
        reasons.append("no current quote")
    else:
        if q.candidate_id != snap.candidate_id:
            reasons.append(f"quote is for {q.candidate_id}, not {snap.candidate_id}")
        if q.validity_until_day is None:
            reasons.append("quote validity unknown")
        elif q.validity_until_day < snap.current_day:
            reasons.append(f"quote expired on day {q.validity_until_day} (today day {snap.current_day})")
        if q.configuration_code and q.configuration_code != snap.configuration.configuration_code:
            reasons.append(f"quoted configuration {q.configuration_code} != approved "
                           f"{snap.configuration.configuration_code}")
        if q.unit_price_inr is None:
            reasons.append("quote has no price")
    # 6. procurement explicitly authorises, after a PO draft exists
    if not snap.purchase_order_drafted:
        reasons.append("purchase order not drafted")
    if current(snap, K.PROCUREMENT) is None:
        reasons.append("procurement authorisation not recorded")
    reasons = list(dict.fromkeys(reasons))
    return ReleaseGateResult(allowed=not reasons, blocking_reasons=reasons)
