"""Living cases (spec §12): diff two revisions, decide which approvals are void and which stage reopens."""
from __future__ import annotations

from typing import Any

from equiva.schemas import (ApprovalDecision, ApprovalKind as K, ApprovalRecord, ChangeImpact, PumpConfiguration,
                            QuoteRevision, WorkflowState as S)

ALL_KINDS = [K.TECHNICAL, K.MODIFICATION, K.ENGINEERING_CLEARANCE, K.COMMERCIAL, K.PROCUREMENT]
COMMERCIAL_KINDS = [K.COMMERCIAL, K.PROCUREMENT]

_CONFIG_IGNORE = {"revision", "evidence", "provenance"}
_CURVE_IGNORE = {"id", "evidence"}
_QUOTE_IGNORE = {"id", "revision", "evidence", "source_message_id", "missing_fields", "contradictions",
                 "provenance"}
_QUOTE_TECHNICAL = {"configuration_code", "candidate_id", "technical_exceptions", "attached_documents"}


def _curves(cfg: PumpConfiguration) -> list[dict]:
    return sorted((c.model_dump(exclude=_CURVE_IGNORE) for c in cfg.curves), key=lambda d: (d["kind"], str(d)))


def _diff(old: dict, new: dict) -> dict[str, list[Any]]:
    return {k: [old.get(k), new.get(k)] for k in sorted(set(old) | set(new)) if old.get(k) != new.get(k)}


def diff_configuration(old: PumpConfiguration, new: PumpConfiguration) -> ChangeImpact:
    o = old.model_dump(exclude=_CONFIG_IGNORE | {"curves"})
    n = new.model_dump(exclude=_CONFIG_IGNORE | {"curves"})
    changed = _diff(o, n)
    if _curves(old) != _curves(new):
        changed["curves"] = [[c["kind"] for c in _curves(old)], [c["kind"] for c in _curves(new)]]
    if not changed:
        return ChangeImpact(reasons=["no material change (evidence/provenance/revision only)"])
    return ChangeImpact(changed_fields=changed, material=True, void_approval_kinds=list(ALL_KINDS),
                        reopen_state=S.ENGINEERING_REVIEW, requires_reverification=True,
                        reasons=[f"configuration changed: {', '.join(changed)} — approval of one configuration never "
                                 "carries over to a materially different one; reverify and re-approve"])


def diff_quote(old: QuoteRevision, new: QuoteRevision) -> ChangeImpact:
    changed = _diff(old.model_dump(exclude=_QUOTE_IGNORE), new.model_dump(exclude=_QUOTE_IGNORE))
    if not changed:
        return ChangeImpact(reasons=["no material change to the quote"])
    technical = sorted(set(changed) & _QUOTE_TECHNICAL)
    if technical:
        return ChangeImpact(changed_fields=changed, material=True, void_approval_kinds=list(ALL_KINDS),
                            reopen_state=S.ENGINEERING_REVIEW, requires_reverification=True,
                            reasons=[f"quote changes the offered equipment ({', '.join(technical)}) — "
                                     "reverify engineering and re-approve"])
    return ChangeImpact(changed_fields=changed, material=True, void_approval_kinds=list(COMMERCIAL_KINDS),
                        reopen_state=S.MANAGER_APPROVAL_PENDING, requires_reverification=False,
                        reasons=[f"commercial terms changed ({', '.join(changed)}) — commercial and procurement "
                                 "approvals must be renewed"])


def merge(*impacts: ChangeImpact) -> ChangeImpact:
    """Combine impacts (e.g. a vendor revision that changes both configuration and quote)."""
    material = [i for i in impacts if i.material]
    if not material:
        return ChangeImpact(reasons=[r for i in impacts for r in i.reasons])
    kinds = [k for k in ALL_KINDS if any(k in i.void_approval_kinds for i in material)]
    reopen = S.ENGINEERING_REVIEW if any(i.reopen_state == S.ENGINEERING_REVIEW for i in material) \
        else S.MANAGER_APPROVAL_PENDING
    fields: dict = {}
    for i in material:
        fields.update(i.changed_fields)
    return ChangeImpact(changed_fields=fields, material=True, void_approval_kinds=kinds, reopen_state=reopen,
                        requires_reverification=any(i.requires_reverification for i in material),
                        reasons=[r for i in material for r in i.reasons])


def on_change(approvals: list[ApprovalRecord], impact: ChangeImpact, candidate_id: str | None = None
              ) -> list[ApprovalRecord]:
    """Return the approvals with affected ones VOIDED (new objects; stored revisions are never mutated)."""
    out = []
    for a in approvals:
        hit = impact.material and a.kind in impact.void_approval_kinds and a.decision == ApprovalDecision.APPROVED \
            and (candidate_id is None or a.candidate_id == candidate_id)
        out.append(a.model_copy(update={"decision": ApprovalDecision.VOIDED,
                                        "voided_reason": "; ".join(impact.reasons)}) if hit else a)
    return out
