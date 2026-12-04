"""Unit handling (Pint). Engineering works internally in SI for physics and in m3/h for curves/K.

The system-resistance coefficient K is dimensional: H[m] = K * Q^2 with Q in the unit K was defined for.
`k_to_m3h` converts any supported K onto the m3/h basis so all solver arithmetic uses one convention.
"""
from __future__ import annotations

import pint

ureg = pint.UnitRegistry()
ureg.define("imperial_gallon = 4.54609 * liter = imp_gal")

G = 9.80665  # m/s^2, standard gravity

_FLOW_UNITS = {
    "m3/h": ureg.meter ** 3 / ureg.hour,
    "m3/s": ureg.meter ** 3 / ureg.second,
    "L/s": ureg.liter / ureg.second,
    "gpm_us": ureg.gallon / ureg.minute,          # Pint 'gallon' = US liquid gallon
    "gpm_imp": ureg.imperial_gallon / ureg.minute,
}


class UnitError(ValueError):
    pass


def flow_factor(from_unit: str, to_unit: str) -> float:
    """Multiply a flow in `from_unit` by this factor to get it in `to_unit`."""
    try:
        return float((1 * _FLOW_UNITS[from_unit]).to(_FLOW_UNITS[to_unit]).magnitude)
    except KeyError as e:
        raise UnitError(f"Unsupported flow unit {e.args[0]!r}; supported: {sorted(_FLOW_UNITS)}") from None


def convert_flow(q: float, from_unit: str, to_unit: str) -> float:
    return q * flow_factor(from_unit, to_unit)


def k_to_m3h(k: float, k_flow_unit: str) -> float:
    """Re-express H = k * Q_u^2 as H = k' * Q_m3h^2.  Q_u = Q_m3h * f  =>  k' = k * f^2."""
    f = flow_factor("m3/h", k_flow_unit)
    return k * f * f


def m3h_to_m3s(q_m3h: float) -> float:
    return q_m3h / 3600.0


def gpm_interpretations(value: float) -> dict[str, float]:
    """An unqualified 'GPM' is ambiguous: return both readings in m3/h (never pick one silently)."""
    return {"US gpm": convert_flow(value, "gpm_us", "m3/h"),
            "Imperial gpm": convert_flow(value, "gpm_imp", "m3/h")}
