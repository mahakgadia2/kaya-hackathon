"""Approval rules (spec §12). Approvals are role-bound and pinned to exact revisions; a manager can never
clear a technical FAIL; an ENGINEERING_CLEARANCE can only sign off an UNKNOWN check, never a FAIL."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from equiva.engineering.classify import CRITICAL_CATEGORIES
from equiva.schemas import (ApprovalDecision, ApprovalKind as K, ApprovalRecord, CaseSnapshot, Check, CheckStatus,
                            Classification, Role, WorkflowState as S)

REQUIRED_ROLE = {K.TECHNICAL: Role.ENGINEER, K.MODIFICATION: Role.ENGINEER, K.ENGINEERING_CLEARANCE: Role.ENGINEER,
                 K.COMMERCIAL: Role.MANAGER, K.PROCUREMENT: Role.PROCUREMENT}


@dataclass
class ApprovalCheck:
    allowed: bool
    reasons: list[str] = field(default_factory=list)
    next_state: Optional[S] = None
    outstanding_conditions: list[str] = field(default_factory=list)


def check_ref(c: Check) -> str:
    """Stable reference for a check across re-runs: 'requirement_key' or 'requirement_key@scenario'."""
    return c.requirement_key + (f"@{c.scenario}" if c.scenario else "")


def pin_mismatches(a: ApprovalRecord, snap: CaseSnapshot) -> list[str]:
    """Which pinned revisions of `a` differ from the snapshot's current ones (empty = current)."""
    out = []
    if snap.candidate_id is not None and a.candidate_id != snap.candidate_id:
        out.append(f"candidate {a.candidate_id} != current {snap.candidate_id}")
    if snap.configuration is not None and a.configuration_revision != snap.configuration.revision:
        out.append(f"configuration rev {a.configuration_revision} != current {snap.configuration.revision}")
    if a.requirements_revision is not None and a.requirements_revision != snap.requirements_revision:
        out.append(f"requirements rev {a.requirements_revision} != current {snap.requirements_revision}")
    if a.kind in (K.COMMERCIAL, K.PROCUREMENT):
        if snap.quote is None:
            out.append("no current quote")
        elif a.quote_revision != snap.quote.revision:
            out.append(f"quote rev {a.quote_revision} != current {snap.quote.revision}")
    if a.kind in (K.TECHNICAL, K.MODIFICATION) and snap.modification is not None and \
            a.modification_revision != snap.modification.revision:
        out.append(f"modification rev {a.modification_revision} != current {snap.modification.revision}")
    return out


def current(snap: CaseSnapshot, kind: K, check: Optional[Check] = None) -> Optional[ApprovalRecord]:
    """The latest non-voided record of `kind` for this candidate, if it is APPROVED and pinned to the current
    revisions. A later REJECTED / RETURNED record supersedes an earlier approval."""
    recs = [a for a in snap.approvals if a.kind == kind and a.decision != ApprovalDecision.VOIDED
            and a.candidate_id == snap.candidate_id]
    if check is not None:
        recs = [a for a in recs if a.check_id in (check.id, check_ref(check))]
    if not recs:
        return None
    latest = max(recs, key=lambda a: a.created_at)
    if latest.decision != ApprovalDecision.APPROVED or pin_mismatches(latest, snap):
        return None
    return latest


def mandatory_fails(snap: CaseSnapshot) -> list[Check]:
    r = snap.engineering_result
    return [] if r is None else [c for c in r.checks if c.mandatory and c.status == CheckStatus.FAIL]


def uncleared_unknowns(snap: CaseSnapshot) -> list[Check]:
    r = snap.engineering_result
    if r is None:
        return []
    return [c for c in r.checks if c.mandatory and c.status == CheckStatus.UNKNOWN
            and current(snap, K.ENGINEERING_CLEARANCE, c) is None]


def engineering_result_issues(snap: CaseSnapshot) -> list[str]:
    r, cfg = snap.engineering_result, snap.configuration
    if r is None:
        return ["no engineering verification result for this candidate"]
    out = []
    if not r.valid:
        out.append("engineering result has been invalidated by a later change — reverify")
    if r.candidate_id != snap.candidate_id:
        out.append(f"engineering result is for {r.candidate_id}, not {snap.candidate_id}")
    if cfg is not None and r.configuration_revision != cfg.revision:
        out.append(f"engineering result is for configuration rev {r.configuration_revision}, current is "
                   f"rev {cfg.revision} — reverify")
    if r.requirements_revision != snap.requirements_revision:
        out.append(f"engineering result used requirements rev {r.requirements_revision}, current is "
                   f"rev {snap.requirements_revision} — reverify")
    if snap.modification is not None and r.modification_id != snap.modification.id:
        out.append("engineering result does not include the applied modification — reverify with it")
    return out


def _fmt(c: Check) -> str:
    return f"{check_ref(c)}: {c.message}"


def validate(snap: CaseSnapshot, a: ApprovalRecord) -> ApprovalCheck:
    reasons: list[str] = []
    if a.decision == ApprovalDecision.VOIDED:
        return ApprovalCheck(False, ["VOIDED is set only by invalidation, never recorded directly"])
    need = REQUIRED_ROLE[a.kind]
    if a.role != need:
        reasons.append(f"{a.kind.value} decisions require role {need.value}; {a.actor} is {a.role.value}")
    if snap.state in (S.REJECTED, S.ORDERED_SIMULATED):
        reasons.append(f"case is {snap.state.value}; no further approvals can be recorded")
    if a.case_id != snap.case_id:
        reasons.append(f"approval is for case {a.case_id}, not {snap.case_id}")

    if a.decision != ApprovalDecision.APPROVED:
        # Rejecting or returning is always possible for the right role; it never needs evidence gates.
        nxt = S.REJECTED if a.decision == ApprovalDecision.REJECTED and a.kind in (K.TECHNICAL, K.COMMERCIAL) \
            else (S.RETURNED_FOR_REVISION if a.decision == ApprovalDecision.RETURNED_FOR_REVISION else None)
        return ApprovalCheck(not reasons, reasons, nxt if not reasons else None)

    reasons += pin_mismatches(a, snap)
    outstanding: list[str] = []
    nxt: Optional[S] = None
    fails = mandatory_fails(snap)
    r = snap.engineering_result

    if a.kind == K.ENGINEERING_CLEARANCE:
        chk = None if r is None else next((c for c in r.checks if a.check_id in (c.id, check_ref(c))), None)
        if chk is None:
            reasons.append(f"clearance must reference a check in the current engineering result (got {a.check_id!r})")
        elif chk.status == CheckStatus.FAIL:
            reasons.append(f"{check_ref(chk)} is a FAIL — a clearance cannot override a failed check; change the "
                           "design or inputs and reverify")
        elif chk.status == CheckStatus.PASS:
            reasons.append(f"{check_ref(chk)} already passes; nothing to clear")
        if not a.comments.strip():
            reasons.append("a clearance must record the justification / evidence and authority in comments")
        reasons += engineering_result_issues(snap)

    elif a.kind == K.MODIFICATION:
        if snap.modification is None:
            reasons.append("no modification is applied to this candidate")
        reasons += engineering_result_issues(snap)
        reasons += [f"modification leaves a mandatory FAIL — {_fmt(c)}" for c in fails]

    elif a.kind == K.TECHNICAL:
        reasons += engineering_result_issues(snap)
        reasons += [f"mandatory check FAILS — {_fmt(c)}" for c in fails]
        if r is not None and r.classification == Classification.INCOMPATIBLE:
            reasons.append("candidate is classified INCOMPATIBLE")
        crit = [c for c in uncleared_unknowns(snap) if c.category in CRITICAL_CATEGORIES]
        reasons += [f"critical evidence missing (supply data or record a clearance) — {_fmt(c)}" for c in crit]
        outstanding = [f"clearance needed: {_fmt(c)}" for c in uncleared_unknowns(snap)
                       if c.category not in CRITICAL_CATEGORIES]
        if snap.modification is not None and current(snap, K.MODIFICATION) is None:
            outstanding.append("modification approval (piping / support review) not yet recorded")
        nxt = S.CONDITIONAL_RECOMMENDATION if outstanding else S.TECHNICALLY_APPROVED

    elif a.kind == K.COMMERCIAL:
        # Managers can never override engineering: refuse on any technical FAIL, regardless of other approvals.
        reasons += [f"technical FAIL cannot be overridden by a commercial approval — {_fmt(c)}" for c in fails]
        if r is None:
            reasons.append("no engineering verification result: commercial approval would bypass engineering")
        elif r.classification in (Classification.INCOMPATIBLE, Classification.INSUFFICIENT_EVIDENCE):
            reasons.append(f"candidate is {r.classification.value}; commercial approval is not possible")
        if current(snap, K.TECHNICAL) is None:
            reasons.append("no current technical approval / engineer recommendation for this configuration")
        if snap.quote is None:
            reasons.append("no quote to approve spend against")
        elif snap.quote.validity_until_day is not None and snap.quote.validity_until_day < snap.current_day:
            reasons.append(f"quote expired on day {snap.quote.validity_until_day}")
        nxt = S.COMMERCIALLY_APPROVED

    elif a.kind == K.PROCUREMENT:
        reasons += [f"technical FAIL — {_fmt(c)}" for c in fails]
        for k in (K.TECHNICAL, K.COMMERCIAL):
            if current(snap, k) is None:
                reasons.append(f"no current {k.value.lower()} approval")
        nxt = S.PROCUREMENT_REVIEW

    return ApprovalCheck(not reasons, list(dict.fromkeys(reasons)), nxt if not reasons else None, outstanding)
