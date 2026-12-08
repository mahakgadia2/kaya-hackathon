"""EquipmentClass: what Equiva needs to know to screen one kind of equipment. OWNER: Udityt0989.

Each class declares, explicitly and in code:
  - required_spec_fields: what a specification must state for the checks to run (missing -> UNKNOWN, never PASS)
  - scenario_set:          the operating states the candidate is checked in (the "real system", not one duty point)
  - run_checks:            deterministic checks -> list[Check] (no model, no network)
  - repair_library:        the bounded set of modifications; only `implemented` ones may be evaluated
  - unknown_list:          analyses Equiva does not perform; they stay UNKNOWN and block release until a named
                           engineer records an ENGINEERING_CLEARANCE
verify() turns the checks into an EngineeringResult with the shared classification rules (engineering/classify.py).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

from equiva.engineering.classify import classify
from equiva.schemas import Check, CheckStatus, EngineeringResult


@dataclass(frozen=True)
class SpecField:
    key: str
    label: str
    unit: Optional[str] = None
    mandatory: bool = True
    critical: bool = False          # missing -> INSUFFICIENT_EVIDENCE rather than CONDITIONAL


@dataclass(frozen=True)
class RepairOption:
    id: str
    name: str
    implemented: bool
    applicability: str
    resolves: tuple[str, ...] = ()               # requirement keys a FAIL of which this repair can resolve
    required_evidence: tuple[str, ...] = ()
    required_approvals: tuple[str, ...] = ()


@dataclass
class ClassVerification:
    result: EngineeringResult
    assumptions: list[str] = field(default_factory=list)
    not_specified: list[str] = field(default_factory=list)


class EquipmentClass(ABC):
    id: str = ""
    label: str = ""

    @abstractmethod
    def required_spec_fields(self) -> list[SpecField]: ...

    @abstractmethod
    def scenario_set(self, system: Any) -> list[str]:
        """Names of the scenarios this system is checked in."""

    @abstractmethod
    def repair_library(self) -> list[RepairOption]: ...

    @abstractmethod
    def unknown_list(self) -> list[tuple[str, str]]:
        """(key, label) of analyses that are never computed here and always need a named engineer."""

    @abstractmethod
    def run_checks(self, config: Any, system: Any, repair_id: Optional[str] = None
                   ) -> tuple[list[Check], dict, list[str], list[str]]:
        """-> (checks, calculated_values, assumptions, not_specified)"""

    def implemented_repairs(self) -> set[str]:
        return {r.id for r in self.repair_library() if r.implemented}

    def verify(self, config: Any, system: Any, repair_id: Optional[str] = None,
               requirements_revision: int = 1) -> ClassVerification:
        if repair_id is not None and repair_id not in self.implemented_repairs():
            raise ValueError(f"repair {repair_id!r} is not implemented for {self.label}")
        checks, values, assumptions, not_specified = self.run_checks(config, system, repair_id)
        result = EngineeringResult(
            candidate_id=config.id, configuration_revision=config.revision,
            requirements_revision=requirements_revision, modification_id=repair_id, checks=checks,
            classification=classify(checks, modification_applied=repair_id is not None,
                                    implemented=self.implemented_repairs()),
            calculated_values=values, unsupported_analyses=[label for _, label in self.unknown_list()])
        return ClassVerification(result=result, assumptions=list(dict.fromkeys(assumptions)),
                                 not_specified=not_specified)

    def describe(self) -> dict:
        return {"id": self.id, "label": self.label,
                "required_spec_fields": [f.__dict__ for f in self.required_spec_fields()],
                "repair_library": [{**r.__dict__, "resolves": list(r.resolves),
                                    "required_evidence": list(r.required_evidence),
                                    "required_approvals": list(r.required_approvals)} for r in self.repair_library()],
                "unknown_list": [label for _, label in self.unknown_list()]}


def unsupported_checks(items: list[tuple[str, str]], note: str) -> list[Check]:
    return [Check(requirement_key=key, category="unsupported", status=CheckStatus.UNKNOWN, mandatory=True,
                  requires_human_review=True, message=f"{label}: {note}") for key, label in items]
