"""Electrical, mechanical and material interface checks (spec requirement vs submittal value, both cited),
plus explicit UNKNOWN rows for analyses this prototype does not implement."""
from __future__ import annotations

import re
from typing import Any, Callable, Optional

from equiva.engineering.units import G
from equiva.schemas import Check, CheckStatus, ProjectSystemModel, PumpConfiguration, Requirement

UNSUPPORTED_ANALYSES = [
    ("nozzle_loads", "Pump nozzle loads"),
    ("pipe_stress", "Pipe stress"),
    ("foundation_structural", "Foundation / structural"),
    ("hydraulic_transients", "Hydraulic transients (water hammer)"),
    ("protection_coordination", "Electrical protection coordination"),
]
UNSUPPORTED_NOTE = "not implemented in this prototype — requires specialist review"

# Keys whose absence from the specification must block, not silently pass.
CRITICAL_REQUIREMENT_KEYS = {"voltage", "frequency", "phases"}

# EN-GJL = grey cast iron (EN 1561), EN-GJS = spheroidal graphite / ductile iron (EN 1563).
_MATERIAL_RANK = [("cast iron", 0), ("en-gjl", 0), ("ductile iron", 1), ("en-gjs", 1), ("bronze", 2), ("stainless", 3)]

# Which submittal lines support which check (matched on the evidence excerpt, case-insensitive).
_EVIDENCE_TERMS = {
    "voltage": r"\bmotor\b|\d\s*v\b|volt", "frequency": r"\bhz\b|frequen", "phases": r"\bph(ase)?s?\b|\bmotor\b",
    "motor_max_kw": r"\bmotor\b|\bkw\b", "motor_loading": r"\bmotor\b|\bkw\b|efficien",
    "discharge_size_dn": r"discharge|\bdn\s*\d", "discharge_orientation": r"discharge|orientation",
    "flange_standard": r"flange|en\s*1092|asme|ansi", "flange_pressure_class": r"flange|\bpn\s*\d|class",
    "casing_material": r"casing|material", "fluid_temp": r"temp|degc|°c",
    "static_pressure": r"pressure|shut-?off|\bpn\s*\d", "max_footprint": r"footprint|dimension|plinth|base",
    "operating_flow": r"curve|head|flow",
}


def field_evidence(config: PumpConfiguration, key: str) -> list:
    """The configuration's evidence relevant to one check, de-duplicated. Falls back to all (de-duplicated)
    evidence when no excerpt matches, so a check is never left without its source."""
    seen, uniq = set(), []
    for e in config.evidence:
        k = (e.source_type, e.file_or_url, e.page, (e.excerpt or "").strip())
        if k not in seen:
            seen.add(k)
            uniq.append(e)
    pat = _EVIDENCE_TERMS.get(key)
    if not pat:
        return uniq
    hit = [e for e in uniq if e.excerpt and re.search(pat, e.excerpt, re.I)]
    if not hit:
        return uniq
    whole = [e for e in uniq if e.source_type == "catalogue"]
    return whole + [e for e in hit if e not in whole]


def _req(system: ProjectSystemModel, key: str) -> Optional[Requirement]:
    reqs = [r for r in system.requirements if r.key == key]
    return reqs[-1] if reqs else None


def _num(v: Any) -> Optional[float]:
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        m = re.search(r"-?\d+(?:\.\d+)?", v)
        return float(m.group()) if m else None
    return None


def _norm(s: Any) -> str:
    return re.sub(r"[\s_\-]+", "", str(s).lower())


def _pn(s: Any) -> Optional[float]:
    m = re.match(r"\s*pn\s*(\d+(?:\.\d+)?)", str(s), re.I)
    return float(m.group(1)) if m else None


def _pressure_rating(s: Any) -> Optional[tuple[str, float]]:
    """('PN', 16) for EN 1092 'PN16'; ('Class', 125) for ASME 'Class 125', '150#', '150 lb'. None if unrecognised."""
    s = str(s)
    m = re.search(r"\bpn\s*(\d+(?:\.\d+)?)", s, re.I)
    if m:
        return "PN", float(m.group(1))
    m = re.search(r"\bclass\s*(\d+)\b", s, re.I) or re.search(r"\b(\d+)\s*(?:#|lbs?\b)", s, re.I)
    if m:
        return "Class", float(m.group(1))
    return None


def _flange_class_rule(required: Any, observed: Any) -> Optional[bool]:
    """Same rating family: observed must be at least the required rating. PN vs ASME Class has no exact
    equivalence (it depends on material and temperature), so a mixed pair goes to an engineer (None -> UNKNOWN).
    A rating that is absent or unreadable is missing evidence, not a deviation: UNKNOWN for both families."""
    r, o = _pressure_rating(required), _pressure_rating(observed)
    if r is None or o is None:
        return None
    if r[0] != o[0]:
        return None
    return o[1] >= r[1]


def _material_rank(s: str) -> Optional[int]:
    s = s.lower()
    found = [rank for name, rank in _MATERIAL_RANK if name in s]
    return max(found) if found else None


def _mk(key: str, category: str, req: Optional[Requirement], config: PumpConfiguration, status: CheckStatus,
        required: str, observed: Optional[str], message: str, **kw) -> Check:
    default_mandatory = kw.pop("mandatory", True)
    return Check(requirement_key=key, category=category, status=status, required=required, observed=observed,
                 mandatory=req.mandatory if req else default_mandatory, message=message,
                 spec_evidence=list(req.evidence) if req else [], submittal_evidence=field_evidence(config, key),
                 requires_human_review=kw.pop("requires_human_review", status != CheckStatus.PASS)
                 or bool(req and (req.conflict or req.ambiguity)), **kw)


def _compare(key: str, category: str, label: str, system: ProjectSystemModel, config: PumpConfiguration,
             observed_value: Any, rule: Callable[[Any, Any], Optional[bool]], unit: str = "",
             resolvable: Optional[str] = None, not_specified: Optional[list[str]] = None) -> Optional[Check]:
    req = _req(system, key)
    if req is None or req.value is None:
        if key in CRITICAL_REQUIREMENT_KEYS:
            return Check(requirement_key=key, category=category, status=CheckStatus.UNKNOWN, mandatory=True,
                         required=None, observed=None if observed_value is None else f"{observed_value}{unit}",
                         requires_human_review=True, submittal_evidence=field_evidence(config, key),
                         message=f"{label}: project requirement not provided — cannot verify")
        if not_specified is not None:
            not_specified.append(key)
        return None
    required = f"{req.value}{unit}"
    if observed_value is None:
        return _mk(key, category, req, config, CheckStatus.UNKNOWN, required, None,
                   f"{label}: value not stated in the submittal for {config.configuration_code}")
    verdict = rule(req.value, observed_value)
    obs = f"{observed_value}{unit}"
    if verdict is None:
        msg = (f"{label}: motor rated {obs} on a {required} supply is within ±5 % (IEC 60034-1 zone A) — not a "
               "mismatch, but not proven: engineer to confirm" if key == "voltage"
               else f"{label}: '{obs}' cannot be compared automatically with '{required}' — engineer review")
        return _mk(key, category, req, config, CheckStatus.UNKNOWN, required, obs, msg)
    if verdict:
        return _mk(key, category, req, config, CheckStatus.PASS, required, obs,
                   f"{label}: {obs} meets {required}")
    return _mk(key, category, req, config, CheckStatus.FAIL, required, obs,
               f"{label}: {obs} does not meet {required}", resolvable_by_modification=resolvable)


def _eq_num(r, o):
    a, b = _num(r), _num(o)
    return None if a is None or b is None else abs(a - b) < 1e-6


def _voltage_rule(r, o):
    """Equal: PASS. Supply within ±5 % of the motor's rated voltage (IEC 60034-1 zone A, e.g. a 400 V motor on a
    415 V supply): not a mismatch, but not proven either -> None (UNKNOWN, engineer confirms). Further: FAIL."""
    a, b = _num(r), _num(o)
    if a is None or b is None:
        return None
    if abs(a - b) < 1e-6:
        return True
    return None if abs(a - b) <= 0.05 * b else False


def check_interfaces(config: PumpConfiguration, system: ProjectSystemModel) -> tuple[list[Check], list[str]]:
    """Returns (checks, not_specified_keys)."""
    ns: list[str] = []
    c = config
    out: list[Optional[Check]] = [
        _compare("voltage", "electrical", "Supply voltage", system, c, c.voltage_v, _voltage_rule, " V",
                 not_specified=ns),
        _compare("frequency", "electrical", "Supply frequency", system, c, c.frequency_hz, _eq_num, " Hz",
                 not_specified=ns),
        _compare("phases", "electrical", "Phases", system, c, c.phases, _eq_num, not_specified=ns),
        _compare("motor_max_kw", "electrical", "Motor rating", system, c, c.motor_kw,
                 lambda r, o: None if _num(r) is None else float(o) <= _num(r), " kW", not_specified=ns),
        _compare("discharge_size_dn", "mechanical", "Discharge connection size", system, c, c.discharge_size_dn,
                 _eq_num, resolvable="discharge_spool", not_specified=ns),
        _compare("discharge_orientation", "mechanical", "Discharge orientation", system, c,
                 c.discharge_orientation, lambda r, o: _norm(r) == _norm(o), resolvable="discharge_spool",
                 not_specified=ns),
        _compare("flange_standard", "mechanical", "Flange standard", system, c, c.flange_standard,
                 lambda r, o: _norm(r) == _norm(o), resolvable="adapter_reducer", not_specified=ns),
        _compare("flange_pressure_class", "mechanical", "Flange pressure class", system, c, c.flange_pressure_class,
                 _flange_class_rule,
                 resolvable="adapter_reducer", not_specified=ns),
        _compare("casing_material", "material", "Casing material", system, c, c.casing_material,
                 _material_rule, not_specified=ns),
        _temp_check(c, system, ns),
        _casing_pressure_check(c, system, ns),
        _footprint_check(c, system, ns),
    ]
    checks = [x for x in out if x is not None]
    checks += unsupported_checks()
    return checks, ns


def _material_rule(r, o):
    rs = str(r).lower()
    rr, ro = _material_rank(rs), _material_rank(str(o))
    if rr is None or ro is None:
        return None
    return ro >= rr if "or better" in rs else ro == rr


def _temp_check(c: PumpConfiguration, system: ProjectSystemModel, ns: list[str]) -> Optional[Check]:
    req = _req(system, "fluid_temp")
    t = _num(req.value) if req else system.suction.fluid_temp_c
    if t is None:
        ns.append("fluid_temp")
        return None
    rng = f"{c.min_fluid_temp_c}..{c.max_fluid_temp_c} degC"
    if c.min_fluid_temp_c is None or c.max_fluid_temp_c is None:
        return _mk("fluid_temp", "material", req, c, CheckStatus.UNKNOWN, f"{t:g} degC within rating", None,
                   "Fluid temperature: pump temperature rating not stated")
    ok = c.min_fluid_temp_c <= t <= c.max_fluid_temp_c
    return _mk("fluid_temp", "material", req, c, CheckStatus.PASS if ok else CheckStatus.FAIL,
               f"{t:g} degC within rating", rng,
               f"Fluid temperature {t:g} degC " + ("within" if ok else "outside") + f" pump rating {rng}")


def _casing_pressure_check(c: PumpConfiguration, system: ProjectSystemModel, ns: list[str]) -> Optional[Check]:
    req = _req(system, "static_pressure")
    static = _num(req.value) if req and req.value is not None else system.static_pressure_kpa
    rho = system.suction.density_kg_m3 or 1000.0
    required = f"static + shutoff <= {c.max_casing_pressure_kpa} kPa"
    shutoff, basis = c.shutoff_head_m, ""
    if shutoff is None:   # a published curve that starts at zero flow states the shutoff head itself
        from equiva.engineering.curves import get_curve
        head, _ = get_curve(c, "head")
        if head is not None and head.q_min <= 0.0:
            shutoff, basis = head.evaluate(0.0), " (shutoff = published head at zero flow)"
    missing = [m for m, v in (("system static pressure", static), ("shutoff head", shutoff),
                              ("maximum casing pressure", c.max_casing_pressure_kpa)) if v is None]
    if missing:
        return _mk("static_pressure", "mechanical", req, c, CheckStatus.UNKNOWN, required, None,
                   "Casing pressure: cannot verify — missing " + ", ".join(missing), mandatory=True)
    p = static + shutoff * rho * G / 1000.0
    ok = p <= c.max_casing_pressure_kpa
    note = f" (requirement conflict: {req.conflict})" if req and req.conflict else ""
    return _mk("static_pressure", "mechanical", req, c, CheckStatus.PASS if ok else CheckStatus.FAIL, required,
               f"{p:.0f} kPa", f"Max casing pressure {static:g} kPa static (gauge) + shutoff {shutoff:g} m{basis} "
               f"= {p:.0f} kPa " + ("<=" if ok else ">") + f" {c.max_casing_pressure_kpa:g} kPa{note}",
               margin=round(c.max_casing_pressure_kpa - p, 1), mandatory=True)


def _footprint_check(c: PumpConfiguration, system: ProjectSystemModel, ns: list[str]) -> Optional[Check]:
    req = _req(system, "max_footprint")
    if req is None or req.value is None:
        ns.append("max_footprint")
        return None
    dims = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", str(req.value))]
    factor = _length_to_mm(req.unit, req.value)
    as_written = f"{req.value}" + (f" {req.unit}" if req.unit and req.unit.lower() not in str(req.value).lower() else "")
    if len(dims) != 2 or c.footprint_mm is None or factor is None:
        return _mk("max_footprint", "mechanical", req, c, CheckStatus.UNKNOWN, as_written,
                   None if c.footprint_mm is None else f"{c.footprint_mm[0]:g} x {c.footprint_mm[1]:g} mm",
                   "Footprint: cannot compare automatically" + (" (length unit not recognised)" if factor is None else ""))
    limit = [d * factor for d in dims]
    ok = all(a <= b for a, b in zip(sorted(c.footprint_mm), sorted(limit)))
    lim_txt = f"{limit[0]:g} x {limit[1]:g} mm" + ("" if factor == 1.0 else f" (= {as_written})")
    return _mk("max_footprint", "mechanical", req, c, CheckStatus.PASS if ok else CheckStatus.FAIL,
               f"<= {lim_txt}", f"{c.footprint_mm[0]:g} x {c.footprint_mm[1]:g} mm",
               "Footprint " + ("fits" if ok else "exceeds") + f" the {lim_txt} plinth")


_LENGTH_MM = {"mm": 1.0, "millimetre": 1.0, "millimeter": 1.0, "cm": 10.0, "m": 1000.0, "metre": 1000.0,
              "meter": 1000.0, "in": 25.4, "inch": 25.4, "inches": 25.4, '"': 25.4, "ft": 304.8, "feet": 304.8,
              "foot": 304.8, "'": 304.8}


def _length_to_mm(unit: Optional[str], value: Any) -> Optional[float]:
    """mm per unit of a footprint limit. The unit comes from req.unit, else from a unit written after the numbers;
    no unit at all -> mm (the canonical unit). A unit that is present but not recognised -> None (UNKNOWN)."""
    u = (unit or "").strip().lower().rstrip(".")
    if not u:
        m = re.search(r"\d\s*([a-z\"']+)\.?\s*$", str(value).strip().lower())
        u = m.group(1) if m else "mm"
    return _LENGTH_MM.get(u)


def unsupported_checks() -> list[Check]:
    return [Check(requirement_key=key, category="unsupported", status=CheckStatus.UNKNOWN, mandatory=True,
                  requires_human_review=True, required="specialist analysis",
                  message=f"{label}: {UNSUPPORTED_NOTE}") for key, label in UNSUPPORTED_ANALYSES]
