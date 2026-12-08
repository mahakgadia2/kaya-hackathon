"""Stress test: what if the system is more (or less) resistive than the spec's worst day?

A what-if view for the dashboard slider. It never changes a verdict, a classification or a stored result: it re-solves
each candidate's operating point on the worst-day scenario (the scenario with the highest system resistance) with that
scenario's K scaled by a factor, using the same deterministic solver and curves as verification
(equiva.engineering.solver / curves). The candidate's applied modification (e.g. the discharge spool's ΔK) is kept,
because it is part of the installed system. Numbers only come from that solver; nothing here is estimated.

For each pump it also finds, with a bracketed root finder on the solver's output, the factor at which the worst-day flow
crosses the scenario's minimum allowed flow ("fails above"), so the dashboard can say "still works up to +5.5 %".
"""
from __future__ import annotations

from typing import Optional

from scipy.optimize import brentq

from equiva import db
from equiva.engineering.curves import get_curve
from equiva.engineering.solver import solve_operating_point
from equiva.engineering.units import k_to_m3h
from equiva.schemas import OperatingScenario, PumpConfiguration
from equiva.workflow import orchestrator as orch

FACTORS = [round(0.80 + i * 0.01, 2) for i in range(81)]     # 80 % .. 160 % of the worst-day resistance
LABEL = ("What-if only: the system's worst-day resistance is scaled and each pump's operating point is re-solved with "
         "the same solver as verification. Verdicts and approvals do not change.")


def _flow(head, scenario: OperatingScenario, factor: float, dk_m3h: float) -> Optional[float]:
    sc = scenario.model_copy(update={"k_system": scenario.k_system * factor})
    op = solve_operating_point(head, sc, dk_m3h)
    return None if op.q_m3h is None else float(op.q_m3h)


def _crossing(head, scenario, dk, level: float, flows: list[Optional[float]]) -> Optional[float]:
    """Smallest factor where the flow drops below `level` (flow falls as resistance rises), refined by brentq."""
    for i in range(1, len(FACTORS)):
        a, b = flows[i - 1], flows[i]
        if a is not None and b is not None and a >= level > b:
            return float(brentq(lambda f: _flow(head, scenario, f, dk) - level, FACTORS[i - 1], FACTORS[i], xtol=1e-6))
    return None


def resistance_sweep(case_id: str) -> dict:
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        if case is None:
            raise KeyError(case_id)
        sm = orch.system_model(case)
        rows = [(c.id, c.label, c.classification, PumpConfiguration.model_validate(c.payload),
                 orch.applied_modification(s, case_id, c.id)) for c in orch.candidates(s, case_id)]
    mand = [sc for sc in sm.scenarios if sc.mandatory] or list(sm.scenarios)
    if not mand:
        return {"available": False, "reason": "No operating scenarios yet: extract the requirements first.", "pumps": []}
    worst = max(mand, key=lambda sc: k_to_m3h(sc.k_system, sc.k_flow_unit))
    pumps = []
    for cid, label, cls, cfg, mod in rows:
        if cls is None:
            continue                                    # not verified yet
        head, issue = get_curve(cfg, "head")
        dk = k_to_m3h(mod.delta_k, mod.k_flow_unit) if (mod and mod.delta_k is not None) else 0.0
        p = {"candidate_id": cid, "label": label, "classification": cls,
             "modification": mod.type_id if mod else None, "flows": None, "fails_above": None, "margin_pct": None,
             "too_high_below": None, "note": None}
        if head is None:
            p["note"] = f"No usable head curve ({issue}): cannot be simulated."
            pumps.append(p)
            continue
        flows = [_flow(head, worst, f, dk) for f in FACTORS]
        p["flows"] = [None if q is None else round(q, 3) for q in flows]
        fail = _crossing(head, worst, dk, worst.q_min, flows)
        q1 = _flow(head, worst, 1.0, dk)
        if fail is None and q1 is not None and q1 < worst.q_min:
            fail = FACTORS[0] if flows[0] is not None and flows[0] < worst.q_min else None
        p["fails_above"] = None if fail is None else round(fail, 4)
        p["margin_pct"] = None if fail is None else round((fail - 1.0) * 100, 1)
        high = _crossing(head, worst, dk, worst.q_max, flows)
        p["too_high_below"] = None if high is None else round(high, 4)
        p["flow_at_worst_day"] = None if q1 is None else round(q1, 2)
        pumps.append(p)
    return {"available": True, "label": LABEL, "factors": FACTORS,
            "scenario": {"name": worst.name, "k_system": worst.k_system, "k_flow_unit": worst.k_flow_unit,
                         "q_min": worst.q_min, "q_max": worst.q_max},
            "pumps": pumps}
