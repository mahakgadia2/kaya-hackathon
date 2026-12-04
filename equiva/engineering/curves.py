"""Pump performance curves locked to one configuration. Never extrapolated.

A curve is either analytic (`poly_coeffs`, synthetic fixtures) or tabulated (`q_points/y_points`, real data,
interpolated with a shape-preserving PCHIP). Evaluation outside the verified domain is refused.
"""
from __future__ import annotations

from typing import Optional

import numpy as np
from scipy.interpolate import PchipInterpolator

from equiva.schemas import PerformanceCurve, PumpConfiguration

_EPS = 1e-9


class OutOfDomainError(ValueError):
    """Raised when a curve is evaluated outside its verified flow range."""


class CurveDataError(ValueError):
    """Raised when curve data is unusable (too few points, non-monotonic Q, no data)."""


class CurveModel:
    def __init__(self, curve: PerformanceCurve):
        self.curve = curve
        self.kind = curve.kind
        lo, hi = float(curve.q_min_valid), float(curve.q_max_valid)
        if not hi > lo:
            raise CurveDataError(f"curve {curve.id}: q_max_valid must exceed q_min_valid")
        if curve.poly_coeffs:
            self.method = "polynomial"
            self._poly = np.polynomial.Polynomial(curve.poly_coeffs)
            self._pchip = None
        elif len(curve.q_points) >= 2 and len(curve.q_points) == len(curve.y_points):
            q = np.asarray(curve.q_points, dtype=float)
            if np.any(np.diff(q) <= 0):
                raise CurveDataError(f"curve {curve.id}: q_points must be strictly increasing")
            self.method = "pchip"
            self._poly = None
            self._pchip = PchipInterpolator(q, np.asarray(curve.y_points, dtype=float), extrapolate=False)
            # The tabulated points bound what can be interpolated: never widen the domain beyond them.
            lo, hi = max(lo, float(q[0])), min(hi, float(q[-1]))
            if not hi > lo:
                raise CurveDataError(f"curve {curve.id}: declared domain does not overlap the data points")
        else:
            raise CurveDataError(f"curve {curve.id}: needs poly_coeffs or >=2 matching q/y points")
        self.q_min, self.q_max = lo, hi

    def in_domain(self, q: float) -> bool:
        return self.q_min - _EPS <= q <= self.q_max + _EPS

    def evaluate(self, q: float) -> float:
        if not self.in_domain(q):
            raise OutOfDomainError(
                f"Q={q:.3f} m3/h is outside the verified {self.kind} curve range "
                f"{self.q_min:g}-{self.q_max:g} m3/h; extrapolation is not permitted")
        q = min(max(q, self.q_min), self.q_max)
        if self._poly is not None:
            return float(self._poly(q))
        return float(self._pchip(q))

    def try_evaluate(self, q: float) -> Optional[float]:
        try:
            return self.evaluate(q)
        except OutOfDomainError:
            return None

    def sample(self, n: int = 81) -> tuple[list[float], list[float]]:
        qs = np.linspace(self.q_min, self.q_max, n)
        return [float(x) for x in qs], [self.evaluate(float(x)) for x in qs]

    def describe(self) -> str:
        if self._poly is not None:
            terms = " + ".join(f"{c:g}*Q^{i}" for i, c in enumerate(self.curve.poly_coeffs or []))
            return f"{self.kind}(Q) = {terms}, valid {self.q_min:g}-{self.q_max:g} m3/h"
        return (f"{self.kind}(Q): PCHIP through {len(self.curve.q_points)} points, "
                f"valid {self.q_min:g}-{self.q_max:g} m3/h")


def get_curve(config: PumpConfiguration, kind: str) -> tuple[Optional[CurveModel], Optional[str]]:
    """Return the configuration's curve of `kind`, or (None, reason). Enforces configuration locking:
    the curve must belong to this configuration and match its speed / impeller / frequency when stated."""
    matches = [c for c in config.curves if c.kind == kind]
    if not matches:
        return None, f"no {kind} curve supplied for configuration {config.configuration_code}"
    if len(matches) > 1:
        return None, (f"{len(matches)} {kind} curves supplied for {config.configuration_code}; "
                      "ambiguous — which curve applies must be confirmed")
    c = matches[0]
    if c.configuration_id and c.configuration_id != config.id:
        return None, f"{kind} curve belongs to configuration {c.configuration_id}, not {config.id}"
    for attr, label in (("speed_rpm", "speed"), ("impeller_mm", "impeller diameter"),
                        ("frequency_hz", "frequency")):
        cv, pv = getattr(c, attr), getattr(config, attr, None)
        if cv is not None and pv is not None and abs(cv - pv) > 1e-6:
            return None, (f"{kind} curve was published for {label} {cv:g} but configuration has {pv:g}; "
                          "curves cannot be mixed across configurations")
    try:
        return CurveModel(c), None
    except CurveDataError as e:
        return None, str(e)
