"""Hydraulic / shaft / electrical power and motor loading (shaft power vs motor rating — never electrical input)."""
from __future__ import annotations

from typing import Optional

import numpy as np

from equiva.engineering.curves import CurveModel, get_curve
from equiva.engineering.interfaces import field_evidence
from equiva.engineering.scenarios import calc_evidence
from equiva.engineering.units import G, m3h_to_m3s
from equiva.schemas import Check, CheckStatus, OperatingPoint, ProjectSystemModel, PumpConfiguration


def hydraulic_kw(q_m3h: float, h_m: float, rho: float = 1000.0) -> float:
    return rho * G * m3h_to_m3s(q_m3h) * h_m / 1000.0


def shaft_kw(q_m3h: float, h_m: float, eta_pump: float, rho: float = 1000.0) -> float:
    return hydraulic_kw(q_m3h, h_m, rho) / eta_pump


def electrical_kw(shaft: float, eta_motor: float, eta_drive: float = 1.0) -> float:
    return shaft / (eta_motor * eta_drive)


def _shaft_at(q: float, head: CurveModel, eff: CurveModel, rho: float) -> Optional[float]:
    h, e = head.try_evaluate(q), eff.try_evaluate(q)
    if h is None or e is None or e <= 0:
        return None
    return shaft_kw(q, h, e, rho)


def check_motor(config: PumpConfiguration, system: ProjectSystemModel,
                ops: list[OperatingPoint]) -> tuple[list[Check], list[str], dict]:
    rho = system.suction.density_kg_m3 or 1000.0
    assumptions: list[str] = []
    if system.suction.density_kg_m3 is None:
        assumptions.append("Density 1000 kg/m3 assumed for power calculation")
    values: dict = {}
    head, h_issue = get_curve(config, "head")
    eff, e_issue = get_curve(config, "efficiency")
    sf = config.motor_service_factor
    if sf is None:
        sf = 1.0
        assumptions.append("Motor service factor not stated; 1.0 used (rated continuous output only)")
    base = dict(requirement_key="motor_loading", category="motor", mandatory=True,
                submittal_evidence=field_evidence(config, "motor_loading"))
    missing = [m for m, bad in ((h_issue, head is None), (e_issue, eff is None),
                                ("motor rated output (kW)", config.motor_kw is None)) if bad]
    if missing:
        return [Check(status=CheckStatus.UNKNOWN, requires_human_review=True,
                      required="shaft power <= motor rating x service factor",
                      message="Motor loading cannot be verified — missing " + "; ".join(missing), **base)], \
            assumptions, values
    limit = config.motor_kw * sf
    checks: list[Check] = []
    qs_ok = []
    for op in ops:
        if op.q_m3h is None:
            checks.append(Check(status=CheckStatus.UNKNOWN, scenario=op.scenario, requires_human_review=True,
                                required=f"<= {limit:g} kW", message=f"{op.scenario}: no operating point", **base))
            continue
        p = _shaft_at(op.q_m3h, head, eff, rho)
        if p is None:
            checks.append(Check(status=CheckStatus.UNKNOWN, scenario=op.scenario, requires_human_review=True,
                                required=f"<= {limit:g} kW",
                                message=f"{op.scenario}: efficiency not available at Q={op.q_m3h:.2f}", **base))
            continue
        qs_ok.append(op.q_m3h)
        e = eff.evaluate(op.q_m3h)
        ph = hydraulic_kw(op.q_m3h, op.h_m, rho)
        values[f"hydraulic_kw[{op.scenario}]"] = round(ph, 3)
        values[f"shaft_kw[{op.scenario}]"] = round(p, 3)
        values[f"pump_efficiency[{op.scenario}]"] = round(e, 4)
        if config.motor_efficiency:
            values[f"electrical_kw[{op.scenario}]"] = round(electrical_kw(p, config.motor_efficiency), 3)
        ev = calc_evidence(f"P_hyd = rho*g*Q*H = {rho:g}*{G}*({op.q_m3h:.2f}/3600)*{op.h_m:.2f} = {ph:.2f} kW; "
                           f"P_shaft = P_hyd/eta({e:.3f}) = {p:.2f} kW vs motor {config.motor_kw:g} kW x SF {sf:g}",
                           config.provenance)
        ok = p <= limit
        checks.append(Check(status=CheckStatus.PASS if ok else CheckStatus.FAIL, scenario=op.scenario,
                            required=f"<= {limit:g} kW", observed=f"{p:.2f} kW shaft",
                            margin=round(limit - p, 3), calc_evidence=[ev],
                            message=f"{op.scenario}: shaft power {p:.2f} kW "
                                    + ("within" if ok else "EXCEEDS") + f" motor rating {limit:g} kW", **base))
    # Loading across the range between the operating points (the pump may run anywhere in between).
    if len(qs_ok) >= 1:
        lo, hi = min(qs_ok), max(qs_ok)
        grid = np.linspace(lo, hi, 51) if hi > lo else np.array([lo])
        ps = [(float(q), _shaft_at(float(q), head, eff, rho)) for q in grid]
        ps = [(q, p) for q, p in ps if p is not None]
        if ps:
            qmax, pmax = max(ps, key=lambda t: t[1])
            values["max_shaft_kw_across_envelope"] = round(pmax, 3)
            ok = pmax <= limit
            checks.append(Check(status=CheckStatus.PASS if ok else CheckStatus.FAIL, scenario="envelope",
                                required=f"<= {limit:g} kW", observed=f"max {pmax:.2f} kW at {qmax:.1f} m3/h",
                                margin=round(limit - pmax, 3),
                                calc_evidence=[calc_evidence(f"Shaft power sampled over {lo:.2f}-{hi:.2f} m3/h "
                                                             "along the pump curve", config.provenance)],
                                message=f"Maximum shaft power across the operating envelope {pmax:.2f} kW "
                                        + ("within" if ok else "EXCEEDS") + f" {limit:g} kW", **base))
    return checks, assumptions, values
