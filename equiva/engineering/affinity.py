"""Affinity-law screening: which speed or impeller diameter would make a near-miss pump work in THIS system?

Pump affinity laws, with s = N2/N1 (speed) or D2/D1 (impeller diameter, small changes only):
    Q2 = s·Q1      H2 = s²·H1      P2 = s³·P1      efficiency unchanged      NPSHr2 ≈ s²·NPSHr1
so a curve point (Q, y) maps to (s·Q, s^n·y) with n = 2 for head and NPSHr, 3 for shaft power, 0 for efficiency,
and the verified flow domain scales to s·[q_min_valid, q_max_valid] (still never extrapolated).

This is an ESTIMATE used to ask the manufacturer a precise question. It is never evidence: the library entry
for `alt_impeller` says affinity scaling is not accepted as evidence, so nothing here changes a classification.
Only the manufacturer's certified curves for the exact speed / diameter can be verified.

Feasibility uses the real verification (`verify`) on the scaled configuration, limited to the checks that
speed or diameter actually change: operating flow, NPSH margin, motor loading, motor rating, and casing
pressure (shut-off head scales with s²). Interface checks (flanges, orientation, materials, voltage) do not
change with s and are reported separately as "not addressed".
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional

from equiva.engineering.verify import verify
from equiva.schemas import Check, CheckStatus, ProjectSystemModel, PumpConfiguration

Basis = Literal["speed", "impeller"]   # what s scales; the curve maths is the same for both

_EXPONENT = {"head": 2, "npshr": 2, "shaft_power": 3, "efficiency": 0}
_AFFECTED_CATEGORIES = {"hydraulic", "suction", "motor"}
_AFFECTED_KEYS = {"static_pressure", "motor_max_kw"}

# ENGINEERING_ASSUMPTION: beyond these, affinity estimates are too inaccurate to be worth a question.
# Impeller trims are commonly limited to about 10 % below the selected diameter, and the efficiency/NPSHr
# behaviour of trimmed impellers departs from the ideal laws; enlarging an impeller needs a casing that accepts it.
VALIDITY = {"speed": (0.85, 1.10), "impeller": (0.90, 1.05)}
SEARCH = (0.85, 1.10)        # union of the validity bands: outside it an answer would not be worth asking for
GRID_STEP = 0.005            # windows narrower than this between two infeasible grid points could be missed
TOL = 1e-5                   # boundary precision in s (0.015 rpm at 1450 rpm)


def affected(c: Check) -> bool:
    return c.mandatory and (c.category in _AFFECTED_CATEGORIES or c.requirement_key in _AFFECTED_KEYS)


def scale_configuration(config: PumpConfiguration, s: float, basis: Basis) -> PumpConfiguration:
    """Configuration at s times the speed (or diameter). Same id, so the curves stay locked to it."""
    curves = []
    for cv in config.curves:
        n = _EXPONENT[cv.kind]
        upd: dict = {"q_min_valid": cv.q_min_valid * s, "q_max_valid": cv.q_max_valid * s}
        if cv.poly_coeffs:   # y(Q) = sum c_i Q^i  ->  y_s(Q) = s^n · y(Q/s) = sum c_i s^(n-i) Q^i
            upd["poly_coeffs"] = [c * s ** (n - i) for i, c in enumerate(cv.poly_coeffs)]
        if cv.q_points:
            upd["q_points"] = [q * s for q in cv.q_points]
            upd["y_points"] = [y * s ** n for y in cv.y_points]
        if basis == "speed" and cv.speed_rpm:
            upd["speed_rpm"] = cv.speed_rpm * s
        if basis == "impeller" and cv.impeller_mm:
            upd["impeller_mm"] = cv.impeller_mm * s
        curves.append(cv.model_copy(update=upd))
    upd: dict = {"curves": curves}
    if config.shutoff_head_m is not None:       # head at zero flow scales like any head: s²
        upd["shutoff_head_m"] = config.shutoff_head_m * s * s
    if basis == "speed" and config.speed_rpm:
        upd["speed_rpm"] = config.speed_rpm * s
    if basis == "impeller" and config.impeller_mm:
        upd["impeller_mm"] = config.impeller_mm * s
    return config.model_copy(update=upd, deep=True)


def _blocking(config: PumpConfiguration, system: ProjectSystemModel, s: float) -> list[Check]:
    """Affected mandatory checks that are not PASS at scale s (FAIL or UNKNOWN). The scaled curves are the same
    for speed and diameter, so the feasible window in s is too; only its translation into rpm or mm differs."""
    r = verify(scale_configuration(config, s, "speed"), system).result
    return [c for c in r.checks if affected(c) and c.status != CheckStatus.PASS]


def _label(c: Check) -> str:
    return f"{c.requirement_key}" + (f" [{c.scenario}]" if c.scenario else "")


def _edge(config, system, inside: float, outside: float) -> tuple[float, list[str]]:
    """Bisect between a feasible and an infeasible s; return the boundary and what binds just outside it."""
    while abs(outside - inside) > TOL:
        mid = (inside + outside) / 2
        if _blocking(config, system, mid):
            outside = mid
        else:
            inside = mid
    return inside, [_label(c) for c in _blocking(config, system, outside)]


@dataclass
class Window:
    s_min: float
    s_max: float
    binding_low: list[str]       # checks that fail just below s_min ([] = limited by the search range)
    binding_high: list[str]      # checks that fail just above s_max


@dataclass
class AffinityScreen:
    already_feasible: bool                 # s = 1 passes every affected check
    windows: list[Window]
    nearest_s: Optional[float]             # feasible s closest to 1 (None = no feasible s in the search range)
    blocking_at_1: list[str]
    not_addressed: list[str]               # mandatory FAIL/UNKNOWN checks that speed/diameter cannot change
    options: dict = field(default_factory=dict)   # per basis: the window in rpm / Hz / mm and its validity
    assumptions: list[str] = field(default_factory=list)


def _options(config: PumpConfiguration, windows: list[Window], nearest: Optional[float]) -> dict:
    out: dict = {}
    for basis, unit, base in (("speed", "rpm", config.speed_rpm), ("impeller", "mm", config.impeller_mm)):
        vmin, vmax = VALIDITY[basis]
        o: dict = {"current": base, "unit": unit,
                   "within_validity": None if nearest is None else vmin <= nearest <= vmax,
                   "validity_band_s": [vmin, vmax]}
        if base:
            o["windows"] = [[round(w.s_min * base, 2), round(w.s_max * base, 2)] for w in windows]
            o["nearest"] = None if nearest is None else round(nearest * base, 2)
        else:
            o["note"] = f"current {basis} not stated in the data, so the window can only be given as a ratio"
        if basis == "speed" and config.frequency_hz:
            o["drive_frequency_hz"] = [[round(w.s_min * config.frequency_hz, 2), round(w.s_max * config.frequency_hz, 2)]
                                       for w in windows]
        if basis == "impeller" and nearest is not None and nearest > 1:
            o["note"] = "a larger impeller is only possible if the casing accepts it (maximum diameter not in the data)"
        out[basis] = o
    return out


def screen(config: PumpConfiguration, system: ProjectSystemModel,
           search: tuple[float, float] = SEARCH) -> AffinityScreen:
    base = verify(config, system).result
    blocking_at_1 = [_label(c) for c in base.checks if affected(c) and c.status != CheckStatus.PASS]
    not_addressed = [_label(c) for c in base.checks
                     if c.mandatory and not affected(c) and c.category != "unsupported"
                     and c.status != CheckStatus.PASS]
    n = round((search[1] - search[0]) / GRID_STEP)
    grid = sorted({round(search[0] + i * GRID_STEP, 6) for i in range(n + 1)} | {1.0})
    ok = [not _blocking(config, system, s) for s in grid]

    windows: list[Window] = []
    i = 0
    while i < len(grid):
        if not ok[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(grid) and ok[j + 1]:
            j += 1
        lo, blo = (grid[i], []) if i == 0 else _edge(config, system, grid[i], grid[i - 1])
        hi, bhi = (grid[j], []) if j == len(grid) - 1 else _edge(config, system, grid[j], grid[j + 1])
        windows.append(Window(lo, hi, blo, bhi))
        i = j + 1

    nearest = None
    if windows:
        nearest = min((min(max(1.0, w.s_min), w.s_max) for w in windows), key=lambda s: abs(s - 1.0))
    return AffinityScreen(
        already_feasible=not blocking_at_1, windows=windows, nearest_s=nearest,
        blocking_at_1=blocking_at_1, not_addressed=not_addressed, options=_options(config, windows, nearest),
        assumptions=[
            "Affinity laws: Q ∝ s, H ∝ s², P ∝ s³, efficiency unchanged, NPSHr ∝ s² (approximation)",
            "Estimates treated as indicative only for speed ratios 0.85–1.10 and impeller ratios 0.90–1.05 "
            "(ENGINEERING_ASSUMPTION); searched s = " + f"{search[0]:g}–{search[1]:g}",
            "Feasibility = every mandatory operating-flow, NPSH, motor and casing-pressure check passes in every "
            "scenario after scaling; interface checks are unchanged and listed separately",
            "Not evidence: only the manufacturer's certified curves at the exact speed/diameter can be verified",
            "Impeller diameter change assumes geometric similarity; trimmed impellers usually lose some "
            "efficiency, so the motor margin is optimistic",
            "Speed change needs a variable-frequency drive (or a different pole count); above the rated "
            "frequency the motor must be rated for it",
        ])
