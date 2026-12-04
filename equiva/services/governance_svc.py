"""Governance tools (spec §12). OWNER: engineering teammate (Udityt0989).

Pure functions over schemas.CaseSnapshot — the orchestrator builds the snapshot from the DB, calls these, and
persists the outcome. Gates are decided HERE (backend), never in the UI.
Until implemented these return status=STUB; the orchestrator then treats release as BLOCKED (safe default).
"""
from __future__ import annotations

from equiva.schemas import (ApprovalRecord, CaseSnapshot, PumpConfiguration, QuoteRevision, ToolResponse,
                            WorkflowState)
from equiva.services._common import stub


def can_transition(from_state: WorkflowState, to_state: WorkflowState) -> ToolResponse:
    """result = {"allowed": bool, "reason": str}"""
    return stub("can_transition")


def validate_approval(snapshot: CaseSnapshot, approval: ApprovalRecord) -> ToolResponse:
    """May this approval be recorded? Role rules (TECHNICAL/MODIFICATION/ENGINEERING_CLEARANCE need ENGINEER,
    COMMERCIAL needs MANAGER and is refused while any mandatory check FAILs, PROCUREMENT needs PROCUREMENT),
    revisions pinned, clearance only for UNKNOWN checks.
    result = {"allowed": bool, "reasons": [str], "next_state": WorkflowState | None}"""
    return stub("validate_approval", candidate_id=approval.candidate_id)


def check_release(snapshot: CaseSnapshot) -> ToolResponse:
    """Every spec §12 mandatory release condition. result = ReleaseGateResult(allowed, blocking_reasons)."""
    return stub("check_release", candidate_id=snapshot.candidate_id)


def diff_configuration(old: PumpConfiguration, new: PumpConfiguration) -> ToolResponse:
    """result = ChangeImpact (motor/impeller/speed/orientation/flange/curve change -> material, void TECHNICAL +
    COMMERCIAL + PROCUREMENT, reopen ENGINEERING_REVIEW, requires_reverification)."""
    return stub("diff_configuration", candidate_id=new.id)


def diff_quote(old: QuoteRevision, new: QuoteRevision) -> ToolResponse:
    """result = ChangeImpact (price/lead-time/availability/validity/scope change -> void COMMERCIAL +
    PROCUREMENT, reopen MANAGER_APPROVAL_PENDING; configuration_code change -> as diff_configuration)."""
    return stub("diff_quote", candidate_id=new.candidate_id)
