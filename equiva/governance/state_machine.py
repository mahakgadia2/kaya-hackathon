"""Case workflow state machine (spec §12). The table lists every legal move; anything else is refused.

Entering READY_FOR_RELEASE / ORDERED_SIMULATED is additionally gated by release_gates.check (the caller must run
it); the table alone never authorises a release."""
from __future__ import annotations

from equiva.schemas import Role, WorkflowState as S


class IllegalTransition(ValueError):
    pass


# States a material change may reopen a case to (living cases, spec §12).
REOPEN_STATES = {S.ENGINEERING_REVIEW, S.MANAGER_APPROVAL_PENDING}
_POST_REVIEW = {S.ENGINEERING_REVIEW, S.TECHNICAL_CLARIFICATION_REQUIRED, S.CONDITIONAL_RECOMMENDATION,
                S.TECHNICALLY_APPROVED, S.MANAGER_APPROVAL_PENDING, S.COMMERCIALLY_APPROVED, S.PROCUREMENT_REVIEW,
                S.PO_DRAFTED, S.READY_FOR_RELEASE, S.ORDERED_SIMULATED}

TRANSITIONS: dict[S, set[S]] = {
    S.DRAFT: {S.REQUIREMENTS_PENDING, S.REJECTED},
    S.REQUIREMENTS_PENDING: {S.SOURCING, S.RETURNED_FOR_REVISION, S.REJECTED},
    S.SOURCING: {S.QUOTATIONS_RECEIVED, S.ENGINEERING_REVIEW, S.REQUIREMENTS_PENDING, S.REJECTED},  # screen candidates before quotes
    S.QUOTATIONS_RECEIVED: {S.ENGINEERING_REVIEW, S.SOURCING, S.REJECTED},
    S.ENGINEERING_REVIEW: {S.TECHNICAL_CLARIFICATION_REQUIRED, S.CONDITIONAL_RECOMMENDATION, S.TECHNICALLY_APPROVED,
                           S.SOURCING, S.RETURNED_FOR_REVISION, S.REJECTED},
    S.TECHNICAL_CLARIFICATION_REQUIRED: {S.ENGINEERING_REVIEW, S.QUOTATIONS_RECEIVED, S.SOURCING, S.REJECTED},
    S.CONDITIONAL_RECOMMENDATION: {S.TECHNICALLY_APPROVED, S.MANAGER_APPROVAL_PENDING,
                                   S.TECHNICAL_CLARIFICATION_REQUIRED, S.REJECTED},
    S.TECHNICALLY_APPROVED: {S.MANAGER_APPROVAL_PENDING, S.REJECTED},
    S.MANAGER_APPROVAL_PENDING: {S.COMMERCIALLY_APPROVED, S.RETURNED_FOR_REVISION, S.REJECTED},
    S.COMMERCIALLY_APPROVED: {S.PROCUREMENT_REVIEW, S.PO_DRAFTED, S.RETURNED_FOR_REVISION},
    S.PROCUREMENT_REVIEW: {S.PO_DRAFTED, S.RETURNED_FOR_REVISION, S.REJECTED},
    S.PO_DRAFTED: {S.READY_FOR_RELEASE, S.PROCUREMENT_REVIEW, S.RETURNED_FOR_REVISION},
    S.READY_FOR_RELEASE: {S.ORDERED_SIMULATED, S.PROCUREMENT_REVIEW},
    S.ORDERED_SIMULATED: set(),
    S.RETURNED_FOR_REVISION: {S.REQUIREMENTS_PENDING, S.SOURCING, S.ENGINEERING_REVIEW,
                              S.MANAGER_APPROVAL_PENDING, S.REJECTED},
    S.REJECTED: set(),
}
# A material change (invalidation.on_change) may reopen any post-review case, including a simulated order.
for _s in _POST_REVIEW:
    TRANSITIONS[_s] = TRANSITIONS[_s] | {r for r in REOPEN_STATES if r != _s}

GATED_STATES = {S.READY_FOR_RELEASE, S.ORDERED_SIMULATED}

# Who may move a case INTO a state (demo roles, not authentication). AGENT may only run automated steps.
_ROLE_FOR_TARGET: dict[S, set[Role]] = {
    S.TECHNICALLY_APPROVED: {Role.ENGINEER},
    S.CONDITIONAL_RECOMMENDATION: {Role.ENGINEER},
    S.TECHNICAL_CLARIFICATION_REQUIRED: {Role.ENGINEER, Role.AGENT},
    S.COMMERCIALLY_APPROVED: {Role.MANAGER},
    S.PO_DRAFTED: {Role.PROCUREMENT},
    S.READY_FOR_RELEASE: {Role.PROCUREMENT},
    S.ORDERED_SIMULATED: {Role.PROCUREMENT},
}


def can_transition(from_state: S, to_state: S) -> tuple[bool, str]:
    from_state, to_state = S(from_state), S(to_state)
    if to_state in TRANSITIONS.get(from_state, set()):
        note = " (requires release_gates.check to pass)" if to_state in GATED_STATES else ""
        return True, f"{from_state.value} -> {to_state.value} is permitted{note}"
    allowed = ", ".join(sorted(s.value for s in TRANSITIONS.get(from_state, set()))) or "none (terminal state)"
    return False, f"{from_state.value} -> {to_state.value} is not a permitted transition; allowed: {allowed}"


def transition(case_state: S, to_state: S, actor: str, role: Role) -> S:
    ok, reason = can_transition(case_state, to_state)
    if not ok:
        raise IllegalTransition(reason)
    roles = _ROLE_FOR_TARGET.get(S(to_state))
    if roles and Role(role) not in roles:
        raise IllegalTransition(f"{actor} ({Role(role).value}) may not move a case to {S(to_state).value}; "
                                f"requires {', '.join(r.value for r in roles)}")
    return S(to_state)
