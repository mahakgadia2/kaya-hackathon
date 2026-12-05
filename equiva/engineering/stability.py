"""Does the verdict survive a small, plausible difference between the documents and the real pump?

Implements the evidence rubric's "Known uncertainty" factor (docs/EVIDENCE_RUBRIC.md): 0.0 when the uncertainty
spans a threshold. The uncertainty considered is the head curve at ±HEAD_TOLERANCE (ENGINEERING_ASSUMPTION: the
order of the gap between a published curve and the pump that is delivered; not a standard's acceptance grade).
Head is the input that moves every decisive quantity at once: operating flow, NPSH at that flow, and shaft power.

The verdict is re-computed with the head curve scaled by (1 - t) and (1 + t). If either differs from the
unscaled verdict, the result is fragile: a human must look at it, whatever else the evidence says.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from equiva.schemas import Classification, PumpConfiguration

HEAD_TOLERANCE = 0.03


def scale_head(config: PumpConfiguration, factor: float) -> PumpConfiguration:
    curves = []
    for cv in config.curves:
        if cv.kind == "head":
            cv = cv.model_copy(update={"poly_coeffs": [c * factor for c in cv.poly_coeffs] if cv.poly_coeffs else None,
                                       "y_points": [y * factor for y in cv.y_points]})
        curves.append(cv)
    upd: dict = {"curves": curves}
    if config.shutoff_head_m is not None:
        upd["shutoff_head_m"] = config.shutoff_head_m * factor
    return config.model_copy(update=upd)


@dataclass
class Stability:
    stable: bool
    base: Classification
    changes: dict[str, str] = field(default_factory=dict)    # "-3%" -> classification it changes to
    tolerance: float = HEAD_TOLERANCE

    def reason(self) -> str:
        if self.stable:
            return f"verdict unchanged with the head curve at ±{self.tolerance:.0%}"
        return (f"verdict changes within ±{self.tolerance:.0%} head ("
                + ", ".join(f"{k}: {v}" for k, v in self.changes.items())
                + ") — uncertainty spans a threshold")


def check(run: Callable[[PumpConfiguration], Classification], config: PumpConfiguration,
          base: Classification, tolerance: float = HEAD_TOLERANCE) -> Stability:
    """run(config) -> classification, with everything else (system, modification) held fixed."""
    changes = {}
    for sign, f in (("-", 1 - tolerance), ("+", 1 + tolerance)):
        got = run(scale_head(config, f))
        if got != base:
            changes[f"{sign}{tolerance:.0%}"] = getattr(got, "value", str(got))
    return Stability(stable=not changes, base=base, changes=changes, tolerance=tolerance)
