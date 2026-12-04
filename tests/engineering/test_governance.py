"""E6 — governance: state machine, approvals, release gates, invalidation (spec §20 cases 15–17)."""
import json
from datetime import timedelta

import pytest

from equiva.engineering.fixtures import DEMO_DIR, demo_quotes, demo_spool_plan
from equiva.engineering.modifications import evaluate_spool
from equiva.engineering.verify import verify
from equiva.governance import approvals as ap
from equiva.governance import invalidation, release_gates, state_machine
from equiva.governance.state_machine import IllegalTransition
from equiva.schemas import (ApprovalDecision as D, ApprovalKind as K, ApprovalRecord, CaseSnapshot, CheckStatus,
                            PerformanceCurve, Role, WorkflowState as S)
from equiva.services import governance_svc as svc

CASE = "case_chwp001"


@pytest.fixture
def c2(cat):
    """cfg_C revision 2: vendor clarification supplied a tabulated NPSHr curve (supplier_scenarios/ven_3)."""
    sc = json.loads((DEMO_DIR / "supplier_scenarios/ven_3_charlie.json").read_text(encoding="utf-8"))
    p = sc["expected_extraction"]["clarification_npshr_points"]
    c = cat["cfg_C"]
    npshr = PerformanceCurve(configuration_id="cfg_C", kind="npshr", q_points=p["q"], y_points=p["npshr_m"],
                             q_min_valid=80, q_max_valid=120, speed_rpm=1450, impeller_mm=262)
    return c.model_copy(update={"revision": 2, "curves": c.curves + [npshr]})


@pytest.fixture
def snap(c2, system):
    plan = demo_spool_plan()
    res = evaluate_spool(c2, system, plan).after
    q = demo_quotes()["cfg_C"].model_copy(update={"configuration_code": c2.configuration_code})
    return CaseSnapshot(case_id=CASE, state=S.ENGINEERING_REVIEW, current_day=5, candidate_id="cfg_C",
                        configuration=c2, engineering_result=res, modification=plan, quote=q)


_t = [0]


def mk(snap, kind, role, decision=D.APPROVED, **kw):
    _t[0] += 1
    base = dict(case_id=snap.case_id, kind=kind, decision=decision, actor=f"demo-{role.value.lower()}", role=role,
                candidate_id=snap.candidate_id,
                configuration_revision=snap.configuration.revision if snap.configuration else None,
                requirements_revision=snap.requirements_revision,
                quote_revision=snap.quote.revision if snap.quote else None,
                modification_revision=snap.modification.revision if snap.modification else None)
    base.update(kw)
    a = ApprovalRecord(**base)
    return a.model_copy(update={"created_at": a.created_at + timedelta(seconds=_t[0])})


def record(snap, a):
    v = ap.validate(snap, a)
    assert v.allowed, v.reasons
    return snap.model_copy(update={"approvals": snap.approvals + [a],
                                   "state": v.next_state or snap.state})


def clear_all_unknowns(snap):
    for c in ap.uncleared_unknowns(snap):
        snap = record(snap, mk(snap, K.ENGINEERING_CLEARANCE, Role.ENGINEER, check_id=ap.check_ref(c),
                               comments="Specialist review completed (SYNTHETIC demo clearance input)"))
    return snap


def full_approval(snap):
    snap = record(snap, mk(snap, K.TECHNICAL, Role.ENGINEER, comments="Recommend C with spool"))
    snap = record(snap, mk(snap, K.MODIFICATION, Role.ENGINEER, comments="Spool routing approved"))
    snap = clear_all_unknowns(snap)
    snap = record(snap, mk(snap, K.COMMERCIAL, Role.MANAGER))
    snap = record(snap, mk(snap, K.PROCUREMENT, Role.PROCUREMENT))
    return snap.model_copy(update={"purchase_order_drafted": True, "state": S.PO_DRAFTED})


# ----------------------------------------------------------------------------- state machine

def test_state_machine_table():
    assert state_machine.can_transition(S.DRAFT, S.REQUIREMENTS_PENDING)[0]
    ok, reason = state_machine.can_transition(S.DRAFT, S.ORDERED_SIMULATED)
    assert not ok and "not a permitted transition" in reason
    assert not state_machine.can_transition(S.REJECTED, S.DRAFT)[0]
    assert state_machine.can_transition(S.ORDERED_SIMULATED, S.ENGINEERING_REVIEW)[0]  # living case reopen
    with pytest.raises(IllegalTransition):
        state_machine.transition(S.PROCUREMENT_REVIEW, S.PO_DRAFTED, "demo-manager", Role.MANAGER)
    assert state_machine.transition(S.PROCUREMENT_REVIEW, S.PO_DRAFTED, "p", Role.PROCUREMENT) == S.PO_DRAFTED


# ----------------------------------------------------------------------------- spec §20 cases

def test_case_15_release_before_approval_refused_with_reasons(snap):
    g = release_gates.check(snap.model_copy(update={"purchase_order_drafted": True}))
    assert not g.allowed
    text = "\n".join(g.blocking_reasons)
    for needle in ("technical) approval not recorded", "modification approval not recorded",
                   "commercial (manager) approval not recorded", "procurement authorisation not recorded",
                   "nozzle_loads"):
        assert needle in text


def test_case_16_manager_cannot_bypass_technical_failure(cat, system):
    b = cat["cfg_B"]
    res = verify(b, system).result
    q = demo_quotes()["cfg_B"]
    s = CaseSnapshot(case_id=CASE, state=S.MANAGER_APPROVAL_PENDING, current_day=3, candidate_id="cfg_B",
                     configuration=b, engineering_result=res, quote=q)
    # Even with a (wrongly recorded) technical approval present, the manager's approval is refused.
    fake_tech = mk(s, K.TECHNICAL, Role.ENGINEER)
    s = s.model_copy(update={"approvals": [fake_tech]})
    v = ap.validate(s, mk(s, K.COMMERCIAL, Role.MANAGER, comments="cheapest, approve"))
    assert not v.allowed
    assert any("technical FAIL cannot be overridden" in r and "High resistance" in r for r in v.reasons)
    assert not release_gates.check(s).allowed
    # and the engineer cannot approve it technically either
    assert not ap.validate(s, mk(s, K.TECHNICAL, Role.ENGINEER)).allowed


def test_case_17_vendor_motor_change_voids_approvals_and_reopens(snap):
    s = full_approval(snap)
    assert release_gates.check(s).allowed
    new = s.configuration.model_copy(update={"revision": 3, "motor_kw": 18.5, "full_load_current_a": 33.5,
                                             "configuration_code": "CHL-HS100-260/IMP262/1450/18.5kW/415V50Hz/SIDE"})
    impact = invalidation.diff_configuration(s.configuration, new)
    assert impact.material and impact.requires_reverification and impact.reopen_state == S.ENGINEERING_REVIEW
    assert {"motor_kw", "full_load_current_a", "configuration_code"} <= set(impact.changed_fields)
    assert {K.TECHNICAL, K.COMMERCIAL, K.PROCUREMENT} <= set(impact.void_approval_kinds)
    voided = invalidation.on_change(s.approvals, impact, "cfg_C")
    assert all(a.decision == D.VOIDED for a in voided if a.kind in (K.TECHNICAL, K.COMMERCIAL, K.PROCUREMENT))
    assert s.approvals[0].decision == D.APPROVED  # originals untouched
    s2 = s.model_copy(update={"configuration": new, "approvals": voided, "state": S.ENGINEERING_REVIEW})
    g = release_gates.check(s2)
    assert not g.allowed and any("reverify" in r for r in g.blocking_reasons)
    assert state_machine.can_transition(S.PO_DRAFTED, impact.reopen_state)[0]


# ----------------------------------------------------------------------------- full path and edge cases

def test_full_path_releases_once(snap):
    s = record(snap, mk(snap, K.TECHNICAL, Role.ENGINEER))
    assert s.state == S.CONDITIONAL_RECOMMENDATION   # spool approval + clearances outstanding
    s = snap
    s = full_approval(s)
    g = release_gates.check(s)
    assert g.allowed, g.blocking_reasons
    done = s.model_copy(update={"state": S.ORDERED_SIMULATED})
    assert not release_gates.check(done).allowed  # duplicate release refused


def test_unresolved_unknown_blocks_until_cleared(snap):
    s = record(snap, mk(snap, K.TECHNICAL, Role.ENGINEER))
    s = record(s, mk(s, K.MODIFICATION, Role.ENGINEER))
    s = record(s, mk(s, K.COMMERCIAL, Role.MANAGER))
    s = record(s, mk(s, K.PROCUREMENT, Role.PROCUREMENT)).model_copy(update={"purchase_order_drafted": True})
    g = release_gates.check(s)
    assert not g.allowed and all("unresolved mandatory check" in r for r in g.blocking_reasons)
    assert release_gates.check(clear_all_unknowns(s)).allowed


def test_clearance_rules(cat, system, snap):
    nozzle = next(c for c in snap.engineering_result.checks if c.requirement_key == "nozzle_loads")
    assert not ap.validate(snap, mk(snap, K.ENGINEERING_CLEARANCE, Role.ENGINEER, check_id=nozzle.id,
                                    comments="")).allowed  # no justification
    assert not ap.validate(snap, mk(snap, K.ENGINEERING_CLEARANCE, Role.MANAGER, check_id=nozzle.id,
                                    comments="ok")).allowed  # wrong role
    assert ap.validate(snap, mk(snap, K.ENGINEERING_CLEARANCE, Role.ENGINEER, check_id=nozzle.id,
                                comments="Nozzle loads checked by piping engineer")).allowed
    # A clearance can never override a FAIL
    b = cat["cfg_B"]
    sb = CaseSnapshot(case_id=CASE, state=S.ENGINEERING_REVIEW, candidate_id="cfg_B", configuration=b,
                      engineering_result=verify(b, system).result)
    v = ap.validate(sb, mk(sb, K.ENGINEERING_CLEARANCE, Role.ENGINEER, check_id="operating_flow@High resistance",
                           comments="accept"))
    assert not v.allowed and any("cannot override a failed check" in r for r in v.reasons)


def test_critical_unknown_blocks_technical_approval(cat, system):
    c = cat["cfg_C"]  # no NPSHr curve yet
    res = evaluate_spool(c, system, demo_spool_plan()).after
    s = CaseSnapshot(case_id=CASE, state=S.ENGINEERING_REVIEW, candidate_id="cfg_C", configuration=c,
                     engineering_result=res, modification=demo_spool_plan())
    v = ap.validate(s, mk(s, K.TECHNICAL, Role.ENGINEER))
    assert not v.allowed and any("npsh_margin" in r for r in v.reasons)


def test_stale_pin_and_expired_quote_block(snap):
    s = full_approval(snap)
    stale = mk(s, K.COMMERCIAL, Role.MANAGER, quote_revision=99)
    assert any("quote rev 99" in r for r in ap.validate(s, stale).reasons)
    expired = s.model_copy(update={"current_day": 60})
    assert any("expired" in r for r in release_gates.check(expired).blocking_reasons)
    other_cfg = s.model_copy(update={"quote": s.quote.model_copy(update={"configuration_code": "OTHER"})})
    assert any("quoted configuration OTHER" in r for r in release_gates.check(other_cfg).blocking_reasons)
    # a later REJECTED commercial decision supersedes the earlier approval
    rej = mk(s, K.COMMERCIAL, Role.MANAGER, decision=D.REJECTED)
    s_rej = s.model_copy(update={"approvals": s.approvals + [rej]})
    assert any("commercial (manager) approval not recorded" in r for r in release_gates.check(s_rej).blocking_reasons)


def test_engineering_result_must_match_configuration_revision(snap, c2):
    s = full_approval(snap)
    old = s.engineering_result.model_copy(update={"configuration_revision": 1})
    g = release_gates.check(s.model_copy(update={"engineering_result": old}))
    assert any("configuration rev 1" in r for r in g.blocking_reasons)


def test_quote_diffs():
    q = demo_quotes()["cfg_C"]
    price = invalidation.diff_quote(q, q.model_copy(update={"revision": 2, "unit_price_inr": 242000}))
    assert price.material and price.reopen_state == S.MANAGER_APPROVAL_PENDING
    assert set(price.void_approval_kinds) == {K.COMMERCIAL, K.PROCUREMENT} and not price.requires_reverification
    code = invalidation.diff_quote(q, q.model_copy(update={"configuration_code": "X/18.5kW"}))
    assert code.reopen_state == S.ENGINEERING_REVIEW and K.TECHNICAL in code.void_approval_kinds
    same = invalidation.diff_quote(q, q.model_copy(update={"revision": 2, "evidence": []}))
    assert not same.material
    both = invalidation.merge(price, code)
    assert both.reopen_state == S.ENGINEERING_REVIEW and K.TECHNICAL in both.void_approval_kinds


def test_config_evidence_only_change_is_not_material(c2):
    assert not invalidation.diff_configuration(c2, c2.model_copy(update={"revision": 3, "evidence": []})).material


def test_governance_services(snap, c2):
    assert svc.can_transition(S.DRAFT, S.ORDERED_SIMULATED).result["allowed"] is False
    r = svc.check_release(snap)
    assert r.result["allowed"] is False and r.requires_human_review and r.model_used is None
    v = svc.validate_approval(snap, mk(snap, K.COMMERCIAL, Role.MANAGER))
    assert v.result["allowed"] is False
    d = svc.diff_configuration(c2, c2.model_copy(update={"motor_kw": 18.5}))
    assert d.result["material"] and "motor_kw" in d.findings[0].business_message
    assert d.status.value == "OK"
    assert all(c.status != CheckStatus.FAIL for c in snap.engineering_result.checks if c.mandatory)
