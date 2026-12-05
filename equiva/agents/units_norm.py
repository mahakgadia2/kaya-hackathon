"""Deterministic unit normalisation for extracted requirements (product side).

Canonical units (see equiva/schemas.py): flow m3/h, head m, pressure kPa, power kW, voltage V, frequency Hz,
temperature degC, length mm. Ambiguous units are NEVER converted: GPM / gal without US or Imperial qualifier
returns an ambiguity message instead of a value.
"""
from __future__ import annotations

import re
from typing import Optional

import pint

ureg = pint.UnitRegistry()
Q_ = ureg.Quantity

CANONICAL = {"flow": "m**3/hour", "head": "meter", "pressure": "kilopascal", "power": "kilowatt",
             "voltage": "volt", "frequency": "hertz", "length": "millimeter"}

# key -> physical dimension
KEY_DIMENSION = {
    "duty_flow": "flow", "existing_pump_flow": "flow",
    "duty_head": "head",
    "static_pressure": "pressure", "suction_abs_pressure": "pressure",
    "motor_max_kw": "power",
    "voltage": "voltage", "frequency": "frequency",
    "npsh_margin": "head",
    "fluid_temp": "temperature",
}

CANON_LABEL = {"flow": "m3/h", "head": "m", "pressure": "kPa", "power": "kW", "voltage": "V",
               "frequency": "Hz", "temperature": "degC", "length": "mm"}

_ALIASES = [
    (r"^m3/?h(r)?$|^m³/h$|^cmh$|^cum/?hr?$", "m**3/hour"),
    (r"^l/?s$|^lps$", "liter/second"),
    (r"^m3/?s$", "m**3/second"),
    (r"^m$|^metres?$|^meters?$|^mwc$|^m\s*wc$", "meter"),
    (r"^ft$|^feet$|^ft\s*hd$|^ftwc$|^fthead$|^feetofhead$|^ft\(head\)$", "foot"),
    (r"^kpa(\(g\)|g)?$", "kilopascal"),
    (r"^kpa\(a\)$|^kpaa$|^kpa\(abs\)$", "kilopascal"),
    (r"^bar(g)?$|^bar\(g\)$", "bar"),
    (r"^psi[ag]?$|^psi\([ag]\)$", "psi"),
    (r"^kw$", "kilowatt"),
    (r"^hp$", "horsepower"),
    (r"^v$|^volts?$", "volt"),
    (r"^hz$", "hertz"),
    (r"^mm$", "millimeter"),
    (r"^us\s*gpm$|^usgpm$|^gpm\s*\(us\)$", "gallon/minute"),
    (r"^imp\.?\s*gpm$|^igpm$|^gpm\s*\(imp(erial)?\)$", "imperial_gallon/minute"),
]


def _pint_unit(unit_text: str) -> Optional[str]:
    u = unit_text.strip().lower().replace(" ", "") if unit_text else ""
    u = u.replace("³", "3")
    for pat, target in _ALIASES:
        if re.match(pat, u):
            return target
    return None


def is_ambiguous_unit(unit_text: Optional[str]) -> Optional[str]:
    if not unit_text:
        return None
    u = unit_text.strip().lower()
    if re.fullmatch(r"g\.?p\.?m\.?|gal/min|gallons?\s*per\s*minute|gal\.?/?min", u):
        return ("GPM is not stated as US or Imperial gallons "
                "(1 US gpm = 0.2271 m3/h; 1 Imp gpm = 0.2728 m3/h). Not converted - needs clarification.")
    if re.fullmatch(r"gal(lons?)?", u):
        return "Gallon type (US / Imperial) not stated - not converted."
    if u in ("tons", "ton", "tr"):
        return "Ton (refrigeration vs mass) not stated - not converted."
    return None


def normalise(key: str, value: float | str | None, unit_text: Optional[str]) -> dict:
    """Return {"value", "unit", "ambiguity", "note"}. Non-numeric values pass through unchanged."""
    dim = KEY_DIMENSION.get(key)
    if value is None or isinstance(value, str) or dim is None:
        return {"value": value, "unit": unit_text, "ambiguity": None, "note": None}
    amb = is_ambiguous_unit(unit_text)
    if amb:
        return {"value": None, "unit": None, "ambiguity": amb, "note": f"as written: {value} {unit_text}"}
    if dim == "temperature":
        u = (unit_text or "").lower().replace("°", "").replace(" ", "")
        if u in ("c", "degc", "celsius", ""):
            return {"value": float(value), "unit": "degC", "ambiguity": None, "note": None}
        if u in ("f", "degf", "fahrenheit"):
            return {"value": round((float(value) - 32) * 5 / 9, 3), "unit": "degC", "ambiguity": None,
                    "note": f"converted from {value} degF"}
        return {"value": None, "unit": None, "ambiguity": f"Unrecognised temperature unit '{unit_text}'",
                "note": None}
    pu = _pint_unit(unit_text or "")
    if pu is None:
        if not unit_text:
            return {"value": float(value), "unit": CANON_LABEL[dim], "ambiguity": None,
                    "note": "no unit written; canonical unit assumed - verify"}
        return {"value": None, "unit": None, "ambiguity": f"Unrecognised unit '{unit_text}' - not converted",
                "note": None}
    try:
        q = Q_(float(value), pu).to(CANONICAL[dim])
    except pint.DimensionalityError:
        return {"value": None, "unit": None,
                "ambiguity": f"Unit '{unit_text}' is not a {dim} unit - check extraction", "note": None}
    converted = pu != CANONICAL[dim]
    return {"value": round(q.magnitude, 4), "unit": CANON_LABEL[dim], "ambiguity": None,
            "note": f"converted from {value} {unit_text}" if converted else None}


# ---- flow / head factors for scenario and curve conversion (exact definitions) -------------------
FLOW_TO_M3H = {"m**3/hour": 1.0, "liter/second": 3.6, "m**3/second": 3600.0,
               "gallon/minute": 0.0037854117840 * 60, "imperial_gallon/minute": 0.00454609 * 60}
HEAD_TO_M = {"meter": 1.0, "foot": 0.3048}


def flow_factor_to_m3h(unit_text: str | None) -> tuple[float | None, str | None]:
    """(factor, problem). Ambiguous GPM returns (None, reason) - never guessed."""
    amb = is_ambiguous_unit(unit_text)
    if amb:
        return None, amb
    pu = _pint_unit(unit_text or "m3/h")
    if pu not in FLOW_TO_M3H:
        return None, f"Unrecognised flow unit '{unit_text}'"
    return FLOW_TO_M3H[pu], None


def head_factor_to_m(unit_text: str | None) -> tuple[float | None, str | None]:
    pu = _pint_unit(unit_text or "m")
    if pu not in HEAD_TO_M:
        return None, f"Unrecognised head unit '{unit_text}'"
    return HEAD_TO_M[pu], None
