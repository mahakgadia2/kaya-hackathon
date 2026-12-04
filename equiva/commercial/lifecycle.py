"""Lifecycle energy cost (spec §11): annual kWh = Σ P_elec(scenario OP) × annual hours.
Undiscounted and discounted (NPV) are reported separately; discounting only with an explicit rate and period."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Lifecycle:
    annual_energy_kwh: Optional[float]
    annual_energy_cost_inr: Optional[float]
    undiscounted_inr: Optional[int]
    npv_inr: Optional[int]
    per_scenario: dict = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)


def annual_energy(electrical_kw: dict[str, Optional[float]], hours: dict[str, Optional[float]]
                  ) -> tuple[Optional[float], dict, list[str]]:
    total, per, missing = 0.0, {}, []
    for sc, h in hours.items():
        if h is None:
            missing.append(f"annual operating hours for '{sc}'")
            continue
        p = electrical_kw.get(sc)
        if p is None:
            missing.append(f"electrical power at the '{sc}' operating point")
            continue
        per[sc] = {"kw": p, "hours": h, "kwh": p * h}
        total += p * h
    return (None if missing else total), per, missing


def lifecycle_cost(electrical_kw: dict[str, Optional[float]], hours: dict[str, Optional[float]],
                   price_inr_per_kwh: Optional[float], discount_rate: Optional[float] = None,
                   years: Optional[int] = None) -> Lifecycle:
    kwh, per, missing = annual_energy(electrical_kw, hours)
    assumptions = ["Energy only (maintenance not modelled); electrical power at each scenario's operating point"]
    if price_inr_per_kwh is None:
        missing.append("electricity tariff (INR/kWh)")
    if kwh is None or price_inr_per_kwh is None:
        return Lifecycle(kwh, None, None, None, per, missing, assumptions)
    annual = kwh * price_inr_per_kwh
    if years is None:
        return Lifecycle(kwh, annual, None, None, per, missing + ["evaluation period (years)"], assumptions)
    undiscounted = int(round(annual * years))
    npv = None
    if discount_rate is not None:
        npv = int(round(sum(annual / (1 + discount_rate) ** t for t in range(1, years + 1))))
        assumptions.append(f"NPV at {discount_rate:.0%} over {years} years, end-of-year cash flows, flat tariff")
    else:
        assumptions.append("No discount rate supplied: NPV not reported")
    return Lifecycle(kwh, annual, undiscounted, npv, per, missing, assumptions)
