"""Generate unseen pump/system cases with ANALYTIC ground truth (spec §20 case 20, TASKS E8).

Every case is SYNTHETIC: a random quadratic pump (H = H0 - a*Q^2, sometimes given as a tabulated curve),
random efficiency and NPSHr parabolas, a random motor, and a random three-scenario system H = hs + K*Q^2.
The interface data (flanges, materials, orientation, ...) is copied from the demo cfg_A so that only the
generated quantities decide the outcome.

Ground truth is computed here from closed-form maths, independently of equiva.engineering:
  Q_s   = sqrt((H0 - hs) / (a + K_s))                   (single intersection: pump falls, system rises)
  NPSHa = (p_abs - p_v) * 1000 / (rho g) + v^2 / 2g     (v from Q in the suction pipe)
  P     = rho g (Q/3600) H(Q) / eta(Q) / 1000            (shaft kW; envelope max on a dense grid)
and the screening rules of spec §8.6: an unresolvable mandatory FAIL -> INCOMPATIBLE, else a critical
UNKNOWN -> INSUFFICIENT_EVIDENCE, else DIRECT_EQUIVALENT.

Cases whose truth lies within GUARD of a threshold are regenerated, so the label does not depend on
rounding or on tabulated-curve interpolation error. Borderline behaviour is tested separately.

Trap kinds (the label is still computed, never assumed from the kind):
  random, off_design_fail (nominal passes, high-resistance flow below its range), missing_npshr,
  wrong_frequency (460 V / 60 Hz motor on a 415 V / 50 Hz spec), out_of_domain (an operating point beyond
  the verified curve), motor_overload, low_suction.

Usage:  python scripts/gen_cases.py --n 200 --seed 2026 [--out cases.json]
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from equiva.engineering.fixtures import load_catalogue, load_system  # noqa: E402
from equiva.schemas import (DataProvenance, EvidenceReference, ExtractionMethod, PerformanceCurve,  # noqa: E402
                            ProjectSystemModel, PumpConfiguration)

G = 9.80665
RHO = 999.9
P_VAPOR_KPA = 1.0
SUCTION_ID_MM = 125.0
GUARD = 0.015            # relative distance from any threshold below which a case is regenerated
NPSH_GUARD_M = 0.15
KINDS = ["random", "off_design_fail", "missing_npshr", "wrong_frequency", "out_of_domain", "motor_overload",
         "low_suction"]
SCEN = ("Low resistance", "Nominal", "High resistance")


@dataclass
class Truth:
    classification: str
    q_m3h: dict[str, Optional[float]]
    reasons: list[str] = field(default_factory=list)


@dataclass
class Case:
    id: str
    kind: str
    head_form: str                      # "polynomial" | "tabulated"
    config: PumpConfiguration
    system: ProjectSystemModel
    truth: Truth
    params: dict

    def to_json(self) -> dict:
        return {"id": self.id, "kind": self.kind, "head_form": self.head_form, "params": self.params,
                "truth": self.truth.__dict__, "config": self.config.model_dump(mode="json"),
                "system": self.system.model_dump(mode="json")}


class _Borderline(Exception):
    pass


# ------------------------------------------------------------------ analytic ground truth (independent maths)

def _poly(c: list[float], q: float) -> float:
    return sum(ci * q ** i for i, ci in enumerate(c))


def _npsha(p_abs: float, q: float) -> float:
    area = math.pi * (SUCTION_ID_MM / 1000) ** 2 / 4
    v = (q / 3600) / area
    return (p_abs - P_VAPOR_KPA) * 1000 / (RHO * G) + v * v / (2 * G)


def _shaft_kw(p: dict, q: float) -> float:
    h = p["H0"] - p["a"] * q * q
    return RHO * G * (q / 3600) * h / _poly(p["eta"], q) / 1000


def _near(x: float, thr: float, rel: float = GUARD) -> bool:
    return abs(x - thr) <= rel * max(abs(thr), 1e-9)


def ground_truth(p: dict, guard: float = GUARD, npsh_guard: float = NPSH_GUARD_M) -> Truth:
    """Label from closed form. Raises _Borderline when any decisive quantity is within `guard` (relative) /
    `npsh_guard` (m) of a threshold. guard=0 keeps borderline cases (used by the calibration study)."""
    lo, hi = p["q_min_valid"], p["q_max_valid"]
    fails, unknown_critical, reasons = [], [], []
    q: dict[str, Optional[float]] = {}
    for name, k, (qmin, qmax) in zip(SCEN, p["K"], p["ranges"]):
        qs = math.sqrt((p["H0"] - p["hs"]) / (p["a"] + k))
        for edge in (lo, hi, qmin, qmax):
            if _near(qs, edge, guard):
                raise _Borderline(f"{name}: Q {qs:.2f} near {edge}")
        if not lo <= qs <= hi:
            q[name] = None
            unknown_critical.append(name)
            reasons.append(f"{name}: intersection Q={qs:.2f} outside verified curve {lo:g}-{hi:g} -> UNKNOWN")
            continue
        q[name] = qs
        if not qmin <= qs <= qmax:
            fails.append(name)
            reasons.append(f"{name}: Q={qs:.2f} outside allowed {qmin:g}-{qmax:g} -> FAIL")
        if p["npshr"] is None:
            unknown_critical.append(f"npsh[{name}]")
        else:
            margin = _npsha(p["p_abs"], qs) - _poly(p["npshr"], qs)
            if abs(margin - p["npsh_margin"]) <= npsh_guard and npsh_guard > 0:
                raise _Borderline(f"{name}: NPSH margin {margin:.2f} near {p['npsh_margin']}")
            if margin < p["npsh_margin"]:
                fails.append(f"npsh[{name}]")
                reasons.append(f"{name}: NPSH margin {margin:.2f} m < {p['npsh_margin']} m -> FAIL")
    if p["npshr"] is None:
        reasons.append("NPSHr curve missing -> suction UNKNOWN")
    valid = [v for v in q.values() if v is not None]
    if valid:
        a, b = min(valid), max(valid)
        n = 2001
        pmax = max(_shaft_kw(p, a + (b - a) * i / (n - 1)) for i in range(n))
        limit = p["motor_kw"] * p["sf"]
        if guard > 0 and _near(pmax, limit, guard):
            raise _Borderline(f"shaft {pmax:.2f} near {limit}")
        if pmax > limit:
            fails.append("motor")
            reasons.append(f"max shaft power {pmax:.2f} kW > {limit:g} kW -> FAIL")
    if p["frequency_hz"] != 50 or p["voltage_v"] != 415:
        fails.append("electrical")
        reasons.append(f"{p['voltage_v']} V / {p['frequency_hz']} Hz vs 415 V / 50 Hz -> FAIL")
    if fails:
        cls = "INCOMPATIBLE"
    elif unknown_critical:
        cls = "INSUFFICIENT_EVIDENCE"
    else:
        cls = "DIRECT_EQUIVALENT"
    return Truth(cls, {k: (round(v, 6) if v is not None else None) for k, v in q.items()}, reasons)


# ------------------------------------------------------------------ random parameters per kind

def _params(rng: random.Random, kind: str) -> dict:
    qd = rng.uniform(85, 125)                                   # design flow, m3/h
    hs = rng.choice([0.0, rng.uniform(2, 12)])
    k_nom = rng.uniform(0.0015, 0.005)
    a = rng.uniform(0.0006, 0.004)
    q_nom_target = qd * rng.uniform(0.985, 1.015)               # pump selected near the duty point
    h0 = hs + (a + k_nom) * q_nom_target ** 2
    k = [k_nom * rng.uniform(0.6, 0.8), k_nom, k_nom * rng.uniform(1.2, 1.4)]
    ranges = [(round(qd, 1), round(qd * 1.2, 1)), (round(qd * 0.97, 1), round(qd * 1.03, 1)),
              (round(qd * 0.85, 1), round(qd * 1.05, 1))]
    lo, hi = round(qd * rng.uniform(0.6, 0.75)), round(qd * rng.uniform(1.3, 1.5))
    qb = qd * rng.uniform(0.95, 1.1)                            # best-efficiency flow
    e_max = rng.uniform(0.72, 0.86)
    c = rng.uniform(0.25, 0.4) / (max(qb - lo, hi - qb) ** 2)   # eta stays >= ~0.32 inside the domain
    eta = [e_max - c * qb * qb, 2 * c * qb, -c]
    npshr = [rng.uniform(1.2, 3.0), 0.0, rng.uniform(0.0001, 0.0003)]
    p = dict(H0=h0, a=a, hs=hs, K=k, ranges=ranges, q_min_valid=lo, q_max_valid=hi, eta=eta, npshr=npshr,
             motor_kw=18.5, sf=rng.choice([1.0, 1.15]), p_abs=rng.uniform(250, 450),
             npsh_margin=rng.choice([1.0, 1.5, 2.0]), frequency_hz=50, voltage_v=415, qd=qd)
    if kind == "off_design_fail":
        q_hi_target = ranges[2][0] * rng.uniform(0.9, 0.96)
        p["K"][2] = (h0 - hs) / q_hi_target ** 2 - a
    elif kind == "missing_npshr":
        p["npshr"] = None
    elif kind == "wrong_frequency":
        p["frequency_hz"], p["voltage_v"] = 60, 460
    elif kind == "out_of_domain":
        p["q_max_valid"] = round(math.sqrt((h0 - hs) / (a + k[0])) * rng.uniform(0.9, 0.96))
    elif kind == "motor_overload":
        p["motor_kw"], p["sf"] = rng.choice([5.5, 7.5]), 1.0
    elif kind == "low_suction":
        p["p_abs"] = rng.uniform(101.3, 125)
        p["npsh_margin"] = 2.0
    if kind != "motor_overload":    # pick the smallest standard motor that leaves >= GUARD of headroom
        p["motor_kw"] = 18.5
        for m in (7.5, 11.0, 15.0, 18.5):
            if _envelope_kw(p) <= m * p["sf"] * (1 - 2 * GUARD):
                p["motor_kw"] = m
                break
    return p


def _envelope_kw(p: dict) -> float:
    qs = [math.sqrt((p["H0"] - p["hs"]) / (p["a"] + k)) for k in p["K"]]
    qs = [q for q in qs if p["q_min_valid"] <= q <= p["q_max_valid"]]
    if not qs:
        return 0.0
    a, b = min(qs), max(qs)
    return max(_shaft_kw(p, a + (b - a) * i / 400) for i in range(401))


# ------------------------------------------------------------------ build schema objects

def _ev(cid: str, what: str) -> EvidenceReference:
    return EvidenceReference(source_type="calculation", document_title=f"Generated unseen case {cid} [SYNTHETIC]",
                             file_or_url="scripts/gen_cases.py", excerpt=what,
                             extraction_method=ExtractionMethod.CALCULATED,
                             provenance=DataProvenance.SYNTHETIC_DEMO)


def build(cid: str, p: dict, head_form: str) -> tuple[PumpConfiguration, ProjectSystemModel]:
    base = load_catalogue()["cfg_A"]
    lo, hi = p["q_min_valid"], p["q_max_valid"]
    common = dict(configuration_id=cid, q_min_valid=lo, q_max_valid=hi, speed_rpm=base.speed_rpm,
                  impeller_mm=base.impeller_mm)
    if head_form == "tabulated":
        qs = [lo + (hi - lo) * i / 8 for i in range(9)]
        head = PerformanceCurve(kind="head", q_points=qs, y_points=[p["H0"] - p["a"] * q * q for q in qs],
                                evidence=[_ev(cid, "head table (9 points)")], **common)
    else:
        head = PerformanceCurve(kind="head", poly_coeffs=[p["H0"], 0.0, -p["a"]],
                                evidence=[_ev(cid, "head polynomial")], **common)
    curves = [head, PerformanceCurve(kind="efficiency", poly_coeffs=p["eta"],
                                     evidence=[_ev(cid, "efficiency polynomial")], **common)]
    if p["npshr"] is not None:
        curves.append(PerformanceCurve(kind="npshr", poly_coeffs=p["npshr"],
                                       evidence=[_ev(cid, "NPSHr polynomial")], **common))
    cfg = base.model_copy(update={
        "id": cid, "manufacturer": "GENERATED [SYNTHETIC]", "model": cid, "configuration_code": cid,
        "curves": curves, "motor_kw": p["motor_kw"], "motor_service_factor": p["sf"],
        "frequency_hz": p["frequency_hz"], "voltage_v": p["voltage_v"], "shutoff_head_m": p["H0"],
        "evidence": [_ev(cid, "generated configuration")], "provenance": DataProvenance.SYNTHETIC_DEMO})
    sysm = load_system()
    scen = [s.model_copy(update={"k_system": k, "k_flow_unit": "m3/h", "h_static_m": p["hs"], "q_min": r[0],
                                 "q_max": r[1]})
            for s, k, r in zip(sysm.scenarios, p["K"], p["ranges"])]
    suction = sysm.suction.model_copy(update={"p_suction_abs_kpa": p["p_abs"], "p_vapor_kpa": P_VAPOR_KPA,
                                              "density_kg_m3": RHO, "suction_pipe_id_mm": SUCTION_ID_MM,
                                              "required_npsh_margin_m": p["npsh_margin"],
                                              "required_npsh_margin_ratio": None})
    h_duty = p["hs"] + p["K"][1] * p["qd"] ** 2
    reqs = [r.model_copy(update={"value": round(p["qd"], 3)}) if r.key == "duty_flow" else
            r.model_copy(update={"value": round(h_duty, 3)}) if r.key == "duty_head" else
            r.model_copy(update={"value": p["npsh_margin"]}) if r.key == "npsh_margin" else r
            for r in sysm.requirements]
    return cfg, sysm.model_copy(update={"scenarios": scen, "suction": suction, "requirements": reqs})


def generate(n: int = 100, seed: int = 2026, kinds: Optional[list[str]] = None, guard: float = GUARD,
             npsh_guard: float = NPSH_GUARD_M) -> list[Case]:
    """n cases cycling through the trap kinds; head curves alternate polynomial / tabulated (1 in 3).
    guard=0, npsh_guard=0 keep cases that sit right at a threshold (calibration study)."""
    rng = random.Random(seed)
    kinds = kinds or KINDS
    out: list[Case] = []
    i = 0
    while len(out) < n:
        kind = kinds[len(out) % len(kinds)]
        p = _params(rng, kind)
        try:
            truth = ground_truth(p, guard, npsh_guard)
        except _Borderline:
            continue
        cid = f"gen_{seed}_{len(out):04d}"
        form = "tabulated" if len(out) % 3 == 2 else "polynomial"
        cfg, sysm = build(cid, p, form)
        out.append(Case(cid, kind, form, cfg, sysm, truth, p))
        i += 1
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--out", help="write cases as JSON to this path")
    a = ap.parse_args()
    cases = generate(a.n, a.seed)
    from collections import Counter
    print(f"{len(cases)} SYNTHETIC cases (seed {a.seed})")
    print("by kind :", dict(Counter(c.kind for c in cases)))
    print("by truth:", dict(Counter(c.truth.classification for c in cases)))
    if a.out:
        Path(a.out).write_text(json.dumps([c.to_json() for c in cases], indent=1), encoding="utf-8")
        print("written", a.out)


if __name__ == "__main__":
    main()
