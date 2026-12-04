"""Operating-point solver: H_pump(Q) = H_sys(Q) inside the verified curve domain only."""
from __future__ import annotations

import numpy as np
from scipy.optimize import brentq

from equiva.engineering.curves import CurveModel
from equiva.engineering.units import k_to_m3h
from equiva.schemas import CheckStatus, OperatingPoint, OperatingScenario

_SCAN_POINTS = 401


def k_m3h(scenario: OperatingScenario, delta_k_m3h: float = 0.0) -> float:
    """Scenario K on the m3/h basis, plus any modification ΔK already expressed on that basis."""
    return k_to_m3h(scenario.k_system, scenario.k_flow_unit) + delta_k_m3h


def system_head(q_m3h: float, scenario: OperatingScenario, delta_k_m3h: float = 0.0) -> float:
    """H_sys = h_static + K * Q^2, with K converted (Pint) from the scenario's own flow unit."""
    return scenario.h_static_m + k_m3h(scenario, delta_k_m3h) * q_m3h ** 2


def solve_operating_point(head: CurveModel, scenario: OperatingScenario,
                          delta_k_m3h: float = 0.0) -> OperatingPoint:
    k = k_m3h(scenario, delta_k_m3h)

    def f(q: float) -> float:
        return head.evaluate(q) - system_head(q, scenario, delta_k_m3h)

    qs = np.linspace(head.q_min, head.q_max, _SCAN_POINTS)
    fs = np.array([f(float(q)) for q in qs])
    roots: list[float] = []
    for i in range(len(qs) - 1):
        a, b, fa, fb = float(qs[i]), float(qs[i + 1]), fs[i], fs[i + 1]
        if fa == 0.0:
            roots.append(a)
        elif fa * fb < 0:
            roots.append(float(brentq(f, a, b, xtol=1e-12, rtol=1e-12, maxiter=200)))
    if fs[-1] == 0.0:
        roots.append(float(qs[-1]))
    uniq: list[float] = []
    for r in sorted(roots):
        if not uniq or abs(r - uniq[-1]) > 1e-6:
            uniq.append(r)

    if len(uniq) == 1:
        q = uniq[0]
        return OperatingPoint(scenario=scenario.name, k_system=k, q_m3h=q, h_m=head.evaluate(q),
                              status=CheckStatus.PASS, n_intersections=1,
                              note=f"Intersection of pump curve and H_sys = {scenario.h_static_m:g} + {k:g}*Q^2")
    if not uniq:
        if np.all(fs > 0):
            where = (f"pump head exceeds system head across the whole verified range; the operating point "
                     f"would lie above {head.q_max:g} m3/h")
        elif np.all(fs < 0):
            where = (f"system head exceeds pump head across the whole verified range; the operating point "
                     f"would lie below {head.q_min:g} m3/h")
        else:
            where = "curves touch without crossing"
        return OperatingPoint(scenario=scenario.name, k_system=k, q_m3h=None, h_m=None,
                              status=CheckStatus.UNKNOWN, n_intersections=0,
                              note=f"No intersection within verified curve range ({where}). "
                                   "Curve data covering the operating region is required; no extrapolation.")
    return OperatingPoint(scenario=scenario.name, k_system=k, q_m3h=None, h_m=None,
                          status=CheckStatus.UNKNOWN, n_intersections=len(uniq),
                          note="Multiple intersections at Q = " + ", ".join(f"{r:.2f}" for r in uniq)
                               + " m3/h — stability analysis required")
