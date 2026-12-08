"""Centrifugal pump behind the EquipmentClass interface. OWNER: Udityt0989.

A thin adapter: the physics stays in engineering/{scenarios,npsh,power,interfaces,modifications,verify}.py and
verify() delegates to engineering.verify.verify, so pump results are exactly what they were before the interface.
"""
from __future__ import annotations

from typing import Optional

from equiva.engineering.equipment.base import ClassVerification, EquipmentClass, RepairOption, SpecField
from equiva.engineering.interfaces import UNSUPPORTED_ANALYSES
from equiva.schemas import ProjectSystemModel, PumpConfiguration


class CentrifugalPump(EquipmentClass):
    id = "centrifugal_pump"
    label = "Centrifugal pump (closed-loop chilled water)"

    def required_spec_fields(self) -> list[SpecField]:
        return [SpecField("duty_flow", "Design flow", "m3/h", critical=True),
                SpecField("duty_head", "Design head", "m", critical=True),
                SpecField("voltage", "Supply voltage", "V", critical=True),
                SpecField("frequency", "Supply frequency", "Hz", critical=True),
                SpecField("phases", "Phases", critical=True),
                SpecField("motor_max_kw", "Maximum motor rating", "kW"),
                SpecField("discharge_orientation", "Discharge orientation"),
                SpecField("flange_standard", "Flange standard"),
                SpecField("flange_pressure_class", "Flange pressure class"),
                SpecField("fluid_temp", "Fluid temperature", "degC"),
                SpecField("static_pressure", "System static pressure", "kPa"),
                SpecField("npsh_margin", "Minimum NPSH margin", "m")]

    def scenario_set(self, system: ProjectSystemModel) -> list[str]:
        return [s.name for s in system.scenarios]

    def repair_library(self) -> list[RepairOption]:
        from equiva.engineering.modifications import LIBRARY
        return [RepairOption(id=m.id, name=m.name, implemented=m.implemented, applicability=m.applicability,
                             required_evidence=tuple(m.required_evidence),
                             required_approvals=tuple(m.required_approvals)) for m in LIBRARY]

    def unknown_list(self) -> list[tuple[str, str]]:
        return list(UNSUPPORTED_ANALYSES)

    def run_checks(self, config: PumpConfiguration, system: ProjectSystemModel, repair_id: Optional[str] = None):
        v = self.verify(config, system, repair_id)
        return v.result.checks, v.result.calculated_values, v.assumptions, v.not_specified

    def verify(self, config: PumpConfiguration, system: ProjectSystemModel, repair_id: Optional[str] = None,
               requirements_revision: int = 1) -> ClassVerification:
        from equiva.engineering.verify import verify
        if repair_id is not None:   # a pump repair needs its plan (spool geometry): use evaluate_modification
            raise ValueError("pump modifications are evaluated with engineering_svc.evaluate_modification")
        v = verify(config, system, requirements_revision=requirements_revision)
        return ClassVerification(result=v.result, assumptions=v.assumptions, not_specified=v.not_specified)
