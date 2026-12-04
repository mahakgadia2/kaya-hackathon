"""Operating envelope: one operating point and one hydraulic Check per scenario, each against its own range."""
from __future__ import annotations

from equiva.engineering.curves import get_curve
from equiva.engineering.interfaces import field_evidence
from equiva.engineering.solver import solve_operating_point
from equiva.engineering.units import k_to_m3h
from equiva.schemas import (Check, CheckStatus, EvidenceReference, ExtractionMethod, OperatingPoint,
                            ProjectSystemModel, PumpConfiguration)


def calc_evidence(excerpt: str, provenance=None) -> EvidenceReference:
    kw = {"provenance": provenance} if provenance is not None else {}
    return EvidenceReference(source_type="calculation", document_title="Equiva deterministic engineering engine",
                             excerpt=excerpt, extraction_method=ExtractionMethod.CALCULATED, **kw)


def evaluate_envelope(config: PumpConfiguration, system: ProjectSystemModel, delta_k: float = 0.0,
                      delta_k_unit: str = "m3/h") -> tuple[list[OperatingPoint], list[Check]]:
    head, issue = get_curve(config, "head")
    dk = k_to_m3h(delta_k, delta_k_unit) if delta_k else 0.0
    ops: list[OperatingPoint] = []
    checks: list[Check] = []
    head_ev = next((c.evidence for c in config.curves if c.kind == "head"), [])
    for sc in system.scenarios:
        required = f"{sc.q_min:g}-{sc.q_max:g} m3/h"
        if head is None:
            op = OperatingPoint(scenario=sc.name, k_system=k_to_m3h(sc.k_system, sc.k_flow_unit) + dk,
                                q_m3h=None, h_m=None, status=CheckStatus.UNKNOWN, note=issue or "")
            ops.append(op)
            checks.append(Check(requirement_key="operating_flow", category="hydraulic", scenario=sc.name,
                                status=CheckStatus.UNKNOWN, required=required, observed=None,
                                mandatory=sc.mandatory, requires_human_review=True,
                                message=f"{sc.name}: cannot solve operating point — {issue}",
                                submittal_evidence=field_evidence(config, "operating_flow"), spec_evidence=list(sc.evidence)))
            continue
        op = solve_operating_point(head, sc, dk)
        ops.append(op)
        k_txt = f"K={k_to_m3h(sc.k_system, sc.k_flow_unit):g}" + (f"+ΔK {dk:g}" if dk else "") + " m/(m3/h)^2"
        ev = calc_evidence(f"Solved {head.describe()} = H_sys = {sc.h_static_m:g} + {k_txt}*Q^2 "
                           f"(bracketed root, brentq) -> {op.note}", config.provenance)
        if op.status == CheckStatus.UNKNOWN or op.q_m3h is None:
            checks.append(Check(requirement_key="operating_flow", category="hydraulic", scenario=sc.name,
                                status=CheckStatus.UNKNOWN, required=required, observed=None,
                                mandatory=sc.mandatory, requires_human_review=True,
                                message=f"{sc.name}: {op.note}", calc_evidence=[ev],
                                submittal_evidence=list(head_ev), spec_evidence=list(sc.evidence)))
            continue
        q = op.q_m3h
        margin = min(q - sc.q_min, sc.q_max - q)
        ok = sc.q_min <= q <= sc.q_max
        if ok:
            msg = f"{sc.name}: {q:.2f} m3/h at {op.h_m:.2f} m is within the allowed {required}"
        else:
            side = "below the minimum" if q < sc.q_min else "above the maximum"
            msg = f"{sc.name}: {q:.2f} m3/h is {side} of the allowed {required}"
        checks.append(Check(requirement_key="operating_flow", category="hydraulic", scenario=sc.name,
                            status=CheckStatus.PASS if ok else CheckStatus.FAIL, required=required,
                            observed=f"{q:.2f} m3/h", margin=round(margin, 4), mandatory=sc.mandatory,
                            message=msg, calc_evidence=[ev], submittal_evidence=list(head_ev),
                            spec_evidence=list(sc.evidence)))
    return ops, checks
