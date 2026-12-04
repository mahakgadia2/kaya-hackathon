"""Engineering specialist tools (Agent 3). OWNER: engineering teammate (Udityt0989).

Stateless: inputs are full Pydantic models, so Amber (or any MCP client) can call these without our DB.
The orchestrator (equiva/workflow) loads/persists around them. All numbers come from equiva/engineering/*.
"""
from __future__ import annotations

from typing import Optional

from equiva.schemas import ModificationPlan, ProjectSystemModel, PumpConfiguration, ToolResponse
from equiva.services._common import stub


def verify_operating_envelope(configuration: PumpConfiguration, system: ProjectSystemModel,
                              modification: Optional[ModificationPlan] = None) -> ToolResponse:
    """Solve the pump/system intersection for every scenario (with modification ΔK if given).
    result = {"operating_points": [OperatingPoint...], "curve_plot": {"q": [...], "h": [...]},
              "system_curves": {scenario_name: {"q": [...], "h": [...]}}}
    Each scenario -> a hydraulic Check (PASS/FAIL/UNKNOWN). Never extrapolate the curve."""
    return stub("verify_operating_envelope", candidate_id=configuration.id,
                configuration_revision=configuration.revision)


def check_equipment_interfaces(configuration: PumpConfiguration, system: ProjectSystemModel) -> ToolResponse:
    """Suction (NPSH), motor loading (shaft power across range), electrical, mechanical, material checks,
    plus explicit UNKNOWN rows for unsupported analyses. result = {"checks": [Check...]}"""
    return stub("check_equipment_interfaces", candidate_id=configuration.id,
                configuration_revision=configuration.revision)


def verify_candidate(configuration: PumpConfiguration, system: ProjectSystemModel,
                     modification: Optional[ModificationPlan] = None) -> ToolResponse:
    """Full verification = envelope + interfaces + classification. result = EngineeringResult."""
    return stub("verify_candidate", candidate_id=configuration.id, configuration_revision=configuration.revision)


def evaluate_modification(configuration: PumpConfiguration, system: ProjectSystemModel,
                          modification: ModificationPlan) -> ToolResponse:
    """Counterfactual: before/after EngineeringResult for an implemented modification type.
    result = {"before": EngineeringResult, "after": EngineeringResult, "delta": {...},
              "new_failures": [...], "modification": ModificationPlan}"""
    return stub("evaluate_modification", candidate_id=configuration.id,
                configuration_revision=configuration.revision)


def list_modification_types() -> ToolResponse:
    """The bounded modification library (implemented and not-yet-implemented types)."""
    return stub("list_modification_types")
