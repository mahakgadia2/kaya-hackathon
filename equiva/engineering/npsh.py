"""Suction check: NPSHa vs NPSHr at each scenario's operating point, against the project's own criterion."""
from __future__ import annotations

import math
from typing import Optional

from equiva.engineering.curves import get_curve
from equiva.engineering.hydraulics import velocity
from equiva.engineering.scenarios import calc_evidence
from equiva.engineering.units import G
from equiva.schemas import Check, CheckStatus, OperatingPoint, ProjectSystemModel, PumpConfiguration

NOTE = "A positive NPSH margin does not guarantee cavitation-free operation."


def vapor_pressure_water_kpa(temp_c: float) -> float:
    """Antoine equation for water, 1–100 degC (A=8.07131, B=1730.63, C=233.426; P in mmHg)."""
    mmhg = 10 ** (8.07131 - 1730.63 / (233.426 + temp_c))
    return mmhg * 0.133322


def npsh_available(p_abs_kpa: float, p_vapor_kpa: float, rho: float, q_m3h: float,
                   suction_id_mm: float) -> float:
    v = velocity(q_m3h, suction_id_mm)
    return (p_abs_kpa - p_vapor_kpa) * 1000.0 / (rho * G) + v * v / (2 * G)


def check_npsh(config: PumpConfiguration, system: ProjectSystemModel,
               ops: list[OperatingPoint]) -> tuple[list[Check], list[str], dict]:
    """Returns (checks, assumptions, calculated_values)."""
    s = system.suction
    assumptions: list[str] = [NOTE]
    values: dict = {}
    missing: list[str] = []
    if s.p_suction_abs_kpa is None:
        missing.append("absolute suction pressure at pump suction datum")
    if s.suction_pipe_id_mm is None:
        missing.append("suction pipe internal diameter")
    if s.required_npsh_margin_m is None and s.required_npsh_margin_ratio is None:
        missing.append("project/manufacturer NPSH margin criterion (no universal default is applied)")
    p_v: Optional[float] = s.p_vapor_kpa
    if p_v is None and s.fluid_temp_c is not None and 1 <= s.fluid_temp_c <= 100:
        p_v = vapor_pressure_water_kpa(s.fluid_temp_c)
        assumptions.append(f"Vapour pressure {p_v:.3f} kPa computed from {s.fluid_temp_c:g} degC (Antoine, water)")
    if p_v is None:
        missing.append("vapour pressure or fluid temperature")
    rho = s.density_kg_m3
    if rho is None:
        rho = 1000.0
        assumptions.append("Density 1000 kg/m3 assumed (water) — supply the actual fluid density")
    npshr, issue = get_curve(config, "npshr")
    if npshr is None:
        missing.append(f"NPSHr curve ({issue})")

    checks: list[Check] = []
    margin_txt = []
    if s.required_npsh_margin_m is not None:
        margin_txt.append(f"NPSHa - NPSHr >= {s.required_npsh_margin_m:g} m")
    if s.required_npsh_margin_ratio is not None:
        margin_txt.append(f"NPSHa / NPSHr >= {s.required_npsh_margin_ratio:g}")
    required = " and ".join(margin_txt) or "project NPSH criterion (not provided)"

    for op in ops:
        base = dict(requirement_key="npsh_margin", category="suction", scenario=op.scenario, required=required,
                    mandatory=True, spec_evidence=list(s.evidence),
                    submittal_evidence=[e for c in config.curves if c.kind == "npshr" for e in c.evidence])
        if missing or op.q_m3h is None:
            why = "; ".join(missing) if missing else "no valid operating point"
            checks.append(Check(status=CheckStatus.UNKNOWN, requires_human_review=True,
                                message=f"{op.scenario}: NPSH margin cannot be verified — missing {why}", **base))
            continue
        q = op.q_m3h
        r = npshr.try_evaluate(q)
        if r is None:
            checks.append(Check(status=CheckStatus.UNKNOWN, requires_human_review=True,
                                message=f"{op.scenario}: Q={q:.2f} m3/h is outside the NPSHr curve range", **base))
            continue
        a = npsh_available(s.p_suction_abs_kpa, p_v, rho, q, s.suction_pipe_id_mm)
        margin = a - r
        ok = True
        if s.required_npsh_margin_m is not None:
            ok = ok and margin >= s.required_npsh_margin_m
        if s.required_npsh_margin_ratio is not None:
            ok = ok and r > 0 and a / r >= s.required_npsh_margin_ratio
        values[f"npsha_m[{op.scenario}]"] = round(a, 3)
        values[f"npshr_m[{op.scenario}]"] = round(r, 3)
        ev = calc_evidence(f"NPSHa = ({s.p_suction_abs_kpa:g} - {p_v:.3f}) kPa*1000/({rho:g}*{G}) + v^2/2g "
                           f"(v from Q={q:.2f} m3/h in ID {s.suction_pipe_id_mm:g} mm) = {a:.2f} m; "
                           f"NPSHr({q:.2f}) = {r:.2f} m", config.provenance)
        crit = s.required_npsh_margin_m
        checks.append(Check(status=CheckStatus.PASS if ok else CheckStatus.FAIL,
                            observed=f"NPSHa {a:.2f} m, NPSHr {r:.2f} m, margin {margin:.2f} m",
                            margin=round(margin - crit, 3) if crit is not None else round(margin, 3),
                            message=f"{op.scenario}: NPSH margin {margin:.2f} m "
                                    + ("meets" if ok else "does NOT meet") + f" {required}. {NOTE}",
                            calc_evidence=[ev], **base))
    return checks, assumptions, values
