"""Screening classification (spec §8.6). Screening is not authorisation; release is decided by governance."""
from __future__ import annotations

from typing import Optional

from equiva.schemas import Check, CheckStatus, Classification

CRITICAL_CATEGORIES = {"hydraulic", "suction", "motor", "electrical"}


def _implemented_modifications() -> set[str]:
    from equiva.engineering.modifications import LIBRARY  # lazy: modifications imports this module's users
    return {m.id for m in LIBRARY if m.implemented}


def classify(checks: list[Check], modification_applied: bool = False,
             unresolved_deviations: Optional[list[str]] = None,
             implemented: Optional[set[str]] = None) -> Classification:
    """
    - a mandatory FAIL that no implemented modification can resolve        -> INCOMPATIBLE
    - a mandatory UNKNOWN on a critical check (hydraulic/suction/motor/electrical) -> INSUFFICIENT_EVIDENCE
    - a modification applied, a FAIL resolvable by an implemented modification, an open non-critical
      mandatory UNKNOWN, or an unresolved submittal deviation              -> CONDITIONAL_EQUIVALENT
    - otherwise                                                            -> DIRECT_EQUIVALENT
    Unsupported-analysis UNKNOWNs do not change the classification; they always block release (governance).
    A candidate with any mandatory FAIL — including an off-design scenario — is therefore never DIRECT.
    """
    if implemented is None:   # pumps use the pump modification library; other equipment classes pass their own
        implemented = _implemented_modifications()
    mand = [c for c in checks if c.mandatory and c.category != "unsupported"]
    fails = [c for c in mand if c.status == CheckStatus.FAIL]
    if any(c.resolvable_by_modification not in implemented for c in fails):
        return Classification.INCOMPATIBLE
    if any(c.status == CheckStatus.UNKNOWN and c.category in CRITICAL_CATEGORIES for c in mand):
        return Classification.INSUFFICIENT_EVIDENCE
    if (modification_applied or fails or unresolved_deviations
            or any(c.status == CheckStatus.UNKNOWN for c in mand)):
        return Classification.CONDITIONAL_EQUIVALENT
    return Classification.DIRECT_EQUIVALENT
