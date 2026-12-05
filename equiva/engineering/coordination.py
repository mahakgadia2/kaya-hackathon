"""Coordination impact: what other trades must change or confirm if this substitute is installed (board L10).

A standard substitution request (spec Section 01 25 00) asks for "a list of changes or revisions needed to other
parts of the work". This derives that list from the engineering result itself, so every row traces to a check or a
calculation:
  - an interface check that FAILs   -> the affected trade must change something (or reject the substitute);
  - an interface check that is UNKNOWN -> the trade must confirm a value nobody stated (never assumed equal);
  - the motor that will be installed -> electrical must confirm feeder, starter/VFD and protection for it;
  - an applied modification          -> piping fabricates it, and commissioning re-sets flow targets to the
                                        operating points re-solved with the modification's extra resistance;
  - each analysis Equiva does not do  -> the specialist trade that must review it.
Rows: {"trade", "item", "original" (what the specification requires), "substitute", "action", "source"}.
Pure and deterministic; no numbers are invented: a value not stated stays None and the action says so.
"""
from __future__ import annotations

from typing import Optional

from equiva.schemas import CheckStatus, EngineeringResult, ModificationPlan, PumpConfiguration

ELECTRICAL, PIPING, CIVIL, HYDRONIC = "Electrical", "Mechanical (piping)", "Civil / structural", \
    "Mechanical (hydronic balancing / commissioning)"

TRADE = {"voltage": ELECTRICAL, "frequency": ELECTRICAL, "phases": ELECTRICAL, "motor_max_kw": ELECTRICAL,
         "motor_loading": ELECTRICAL, "discharge_size_dn": PIPING, "discharge_orientation": PIPING,
         "flange_standard": PIPING, "flange_pressure_class": PIPING, "static_pressure": PIPING,
         "max_footprint": CIVIL}
# Hydraulic and NPSH results are the pump's own fitness (engineering checks), not work for another trade; their
# open questions go to the supplier as clarifications. They appear here only through the modification's flow targets.

SPECIALIST = {"nozzle_loads": "Mechanical (piping stress)", "pipe_stress": "Mechanical (piping stress)",
              "foundation_structural": CIVIL, "hydraulic_transients": "Mechanical (hydraulic transients)",
              "protection_coordination": ELECTRICAL}


def _v(x):
    return getattr(x, "value", x)


def coordination_impact(config: PumpConfiguration, result: EngineeringResult,
                        modification: Optional[ModificationPlan] = None) -> list[dict]:
    rows: list[dict] = []
    seen: set[tuple] = set()

    def add(trade, item, original, substitute, action, source):
        key = (trade, item, action)
        if key not in seen:
            seen.add(key)
            rows.append({"trade": trade, "item": item, "original": original, "substitute": substitute,
                         "action": action, "source": source})

    for c in result.checks:
        status, key = _v(c.status), c.requirement_key
        if c.category == "unsupported":
            low = key.lower()
            trade = SPECIALIST.get(key) or ("Mechanical (piping stress)" if ("nozzle" in low or "pipe" in low)
                                            else CIVIL if ("support" in low or "foundation" in low) else "Specialist")
            add(trade, key.replace("spool:", "spool: "), None, None,
                "specialist review required: not analysed by Equiva; release stays blocked until a responsible "
                "engineer records a clearance", f"check {key} (UNKNOWN by design)")
            continue
        trade = TRADE.get(key)
        if trade is None:
            continue
        where = f" [{c.scenario}]" if c.scenario else ""
        if status == CheckStatus.PASS.value:
            if modification is not None and c.resolvable_by_modification == modification.type_id \
                    and "resolved by" in (c.message or ""):   # differs from the spec; the modification bridges it
                add(trade, key + where, c.required, c.observed,
                    f"differs from the specification; build the connecting work to the approved "
                    f"{modification.type_id.replace('_', ' ')}", f"check {key}{where} resolved by modification")
            continue
        if status == CheckStatus.FAIL.value:
            fix = (f"; a permitted modification ({c.resolvable_by_modification}) may resolve it"
                   if c.resolvable_by_modification else "")
            add(trade, key + where, c.required, c.observed,
                f"change required or reject the substitute: {c.message}{fix}", f"check {key}{where} FAIL")
        elif status == CheckStatus.UNKNOWN.value:
            add(trade, key + where, c.required, c.observed, f"to be confirmed: {c.message}",
                f"check {key}{where} UNKNOWN")

    if config.motor_kw is not None:   # the motor that will actually be installed drives the electrical work
        fla = (f", FLA {config.full_load_current_a:g} A" if config.full_load_current_a is not None
               else "; full-load current not stated: to be confirmed")
        supply = ", ".join(s for s in (f"{config.voltage_v:g} V" if config.voltage_v else "",
                                       f"{config.frequency_hz:g} Hz" if config.frequency_hz else "",
                                       f"{config.phases} ph" if config.phases else "") if s)
        add(ELECTRICAL, "motor feeder, starter/VFD, protection", None,
            f"{config.motor_kw:g} kW" + (f" ({supply})" if supply else ""),
            f"confirm feeder cable, starter/VFD and protection settings for a {config.motor_kw:g} kW motor{fla}",
            "configuration motor data")
    else:
        add(ELECTRICAL, "motor feeder, starter/VFD, protection", None, None,
            "to be confirmed: motor rating not stated in the submittal", "configuration motor data")

    if config.weight_kg is None or config.footprint_mm is None:
        missing = " and ".join(x for x, v in (("weight", config.weight_kg), ("footprint", config.footprint_mm))
                               if v is None)
        add(CIVIL, "plinth and anchor bolts", None, None,
            f"to be confirmed: {missing} not stated in the submittal", "configuration weight/footprint")
    else:
        add(CIVIL, "plinth and anchor bolts", None,
            f"{config.weight_kg:g} kg, " + (" x ".join(f"{x:g}" for x in config.footprint_mm)
                                            if isinstance(config.footprint_mm, (list, tuple))
                                            else str(config.footprint_mm)) + " mm",
            "check plinth size, anchor-bolt pattern and load for the substitute's weight and footprint",
            "configuration weight/footprint")

    if modification is not None:
        flows = "; ".join(f"{op.scenario} {op.q_m3h:.2f} m³/h" for op in result.operating_points
                          if op.q_m3h is not None)
        dk = f"ΔK {modification.delta_k:g} m/({modification.k_flow_unit})²" if modification.delta_k else "added resistance"
        approvals = "; ".join(modification.required_approvals) or "none listed"
        add(PIPING, modification.type_id, None, dk,
            f"fabricate and install per the approved modification (approvals: {approvals}); supports and nozzle "
            "loads need specialist review", f"modification {modification.id}")
        if flows:
            add(HYDRONIC, "flow targets after modification", None, flows,
                "set balancing and commissioning targets to these operating points, re-solved with the "
                "modification's added resistance", "operating points (re-solved)")
    return rows
