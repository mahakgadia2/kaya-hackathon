"""Bounded modification library (spec §9). Only `discharge_spool` is implemented; the others are defined so the
library is explicit about what exists, but evaluating them returns NEEDS_HUMAN — never a guess.

A calculated pass after a modification is a screening result, not a fabrication or installation approval."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from equiva.engineering.classify import classify
from equiva.engineering.hydraulics import spool_delta_k, velocity
from equiva.engineering.interfaces import _num, _req
from equiva.engineering.scenarios import calc_evidence
from equiva.engineering.verify import verify
from equiva.schemas import (Check, CheckStatus, EngineeringResult, ModificationPlan, ModificationType,
                            ProjectSystemModel, PumpConfiguration)

VELOCITY_GUIDELINE_M_S = 3.0  # ENGINEERING_ASSUMPTION: common upper guideline for chilled-water discharge piping

_COMMON_UNSUPPORTED = ["Pump nozzle loads", "Pipe supports / pipe stress"]

LIBRARY: list[ModificationType] = [
    ModificationType(
        id="discharge_spool", name="Revised discharge pipe spool", implemented=True,
        applicability="Discharge orientation or connection size differs from the installed pipework; hydraulics "
                      "otherwise acceptable",
        required_evidence=["certified GA drawing with discharge orientation and flange", "spool geometry or "
                           "engineer-supplied added loss coefficient", "existing discharge pipe internal diameter"],
        affected_parameters=["system resistance K (all scenarios)", "operating points", "motor loading",
                             "NPSH at the new operating points", "discharge velocity"],
        dependencies=["piping engineer approval of routing", "spool fabrication", "pipe support review"],
        cost_inputs=["spool fabrication and installation cost (INR)"],
        lead_time_inputs=["fabrication + approval days", "infrastructure ready day"],
        required_approvals=["Piping engineer approval of spool routing", "Pipe support / nozzle load review"],
        unsupported_analyses=_COMMON_UNSUPPORTED),
    ModificationType(
        id="adapter_reducer", name="Flange adapter / reducer", implemented=False,
        applicability="Connection size, flange standard or pressure class differs",
        required_evidence=["both flange specifications", "adapter rating", "reducer loss coefficient"],
        affected_parameters=["system resistance K", "pressure rating", "face-to-face length"],
        dependencies=["piping engineer approval"], cost_inputs=["adapter cost"], lead_time_inputs=["supply days"],
        required_approvals=["Piping engineer approval"], unsupported_analyses=_COMMON_UNSUPPORTED),
    ModificationType(
        id="mounting", name="Revised mounting / baseplate", implemented=False,
        applicability="Footprint, centreline height or anchor pattern differs",
        required_evidence=["GA drawing", "plinth drawing", "pump + motor weight"],
        affected_parameters=["footprint", "centreline height", "alignment"],
        dependencies=["civil / structural review", "grouting cure time"], cost_inputs=["baseplate + civil cost"],
        lead_time_inputs=["fabrication + cure days"], required_approvals=["Structural engineer approval"],
        unsupported_analyses=["Foundation / structural", "Vibration"]),
    ModificationType(
        id="alt_impeller", name="Manufacturer alternative impeller diameter", implemented=False,
        applicability="Duty point mismatch correctable by a manufacturer-approved trim",
        required_evidence=["manufacturer curves for the exact trimmed diameter (head, efficiency, NPSHr, power)"],
        affected_parameters=["head curve", "efficiency", "NPSHr", "shaft power"],
        dependencies=["manufacturer confirmation"], cost_inputs=["trim / impeller cost"],
        lead_time_inputs=["factory lead time"], required_approvals=["Mechanical engineer approval"],
        unsupported_analyses=["Affinity-law scaling is not accepted as evidence"]),
    ModificationType(
        id="alt_motor", name="Manufacturer compatible motor", implemented=False,
        applicability="Motor rating, voltage or frequency mismatch",
        required_evidence=["manufacturer-approved motor data sheet", "electrical supply confirmation"],
        affected_parameters=["motor rating", "FLA", "efficiency", "starter / protection"],
        dependencies=["electrical engineer review"], cost_inputs=["motor cost"], lead_time_inputs=["motor lead time"],
        required_approvals=["Electrical engineer approval"],
        unsupported_analyses=["Electrical protection coordination"]),
]


def get_type(type_id: str) -> Optional[ModificationType]:
    return next((m for m in LIBRARY if m.id == type_id), None)


class ModificationNotImplemented(ValueError):
    pass


@dataclass
class SpoolEvaluation:
    before: EngineeringResult
    after: EngineeringResult
    new_failures: list[str]
    delta_k: float
    k_flow_unit: str
    derivation: Optional[dict] = None
    assumptions: list[str] = field(default_factory=list)
    resolved_checks: list[str] = field(default_factory=list)
    velocity_check: Optional[Check] = None


def _reference_flow(system: ProjectSystemModel) -> tuple[float, str]:
    duty = _req(system, "duty_flow")
    if duty is not None and _num(duty.value) is not None and (duty.unit in (None, "m3/h")):
        return _num(duty.value), "design duty flow"
    nominal = next((s for s in system.scenarios if "nominal" in s.name.lower()), system.scenarios[0])
    return (nominal.q_min + nominal.q_max) / 2, f"mid-point of the '{nominal.name}' allowed range"


def _key(c: Check) -> tuple:
    return (c.requirement_key, c.scenario)


def evaluate_spool(config: PumpConfiguration, system: ProjectSystemModel, plan: ModificationPlan,
                   requirements_revision: int = 1) -> SpoolEvaluation:
    if plan.type_id != "discharge_spool":
        raise ModificationNotImplemented(f"modification type {plan.type_id!r} is not implemented")
    assumptions: list[str] = ["A calculated pass is a screening result, not a fabrication or installation approval"]
    derivation = None
    if plan.geometry is not None:
        q_ref, why = _reference_flow(system)
        dk, derivation = spool_delta_k(plan.geometry, plan.k_flow_unit, q_ref)
        assumptions.append(f"ΔK derived by Darcy–Weisbach (Swamee–Jain f at Q={q_ref:g} m3/h, {why}); f held "
                           "constant across scenarios")
    elif plan.delta_k is not None:
        dk = plan.delta_k
        assumptions.append(f"ΔK = {dk:g} m/({plan.k_flow_unit})^2 supplied as an input "
                           f"({plan.provenance.value}), not derived from a spool design")
    else:
        raise ValueError("ModificationPlan needs delta_k or geometry")

    before = verify(config, system, requirements_revision=requirements_revision).result
    v = verify(config, system, delta_k=dk, delta_k_unit=plan.k_flow_unit, modification_id=plan.id,
               requirements_revision=requirements_revision)
    after = v.result
    assumptions += v.assumptions

    approvals = plan.required_approvals or get_type("discharge_spool").required_approvals
    resolved: list[str] = []
    for c in after.checks:
        if c.status == CheckStatus.FAIL and c.resolvable_by_modification == "discharge_spool":
            c.status = CheckStatus.PASS
            c.requires_human_review = True
            c.message = (f"{c.message} — resolved by discharge spool, subject to: " + "; ".join(approvals))
            resolved.append(c.requirement_key)

    pipe_id = plan.geometry.pipe_id_mm if plan.geometry else system.discharge_pipe_id_mm
    qs = [op.q_m3h for op in after.operating_points if op.q_m3h is not None]
    vcheck: Optional[Check]
    if pipe_id and qs:
        vmax = velocity(max(qs), pipe_id)
        after.calculated_values["spool_velocity_max_m_s"] = round(vmax, 3)
        ok = vmax <= VELOCITY_GUIDELINE_M_S
        vcheck = Check(requirement_key="spool_velocity", category="mechanical", scenario="envelope",
                       status=CheckStatus.PASS if ok else CheckStatus.FAIL, mandatory=False,
                       required=f"<= {VELOCITY_GUIDELINE_M_S:g} m/s (guideline, ENGINEERING_ASSUMPTION)",
                       observed=f"{vmax:.2f} m/s at {max(qs):.2f} m3/h in ID {pipe_id:g} mm",
                       margin=round(VELOCITY_GUIDELINE_M_S - vmax, 3), requires_human_review=not ok,
                       calc_evidence=[calc_evidence(f"v = Q/A = ({max(qs):.2f}/3600)/(pi*({pipe_id:g}/1000)^2/4)")],
                       message=f"Spool velocity {vmax:.2f} m/s " + ("within" if ok else "above")
                               + f" the {VELOCITY_GUIDELINE_M_S:g} m/s guideline — review noise/erosion")
    else:
        vcheck = Check(requirement_key="spool_velocity", category="mechanical", status=CheckStatus.UNKNOWN,
                       mandatory=False, requires_human_review=True, required="velocity guideline",
                       message="Spool velocity not evaluated — spool / discharge pipe internal diameter not given")
    after.checks.append(vcheck)
    for name in (plan.unsupported_analyses or get_type("discharge_spool").unsupported_analyses):
        after.checks.append(Check(requirement_key=f"spool:{name}", category="unsupported",
                                  status=CheckStatus.UNKNOWN, mandatory=True, requires_human_review=True,
                                  required="specialist analysis",
                                  message=f"{name} for the spool: not implemented — requires specialist review"))
    after.classification = classify(after.checks, modification_applied=True)

    b = {_key(c): c for c in before.checks}
    new_failures = [f"{c.requirement_key}{' [' + c.scenario + ']' if c.scenario else ''}: {c.message}"
                    for c in after.checks
                    if c.status == CheckStatus.FAIL and c.mandatory
                    and (_key(c) not in b or b[_key(c)].status != CheckStatus.FAIL)]
    return SpoolEvaluation(before=before, after=after, new_failures=new_failures, delta_k=dk,
                           k_flow_unit=plan.k_flow_unit, derivation=derivation,
                           assumptions=list(dict.fromkeys(assumptions)), resolved_checks=resolved,
                           velocity_check=vcheck)


def apply_discharge_spool(config: PumpConfiguration, system: ProjectSystemModel, plan: ModificationPlan
                          ) -> tuple[EngineeringResult, EngineeringResult, list[str]]:
    e = evaluate_spool(config, system, plan)
    return e.before, e.after, e.new_failures
