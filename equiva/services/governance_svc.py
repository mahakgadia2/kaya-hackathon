"""Governance tools (spec §12). OWNER: engineering teammate (Udityt0989).

Pure functions over schemas.CaseSnapshot — the orchestrator builds the snapshot from the DB, calls these, and
persists the outcome. Gates are decided HERE (backend), never in the UI. Logic lives in equiva/governance/*.
No LLM is used (model_used=None).
"""
from __future__ import annotations

from equiva.governance import approvals as ap
from equiva.governance import invalidation, release_gates, state_machine
from equiva.schemas import (ApprovalRecord, CaseSnapshot, Finding, PumpConfiguration, QuoteRevision, ToolResponse,
                            ToolStatus, WorkflowState)
from equiva.services._common import timed

DEMO_ROLES = "Roles come from the demo role switcher — not authentication."


def can_transition(from_state: WorkflowState, to_state: WorkflowState) -> ToolResponse:
    """result = {"allowed": bool, "reason": str, "requires_release_gate": bool}"""
    t: dict = {}
    with timed(t):
        ok, reason = state_machine.can_transition(from_state, to_state)
    gated = WorkflowState(to_state) in state_machine.GATED_STATES
    return ToolResponse(tool_name="can_transition", status=ToolStatus.OK,
                        result={"allowed": ok, "reason": reason, "requires_release_gate": gated},
                        findings=[] if ok else [Finding(severity="blocking", message=reason)],
                        assumptions=["Entering READY_FOR_RELEASE / ORDERED_SIMULATED also requires check_release"]
                        if gated else [], execution_time_ms=t["ms"], model_used=None)


def validate_approval(snapshot: CaseSnapshot, approval: ApprovalRecord) -> ToolResponse:
    """May this approval be recorded? Role rules (TECHNICAL/MODIFICATION/ENGINEERING_CLEARANCE need ENGINEER,
    COMMERCIAL needs MANAGER and is refused while any mandatory check FAILs, PROCUREMENT needs PROCUREMENT),
    revisions pinned, clearance only for UNKNOWN checks.
    result = {"allowed": bool, "reasons": [str], "next_state": WorkflowState | None,
              "outstanding_conditions": [str]}"""
    t: dict = {}
    with timed(t):
        v = ap.validate(snapshot, approval)
    findings = [Finding(severity="blocking", message=r,
                        business_message=f"{approval.kind.value.title()} approval refused: {r}") for r in v.reasons]
    findings += [Finding(severity="warning", message=f"Outstanding: {c}") for c in v.outstanding_conditions]
    return ToolResponse(tool_name="validate_approval", candidate_id=approval.candidate_id,
                        configuration_revision=approval.configuration_revision, status=ToolStatus.OK,
                        result={"allowed": v.allowed, "reasons": v.reasons,
                                "next_state": v.next_state.value if v.next_state else None,
                                "outstanding_conditions": v.outstanding_conditions},
                        findings=findings, assumptions=[DEMO_ROLES],
                        requires_human_review=not v.allowed or bool(v.outstanding_conditions),
                        execution_time_ms=t["ms"], model_used=None)


def check_release(snapshot: CaseSnapshot) -> ToolResponse:
    """Every spec §12 mandatory release condition. result = ReleaseGateResult(allowed, blocking_reasons)."""
    t: dict = {}
    with timed(t):
        g = release_gates.check(snapshot)
    biz = ("All release conditions met — the simulated PO may be released." if g.allowed else
           f"Release blocked by {len(g.blocking_reasons)} condition(s).")
    return ToolResponse(tool_name="check_release", candidate_id=snapshot.candidate_id,
                        configuration_revision=snapshot.configuration.revision if snapshot.configuration else None,
                        status=ToolStatus.OK, result=g.model_dump(),
                        findings=[Finding(severity="info" if g.allowed else "blocking", message=biz,
                                          business_message=biz)]
                        + [Finding(severity="blocking", message=r) for r in g.blocking_reasons],
                        assumptions=["Release is a SIMULATED purchase order; no real PO is ever sent", DEMO_ROLES],
                        requires_human_review=not g.allowed, execution_time_ms=t["ms"], model_used=None)


def diff_configuration(old: PumpConfiguration, new: PumpConfiguration) -> ToolResponse:
    """result = ChangeImpact (motor/impeller/speed/orientation/flange/curve change -> material, void TECHNICAL +
    COMMERCIAL + PROCUREMENT (+ MODIFICATION, ENGINEERING_CLEARANCE), reopen ENGINEERING_REVIEW,
    requires_reverification)."""
    t: dict = {}
    with timed(t):
        i = invalidation.diff_configuration(old, new)
    return _impact("diff_configuration", new.id, new.revision, i, t["ms"])


def diff_quote(old: QuoteRevision, new: QuoteRevision) -> ToolResponse:
    """result = ChangeImpact (price/lead-time/availability/validity/scope change -> void COMMERCIAL +
    PROCUREMENT, reopen MANAGER_APPROVAL_PENDING; configuration_code change -> as diff_configuration)."""
    t: dict = {}
    with timed(t):
        i = invalidation.diff_quote(old, new)
    return _impact("diff_quote", new.candidate_id, None, i, t["ms"])


def _impact(tool: str, cid: str, rev, i, ms: float) -> ToolResponse:
    findings = []
    if i.material:
        findings.append(Finding(severity="blocking", message="; ".join(i.reasons),
                                business_message="The supplier changed "
                                                 + ", ".join(i.changed_fields) + ": earlier approvals ("
                                                 + ", ".join(k.value.lower() for k in i.void_approval_kinds)
                                                 + ") are void and the case returns to "
                                                 + (i.reopen_state.value if i.reopen_state else "review") + "."))
    return ToolResponse(tool_name=tool, candidate_id=cid, configuration_revision=rev, status=ToolStatus.OK,
                        result=i.model_dump(), findings=findings, requires_human_review=i.material,
                        execution_time_ms=ms, model_used=None)
