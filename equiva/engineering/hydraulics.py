"""Darcy–Weisbach piping losses (dimensionless minor-loss K is NOT the dimensional system K)."""
from __future__ import annotations

import math

from equiva.engineering.units import G, flow_factor
from equiva.schemas import SpoolGeometry

# Kinematic viscosity of water at ~7 degC (ENGINEERING_ASSUMPTION, chilled-water supply temperature).
NU_WATER_7C_M2S = 1.43e-6


def area_m2(id_mm: float) -> float:
    d = id_mm / 1000.0
    return math.pi * d * d / 4.0


def velocity(q_m3h: float, id_mm: float) -> float:
    """Mean velocity (m/s) of Q (m3/h) in a pipe of internal diameter id_mm."""
    return (q_m3h / 3600.0) / area_m2(id_mm)


def reynolds(v: float, id_mm: float, nu_m2s: float = NU_WATER_7C_M2S) -> float:
    return v * (id_mm / 1000.0) / nu_m2s


def swamee_jain(re: float, roughness_mm: float, id_mm: float) -> float:
    """Explicit friction factor, valid for turbulent flow (5e3 < Re < 1e8, 1e-6 < e/D < 1e-2)."""
    if re < 4000:
        return 64.0 / re if re > 0 else float("inf")
    rel = roughness_mm / id_mm
    return 0.25 / math.log10(rel / 3.7 + 5.74 / re ** 0.9) ** 2


def spool_head_loss(q_m3h: float, geometry: SpoolGeometry, nu_m2s: float = NU_WATER_7C_M2S) -> dict:
    v = velocity(q_m3h, geometry.pipe_id_mm)
    re = reynolds(v, geometry.pipe_id_mm, nu_m2s)
    f = swamee_jain(re, geometry.roughness_mm, geometry.pipe_id_mm)
    resistance = f * geometry.length_m / (geometry.pipe_id_mm / 1000.0) + geometry.k_minor_sum
    dh = resistance * v * v / (2 * G)
    return {"q_m3h": q_m3h, "velocity_m_s": v, "reynolds": re, "friction_factor": f,
            "fL_over_D_plus_sum_K": resistance, "head_loss_m": dh}


def spool_delta_k(geometry: SpoolGeometry, k_flow_unit: str = "m3/h", q_ref_m3h: float = 100.0,
                  nu_m2s: float = NU_WATER_7C_M2S) -> tuple[float, dict]:
    """ΔK such that ΔH = ΔK * Q^2 (Q in k_flow_unit). f is evaluated at q_ref_m3h and then held constant
    (fully-turbulent approximation) — the caller must state q_ref in its assumptions."""
    d = spool_head_loss(q_ref_m3h, geometry, nu_m2s)
    dk_m3h = d["head_loss_m"] / q_ref_m3h ** 2
    fct = flow_factor("m3/h", k_flow_unit)
    return dk_m3h / (fct * fct), d
