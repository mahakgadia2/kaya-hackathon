"""Full candidate verification: envelope + suction + motor + interfaces + classification -> EngineeringResult."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from equiva.engineering.classify import classify
from equiva.engineering.interfaces import UNSUPPORTED_ANALYSES, check_interfaces
from equiva.engineering.npsh import check_npsh
from equiva.engineering.power import check_motor
from equiva.engineering.scenarios import evaluate_envelope
from equiva.schemas import Check, EngineeringResult, ProjectSystemModel, PumpConfiguration


@dataclass
class Verification:
    result: EngineeringResult
    assumptions: list[str] = field(default_factory=list)
    not_specified: list[str] = field(default_factory=list)


def verify(config: PumpConfiguration, system: ProjectSystemModel, delta_k: float = 0.0,
           delta_k_unit: str = "m3/h", modification_id: Optional[str] = None,
           requirements_revision: int = 1, extra_checks: Optional[list[Check]] = None,
           unresolved_deviations: Optional[list[str]] = None) -> Verification:
    ops, hyd = evaluate_envelope(config, system, delta_k, delta_k_unit)
    npsh, a1, v1 = check_npsh(config, system, ops)
    motor, a2, v2 = check_motor(config, system, ops)
    iface, not_specified = check_interfaces(config, system)
    checks = hyd + npsh + motor + iface + list(extra_checks or [])
    values: dict = {}
    for op in ops:
        values[f"q_m3h[{op.scenario}]"] = None if op.q_m3h is None else round(op.q_m3h, 4)
        values[f"h_m[{op.scenario}]"] = None if op.h_m is None else round(op.h_m, 4)
    values.update(v1)
    values.update(v2)
    result = EngineeringResult(
        candidate_id=config.id, configuration_revision=config.revision,
        requirements_revision=requirements_revision, modification_id=modification_id,
        operating_points=ops, checks=checks,
        classification=classify(checks, modification_applied=modification_id is not None,
                                unresolved_deviations=unresolved_deviations),
        calculated_values=values, unsupported_analyses=[label for _, label in UNSUPPORTED_ANALYSES])
    assumptions = list(dict.fromkeys(a1 + a2))
    return Verification(result=result, assumptions=assumptions, not_specified=not_specified)
