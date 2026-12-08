"""Engineering specialist tools (Agent 3). OWNER: engineering teammate (Udityt0989).

Stateless: inputs are full Pydantic models, so Amber (or any MCP client) can call these without our DB.
The orchestrator (equiva/workflow) loads/persists around them. All numbers come from equiva/engineering/*.
No LLM is used here (model_used=None).
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from equiva.engineering.coordination import coordination_impact
from equiva.engineering.equipment.switchgear import SwitchgearConfiguration, SwitchgearSystem
from equiva.engineering import affinity, confidence, stability
from equiva.engineering.curves import get_curve
from equiva.engineering.interfaces import check_interfaces
from equiva.engineering.modifications import LIBRARY, ModificationNotImplemented, evaluate_spool, get_type
from equiva.engineering.npsh import check_npsh
from equiva.engineering.power import check_motor
from equiva.engineering.scenarios import calc_evidence, evaluate_envelope
from equiva.engineering.solver import system_head
from equiva.engineering.units import k_to_m3h
from equiva.engineering.verify import verify
from equiva.schemas import (Check, CheckStatus, Classification, DataProvenance, EngineeringResult, Finding,
                            ModificationPlan, OperatingPoint, ProjectSystemModel, PumpConfiguration, ToolResponse,
                            ToolStatus, VerificationStatus)
from equiva.services._common import timed

SCREENING_NOTE = ("Engineering screening result requiring responsible engineering review; not an approval "
                  "for purchase, fabrication or installation.")

_SCENARIO_PLAIN = {
    "high": "when system resistance rises (e.g. fouled strainers, partly closed valves)",
    "low": "when system resistance is low (clean system, valves fully open)",
    "nominal": "at the design condition",
}


def _plain(scenario: Optional[str]) -> str:
    s = (scenario or "").lower()
    return next((v for k, v in _SCENARIO_PLAIN.items() if k in s), f"in the '{scenario}' scenario")


def _label(cfg: PumpConfiguration) -> str:
    return f"{cfg.manufacturer} {cfg.model}"


# ----------------------------------------------------------------------------- shared helpers

def _quality(config: PumpConfiguration, system: ProjectSystemModel, ops: list[OperatingPoint],
             checks: list[Check], not_specified: list[str],
             stab: Optional[stability.Stability] = None) -> confidence.EvidenceQuality:
    prov = config.provenance
    authority = {DataProvenance.REAL_SOURCE: 1.0, DataProvenance.USER_PROVIDED: 1.0}.get(prov, 0.5)
    mand = [c for c in checks if c.mandatory and c.category != "unsupported"]
    if any(c.status == CheckStatus.UNKNOWN for c in mand):
        completeness = 0.0
    elif not_specified:
        completeness = 0.5
    else:
        completeness = 1.0
    evs = [e for c in config.curves for e in c.evidence] + list(config.evidence) + \
        [e for r in system.requirements for e in r.evidence]
    if any(r.conflict for r in system.requirements if r.mandatory) or \
            any(e.verification_status == VerificationStatus.CONFLICTING for e in evs):
        extraction = 0.0
    elif evs and all(e.verification_status in (VerificationStatus.HUMAN_VERIFIED, VerificationStatus.CROSS_CHECKED)
                     for e in evs):
        extraction = 1.0
    else:
        extraction = 0.5
    consistency = 1.0 if all(c.configuration_id in ("", config.id) for c in config.curves) else 0.0
    head, _ = get_curve(config, "head")
    applic = 1.0
    if any(op.q_m3h is None for op in ops) or head is None:
        applic = 0.0
    else:
        edge = 0.05 * (head.q_max - head.q_min)
        if any(min(op.q_m3h - head.q_min, head.q_max - op.q_m3h) < edge for op in ops):
            applic = 0.5
    near = False
    for c in checks:
        if c.category == "hydraulic" and c.status != CheckStatus.UNKNOWN and c.observed:
            q = float(c.observed.split()[0])
            sc = next((s for s in system.scenarios if s.name == c.scenario), None)
            if sc and (confidence.near(q, sc.q_min) or confidence.near(q, sc.q_max)):
                near = True
        # rubric: "within 2 % of a threshold" applies to every mandatory numeric limit, not only flow
        if c.category == "motor" and c.mandatory and c.margin is not None and c.required:
            limit = _first_number(c.required)
            if limit and abs(c.margin) < 0.02 * limit:
                near = True
    spans = stab is not None and not stab.stable
    uncertainty = 0.0 if spans else (0.5 if near else 1.0)
    return confidence.score({"source_authority": authority, "completeness": completeness,
                             "extraction_verification": extraction, "configuration_consistency": consistency,
                             "model_applicability": applic, "known_uncertainty": uncertainty},
                            provenance=prov, near_threshold=near or spans)


def _findings(config: PumpConfiguration, checks: list[Check]) -> list[Finding]:
    out: list[Finding] = []
    name = _label(config)
    for c in checks:
        ev = c.calc_evidence + c.spec_evidence + c.submittal_evidence
        if c.status == CheckStatus.FAIL and c.mandatory:
            if c.category == "hydraulic":
                q, lo = _first_number(c.observed or ""), _first_number(c.required or "")
                more = q is not None and lo is not None and q > lo
                biz = (f"{name} would deliver {'too much flow,' if more else 'only'} {c.observed} "
                       f"{_plain(c.scenario)} — {'above' if more else 'below'} the required {c.required}."
                       if c.margin is not None and c.margin < 0 else c.message)
            elif c.resolvable_by_modification:
                biz = (f"{name}: {c.message}. A bounded modification ({c.resolvable_by_modification}) may "
                       "resolve this, subject to engineering approval.")
            else:
                biz = f"{name} does not meet a mandatory requirement: {c.message}"
            out.append(Finding(severity="blocking", message=c.message, business_message=biz, evidence=ev))
        elif c.status == CheckStatus.UNKNOWN and c.mandatory and c.category != "unsupported":
            out.append(Finding(severity="warning", message=c.message,
                               business_message=f"Missing evidence for {name}: {c.message}. Cannot be approved "
                                                "until this is supplied or reviewed.", evidence=ev))
    return out


def _missing(checks: list[Check], not_specified: list[str]) -> list[str]:
    m = [c.message for c in checks if c.status == CheckStatus.UNKNOWN and c.category != "unsupported"]
    m += [f"requirement '{k}' not provided in the specification (not checked)" for k in not_specified]
    return list(dict.fromkeys(m))


def _plot(config: PumpConfiguration, system: ProjectSystemModel, ops: list[OperatingPoint],
          delta_k_m3h: float = 0.0) -> dict:
    head, _ = get_curve(config, "head")
    if head is None:
        return {"curve_plot": None, "system_curves": {}, "operating_points": [op.model_dump() for op in ops]}
    q, h = head.sample(81)
    qs = np.linspace(0, head.q_max, 61)
    systems = {sc.name: {"q": [float(x) for x in qs],
                         "h": [system_head(float(x), sc, delta_k_m3h) for x in qs],
                         "q_min": sc.q_min, "q_max": sc.q_max}
               for sc in system.scenarios}
    return {"curve_plot": {"q": q, "h": h, "q_min_valid": head.q_min, "q_max_valid": head.q_max,
                           "label": _label(config)},
            "system_curves": systems, "operating_points": [op.model_dump() for op in ops]}


def _status(checks: list[Check]) -> ToolStatus:
    if any(c.status == CheckStatus.UNKNOWN and c.mandatory and c.category != "unsupported" for c in checks):
        return ToolStatus.PARTIAL
    return ToolStatus.OK


# ----------------------------------------------------------------------------- tools

def verify_operating_envelope(configuration: PumpConfiguration, system: ProjectSystemModel,
                              modification: Optional[ModificationPlan] = None) -> ToolResponse:
    """Solve the pump/system intersection for every scenario (with modification ΔK if given).
    result = {"operating_points": [OperatingPoint...], "curve_plot": {"q": [...], "h": [...]},
              "system_curves": {scenario_name: {"q": [...], "h": [...]}}, "checks": [Check...]}
    Each scenario -> a hydraulic Check (PASS/FAIL/UNKNOWN). Never extrapolate the curve."""
    t: dict = {}
    with timed(t):
        dk, unit, assumptions = 0.0, "m3/h", []
        if modification is not None and modification.delta_k is not None:
            dk, unit = modification.delta_k, modification.k_flow_unit
            assumptions.append(f"Modification ΔK {dk:g} m/({unit})^2 added to every scenario")
        ops, checks = evaluate_envelope(configuration, system, dk, unit)
        q = _quality(configuration, system, ops, checks, [])
        values = {f"q_m3h[{op.scenario}]": None if op.q_m3h is None else round(op.q_m3h, 4) for op in ops}
        values.update({f"h_m[{op.scenario}]": None if op.h_m is None else round(op.h_m, 4) for op in ops})
        result = _plot(configuration, system, ops, k_to_m3h(dk, unit) if dk else 0.0)
        result["checks"] = [c.model_dump() for c in checks]
    return ToolResponse(
        tool_name="verify_operating_envelope", candidate_id=configuration.id,
        configuration_revision=configuration.revision, status=_status(checks), result=result,
        findings=_findings(configuration, checks), calculated_values=values,
        evidence=[e for c in checks for e in c.calc_evidence], confidence_score=q.score,
        assumptions=assumptions + q.reasons + ["Closed loop: net static head as given per scenario",
                                               "Curves never extrapolated beyond the verified range",
                                               SCREENING_NOTE],
        missing_information=_missing(checks, []),
        requires_human_review=q.requires_human_review or any(c.status != CheckStatus.PASS for c in checks),
        execution_time_ms=t["ms"], model_used=None)


def check_equipment_interfaces(configuration: PumpConfiguration, system: ProjectSystemModel) -> ToolResponse:
    """Suction (NPSH), motor loading (shaft power across range), electrical, mechanical, material checks,
    plus explicit UNKNOWN rows for unsupported analyses. result = {"checks": [Check...]}"""
    t: dict = {}
    with timed(t):
        ops, _ = evaluate_envelope(configuration, system)
        npsh, a1, v1 = check_npsh(configuration, system, ops)
        motor, a2, v2 = check_motor(configuration, system, ops)
        iface, ns = check_interfaces(configuration, system)
        checks = npsh + motor + iface
        q = _quality(configuration, system, ops, checks, ns)
    return ToolResponse(
        tool_name="check_equipment_interfaces", candidate_id=configuration.id,
        configuration_revision=configuration.revision, status=_status(checks),
        result={"checks": [c.model_dump() for c in checks]}, findings=_findings(configuration, checks),
        calculated_values={**v1, **v2}, evidence=[e for c in checks for e in c.calc_evidence],
        confidence_score=q.score, assumptions=list(dict.fromkeys(a1 + a2)) + q.reasons + [SCREENING_NOTE],
        missing_information=_missing(checks, ns), requires_human_review=True,
        execution_time_ms=t["ms"], model_used=None)


def _first_number(text: str) -> Optional[float]:
    import re
    m = re.search(r"[-+]?\d+(?:\.\d+)?", text)
    return float(m.group()) if m else None


def _verify_response(tool: str, configuration: PumpConfiguration, system: ProjectSystemModel,
                     result: EngineeringResult, assumptions: list[str], ns: list[str], ms: float,
                     stab: Optional[stability.Stability] = None) -> ToolResponse:
    q = _quality(configuration, system, result.operating_points, result.checks, ns, stab)
    if stab is not None:
        result.calculated_values["verdict_stable_head_pm3pct"] = stab.stable
        assumptions = assumptions + [f"Sensitivity: {stab.reason()} (ENGINEERING_ASSUMPTION ±"
                                     f"{stab.tolerance:.0%} head)"]
    findings = _findings(configuration, result.checks)
    cls = result.classification
    biz = {
        Classification.DIRECT_EQUIVALENT: "meets every in-scope mandatory check in all scenarios; still needs "
                                          "engineering sign-off on the unsupported analyses before release",
        Classification.CONDITIONAL_EQUIVALENT: "could work, but only with the listed modification, evidence or "
                                               "approvals",
        Classification.INCOMPATIBLE: "fails a mandatory requirement that no implemented modification fixes",
        Classification.INSUFFICIENT_EVIDENCE: "cannot be assessed yet — critical data is missing",
    }[cls]
    findings.insert(0, Finding(severity="info" if cls == Classification.DIRECT_EQUIVALENT else "warning",
                               message=f"Classification: {cls.value}",
                               business_message=f"{_label(configuration)} {biz}."))
    unsupported = [c.message for c in result.checks if c.category == "unsupported"]
    return ToolResponse(
        tool_name=tool, candidate_id=configuration.id, configuration_revision=configuration.revision,
        status=_status(result.checks), result=result.model_dump(), findings=findings,
        calculated_values=result.calculated_values,
        evidence=[e for c in result.checks for e in c.calc_evidence], confidence_score=q.score,
        assumptions=assumptions + q.reasons + unsupported + [SCREENING_NOTE],
        missing_information=_missing(result.checks, ns), requires_human_review=True,
        execution_time_ms=ms, model_used=None)


def verify_candidate(configuration: PumpConfiguration, system: ProjectSystemModel,
                     modification: Optional[ModificationPlan] = None) -> ToolResponse:
    """Full verification = envelope + interfaces + classification. result = EngineeringResult.
    With an implemented modification, the result is the post-modification EngineeringResult."""
    if modification is not None:
        r = evaluate_modification(configuration, system, modification)
        if r.status in (ToolStatus.ERROR, ToolStatus.NEEDS_HUMAN):
            return r.model_copy(update={"tool_name": "verify_candidate"})
        after = EngineeringResult.model_validate(r.result["after"])
        after.calculated_values["coordination_impact"] = coordination_impact(configuration, after, modification)
        return r.model_copy(update={"tool_name": "verify_candidate", "result": after.model_dump(),
                                    "calculated_values": {**r.calculated_values,
                                                          "coordination_impact": after.calculated_values[
                                                              "coordination_impact"]}})
    t: dict = {}
    with timed(t):
        v = verify(configuration, system)
        stab = stability.check(lambda cfg: verify(cfg, system).result.classification, configuration,
                               v.result.classification)
        v.result.calculated_values["coordination_impact"] = coordination_impact(configuration, v.result)
    return _verify_response("verify_candidate", configuration, system, v.result, v.assumptions, v.not_specified,
                            t["ms"], stab)


def evaluate_modification(configuration: PumpConfiguration, system: ProjectSystemModel,
                          modification: ModificationPlan) -> ToolResponse:
    """Counterfactual: before/after EngineeringResult for an implemented modification type.
    result = {"before": EngineeringResult, "after": EngineeringResult, "delta": {...},
              "new_failures": [...], "modification": ModificationPlan}"""
    mtype = get_type(modification.type_id)
    if mtype is None or not mtype.implemented:
        return ToolResponse(
            tool_name="evaluate_modification", candidate_id=configuration.id,
            configuration_revision=configuration.revision, status=ToolStatus.NEEDS_HUMAN,
            result={"modification_type": mtype.model_dump() if mtype else None},
            findings=[Finding(severity="blocking",
                              message=f"modification type {modification.type_id!r} not implemented",
                              business_message="This kind of modification needs a specialist engineer; Equiva "
                                               "does not estimate it.")],
            missing_information=[f"engineering assessment of {modification.type_id}"],
            requires_human_review=True, model_used=None,
            errors=[f"modification type {modification.type_id!r} not implemented"])
    t: dict = {}
    try:
        with timed(t):
            e = evaluate_spool(configuration, system, modification)
            stab = stability.check(lambda cfg: evaluate_spool(cfg, system, modification).after.classification,
                                   configuration, e.after.classification)
    except (ModificationNotImplemented, ValueError) as exc:
        return ToolResponse(tool_name="evaluate_modification", candidate_id=configuration.id,
                            configuration_revision=configuration.revision, status=ToolStatus.ERROR,
                            errors=[str(exc)], requires_human_review=True)
    plan = modification.model_copy(update={"delta_k": e.delta_k})
    before_q = {op.scenario: op.q_m3h for op in e.before.operating_points}
    delta = {op.scenario: {"q_before": before_q.get(op.scenario), "q_after": op.q_m3h,
                           "dq": None if op.q_m3h is None or before_q.get(op.scenario) is None
                           else round(op.q_m3h - before_q[op.scenario], 4)}
             for op in e.after.operating_points}
    head, _ = get_curve(configuration, "head")
    ops_plot = _plot(configuration, system, e.after.operating_points,
                     k_to_m3h(e.delta_k, e.k_flow_unit)) if head else {}
    resp = _verify_response("evaluate_modification", configuration, system, e.after, e.assumptions, [], t["ms"], stab)
    findings = list(resp.findings)
    for nf in e.new_failures:
        findings.append(Finding(severity="blocking", message=f"New failure caused by the modification: {nf}",
                                business_message="The modification itself creates a new problem: " + nf))
    if e.resolved_checks:
        findings.append(Finding(severity="info", message="Resolved by spool (subject to approvals): "
                                + ", ".join(e.resolved_checks),
                                business_message="The discharge spool addresses the connection mismatch, "
                                                 "pending piping and support approvals."))
    values = dict(e.after.calculated_values)
    values.update({"delta_k": e.delta_k, "k_flow_unit": e.k_flow_unit,
                   "modification_cost_inr": modification.cost_inr, "modification_extra_days": modification.extra_days})
    return resp.model_copy(update={
        "result": {"before": e.before.model_dump(), "after": e.after.model_dump(), "delta": delta,
                   "new_failures": e.new_failures, "modification": plan.model_dump(),
                   "derivation": e.derivation, "required_approvals": plan.required_approvals
                   or mtype.required_approvals, "plot_after": ops_plot},
        "findings": findings, "calculated_values": values,
        "status": ToolStatus.PARTIAL if e.new_failures else resp.status})


def screen_speed_or_impeller_change(configuration: PumpConfiguration, system: ProjectSystemModel) -> ToolResponse:
    """Affinity-law ESTIMATE of the running speed (rpm / drive Hz) or impeller diameter (mm) at which this pump
    would pass every flow, NPSH, motor and casing-pressure check in every scenario of this system.

    For near-miss pumps: the answer becomes a precise question to the manufacturer. It is never evidence and
    never changes the classification; only certified curves at that exact speed/diameter can be verified.
    result = {"classification_unchanged", "already_feasible", "windows_s", "nearest_s", "speed", "impeller",
              "blocking_at_current", "not_addressed", "clarification_questions"}"""
    t: dict = {}
    with timed(t):
        base = verify(configuration, system).result
        sc = affinity.screen(configuration, system)
    sp, imp = sc.options["speed"], sc.options["impeller"]
    label = _label(configuration)
    findings: list[Finding] = []
    questions: list[str] = []
    if sc.already_feasible:
        findings.append(Finding(severity="info", message="Passes the affected checks at the current speed/diameter",
                                business_message=f"{label} already works hydraulically as offered; no speed or "
                                                 "impeller change is needed."))
    elif sc.windows:
        sp_w, imp_w = sp.get("windows", []), imp.get("windows", [])
        hz = sp.get("drive_frequency_hz", [])
        rng = lambda w, u: " or ".join(f"{a:g}–{b:g} {u}" for a, b in w)   # noqa: E731
        width = max(w.s_max - w.s_min for w in sc.windows)
        findings.append(Finding(
            severity="warning", message=f"Affinity estimate: feasible for speed/diameter ratio "
            + ", ".join(f"{w.s_min:.5f}–{w.s_max:.5f}" for w in sc.windows)
            + f" (limited below by {', '.join(sc.windows[0].binding_low) or 'search range'}, above by "
            f"{', '.join(sc.windows[-1].binding_high) or 'search range'})",
            business_message=f"{label} does not work as offered, but would be expected to at "
            + (f"{rng(sp_w, 'rpm')}" + (f" (drive output {rng(hz, 'Hz')})" if hz else "") if sp_w else "another speed")
            + (f" or with a {rng(imp_w, 'mm')} impeller" if imp_w else "")
            + ". This is an estimate to ask the manufacturer about, not a verified result."
            + (" The window is very narrow, so it depends on certified curves." if width < 0.02 else "")))
        ask = []
        if sp_w:
            ask.append(f"a running speed of {rng(sp_w, 'rpm')}" + (f" (variable-frequency drive output {rng(hz, 'Hz')})" if hz else ""))
        if imp_w:
            ask.append(f"an impeller diameter of {rng(imp_w, 'mm')}")
        questions.append(f"Can {configuration.manufacturer} {configuration.model} be supplied with "
                         + " or ".join(ask) + "? Please provide certified head, efficiency, NPSHr and shaft-power "
                         "curves for that exact speed/diameter, and confirm the motor (and drive, if used) and the "
                         "casing are rated for it.")
    else:
        unknown = sorted({c.requirement_key for c in base.checks
                          if affinity.affected(c) and c.status == CheckStatus.UNKNOWN})
        findings.append(Finding(
            severity="blocking", message=f"No speed or impeller ratio in {affinity.SEARCH[0]:g}–"
            f"{affinity.SEARCH[1]:g} passes: " + ", ".join(sc.blocking_at_1),
            business_message=(f"A speed or impeller change cannot be judged for {label}: data for "
                              f"{', '.join(unknown)} is missing, and scaling cannot replace it. Get that data first."
                              if unknown else
                              f"No speed or impeller change within the usable range makes {label} work in this "
                              "system.")))
    if sc.not_addressed:
        findings.append(Finding(severity="warning", message="Not addressed by speed/impeller: " + ", ".join(sc.not_addressed),
                                business_message="Other mismatches remain whatever the speed or impeller: "
                                                 + ", ".join(sc.not_addressed) + "."))
    # Evidence rubric (docs/EVIDENCE_RUBRIC.md) applied to an estimate: the scaled pump is not a certified
    # configuration, so configuration consistency is 0 and a human must always review.
    narrow = bool(sc.windows) and max(w.s_max - w.s_min for w in sc.windows) < 0.02
    within = sc.options["speed"]["within_validity"]
    score = round(0.20 * 0.5 + 0.25 * (1.0 if sc.windows or sc.already_feasible else 0.0) + 0.15 * 0.5 + 0.15 * 0.0
                  + 0.15 * (0.5 if within else 0.0) + 0.10 * (0.0 if narrow else 0.5), 3)
    return ToolResponse(
        tool_name="screen_speed_or_impeller_change", candidate_id=configuration.id,
        configuration_revision=configuration.revision,
        status=ToolStatus.OK if sc.already_feasible else ToolStatus.NEEDS_HUMAN,
        result={"classification_unchanged": base.classification.value, "already_feasible": sc.already_feasible,
                "windows_s": [{"s_min": round(w.s_min, 6), "s_max": round(w.s_max, 6), "binding_low": w.binding_low,
                               "binding_high": w.binding_high} for w in sc.windows],
                "nearest_s": None if sc.nearest_s is None else round(sc.nearest_s, 6),
                "speed": sp, "impeller": imp, "blocking_at_current": sc.blocking_at_1,
                "not_addressed": sc.not_addressed, "clarification_questions": questions},
        findings=findings,
        evidence=[calc_evidence("Affinity laws for ratio s: Q2 = s·Q1, H2 = s²·H1, P2 = s³·P1, NPSHr2 ≈ s²·NPSHr1; "
                                "each scaled curve re-verified against every scenario")],
        confidence_score=score,
        assumptions=sc.assumptions + ["Classification is unchanged: an affinity estimate is not evidence",
                                      "Confidence scored per the evidence rubric with configuration consistency 0 "
                                      "(no certified curve exists for the scaled pump)", SCREENING_NOTE],
        missing_information=(["manufacturer-certified curves at the estimated speed/diameter"] if sc.windows
                             and not sc.already_feasible else []),
        requires_human_review=True, execution_time_ms=t["ms"], model_used=None)


def list_modification_types() -> ToolResponse:
    """The bounded modification library (implemented and not-yet-implemented types)."""
    return ToolResponse(tool_name="list_modification_types", result=[m.model_dump() for m in LIBRARY],
                        assumptions=["Only implemented types can be evaluated; others return NEEDS_HUMAN"],
                        model_used=None, execution_time_ms=0.0)


# ----------------------------------------------------------------------------- other equipment classes (T1)

def list_equipment_classes() -> ToolResponse:
    """Equipment classes Equiva can screen: required spec fields, repair library and the analyses that always stay
    UNKNOWN until a named engineer clears them. Anything else is OUT_OF_SCOPE."""
    from equiva.engineering.equipment import CLASSES
    return ToolResponse(tool_name="list_equipment_classes", result=[c.describe() for c in CLASSES.values()],
                        assumptions=["Only implemented repairs can be evaluated; others need a specialist"],
                        model_used=None, execution_time_ms=0.0)


def verify_switchgear(configuration: SwitchgearConfiguration, system: SwitchgearSystem,
                      repair_id: Optional[str] = None) -> ToolResponse:
    """Low-voltage switchgear / switchboard: deterministic checks in every operating state of the real system
    (load on the main device, available fault current vs withstand and interrupting ratings) plus voltage,
    enclosure, cable entry, working space, room length, egress and floor loading.
    configuration: SwitchgearConfiguration (dict accepted). system: SwitchgearSystem (dict accepted).
    repair_id: an implemented repair from list_equipment_classes (e.g. "top_entry_pull_section").
    result = EngineeringResult."""
    from equiva.engineering.equipment import get_class
    cls = get_class("lv_switchgear")
    try:
        cfg = SwitchgearConfiguration.model_validate(configuration)
        sysm = SwitchgearSystem.model_validate(system)
    except ValueError as e:
        return ToolResponse(tool_name="verify_switchgear", status=ToolStatus.ERROR, requires_human_review=True,
                            errors=[f"invalid input: {e}"])
    t: dict = {}
    try:
        with timed(t):
            v = cls.verify(cfg, sysm, repair_id=repair_id)
    except ValueError as e:     # an unimplemented repair
        return ToolResponse(
            tool_name="verify_switchgear", candidate_id=cfg.id, configuration_revision=cfg.revision,
            status=ToolStatus.NEEDS_HUMAN, errors=[str(e)], requires_human_review=True,
            findings=[Finding(severity="blocking", message=str(e),
                              business_message="This repair needs the manufacturer and a specialist engineer; "
                                               "Equiva does not evaluate it.")],
            missing_information=[f"engineering assessment of {repair_id}"])
    result = v.result
    checks = result.checks
    in_scope = [c for c in checks if c.category != "unsupported"]
    known = [c for c in in_scope if c.status != CheckStatus.UNKNOWN]
    dfields = ("rated_voltage_v", "bus_rating_a", "main_breaker_a", "main_breaker_100pct_rated",
               "short_circuit_rating_ka", "main_interrupting_ka", "feeder_interrupting_ka", "enclosure",
               "cable_entry", "width_mm", "depth_mm", "weight_kg")
    cited = sum(1 for f in dfields if f in cfg.field_evidence) / len(dfields)
    # a PASS within 2 % of its threshold (observed = threshold + margin) needs a closer look
    near = any(c.status == CheckStatus.PASS and c.margin is not None and _first_number(c.required or "")
               and abs(c.margin) / abs(_first_number(c.required or "")) < 0.02 for c in in_scope)
    q = confidence.score({"source_authority": 0.8, "completeness": len(known) / max(1, len(in_scope)),
                          "extraction_verification": cited, "configuration_consistency": 1.0,
                          "model_applicability": 0.8, "known_uncertainty": 0.5},
                         provenance=cfg.provenance, near_threshold=near)
    findings = _findings(cfg, checks)
    cls_v = result.classification
    biz = {
        Classification.DIRECT_EQUIVALENT: "meets every in-scope check in every operating state; protection "
                                          "coordination, arc flash and the other listed studies still need a named "
                                          "engineer before release",
        Classification.CONDITIONAL_EQUIVALENT: "could work, but only with the listed repair, evidence or approvals",
        Classification.INCOMPATIBLE: "fails a mandatory check in the real system that no implemented repair fixes",
        Classification.INSUFFICIENT_EVIDENCE: "cannot be assessed yet — critical data is missing",
    }[cls_v]
    findings.insert(0, Finding(severity="info" if cls_v == Classification.DIRECT_EQUIVALENT else "warning",
                               message=f"Classification: {cls_v.value}",
                               business_message=f"{_label(cfg)} {biz}."))
    return ToolResponse(
        tool_name="verify_switchgear", candidate_id=cfg.id, configuration_revision=cfg.revision,
        status=_status(checks), result=result.model_dump(), findings=findings,
        calculated_values=result.calculated_values, evidence=[e for c in checks for e in c.calc_evidence],
        confidence_score=q.score,
        assumptions=v.assumptions + q.reasons + [c.message for c in checks if c.category == "unsupported"]
        + [SCREENING_NOTE],
        missing_information=_missing(checks, v.not_specified), requires_human_review=True,
        execution_time_ms=t["ms"], model_used=None)
