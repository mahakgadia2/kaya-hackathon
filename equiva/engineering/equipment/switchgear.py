"""Low-voltage switchgear / switchboard (up to 600 V class) behind the EquipmentClass interface. OWNER: Udityt0989.

Deterministic checks, each citing the rule it applies. Where a rule needs data the documents do not give, the
check is UNKNOWN (never PASS). The "real system" is a set of scenarios: the switchboard is checked at the load it
carries and the fault current it sees in each one (normal; partner side out in a 2N design; generator paralleled
during a closed-transition retransfer), not just against the datasheet line.

Rules used (references are to the rule, not quoted):
  - Available fault current from the transformer: I_fl = S / (sqrt(3) * V); I_sc = I_fl / Z_pu, with the transformer
    impedance at its negative tolerance where a scenario says so (IEEE C57.12.00 allows -7.5 % on %Z for
    two-winding units). Generator: I_fl / X"d. Motors: multiplier x full-load current (the multiplier must be stated).
    Contributions are added arithmetically (conservative: same X/R assumed, utility source impedance ignored).
  - Continuous load on the main device: an overcurrent device not listed for 100 % continuous operation may carry
    at most 80 % of its rating continuously (NEC 215.3 / 230.42(A): 125 % of the continuous load plus the
    non-continuous load must not exceed the rating). A 100 %-rated device: continuous + non-continuous <= rating.
  - Working space depth in front (and behind, if rear access is needed): NEC Table 110.26(A)(1), by voltage to
    ground and Condition 1/2/3: 0-150 V: 0.9/0.9/0.9 m; 151-600 V: 0.9/1.07/1.22 m.
  - Large equipment (>= 1200 A and wider than 1.8 m): an entrance at each end of the working space
    (NEC 110.26(C)(2)); fewer than two -> FAIL, not stated -> UNKNOWN.
  - Enclosure: NEMA 250 indoor ladder 1 < 2 < 12 (each adds protection to the one before); IEC 60529 IP digits
    compared digit by digit (second digit only up to 6); NEMA -> IP by NEMA 250's conversion table (a NEMA type
    meets at least that IP). Anything else -> UNKNOWN (ask the manufacturer).
  - Floor loading: weight x g / footprint area <= floor rating (uniform load; point loads are not computed).
Not computed (UNKNOWN until a named engineer clears them): see UNKNOWN_LIST.
"""
from __future__ import annotations

import math
from typing import Literal, Optional

from pydantic import BaseModel, Field

from equiva.engineering.equipment.base import EquipmentClass, RepairOption, SpecField, unsupported_checks
from equiva.schemas import (Check, CheckStatus, DataProvenance, EvidenceReference, ExtractionMethod, Requirement)

G = 9.80665
SQRT3 = math.sqrt(3.0)
TX_NEG_TOLERANCE_PCT_DEFAULT = 7.5     # IEEE C57.12.00 tolerance on %Z of a two-winding transformer
NOTE_UNSUPPORTED = "not computed by Equiva - needs a named engineer's study and ENGINEERING_CLEARANCE"

UNKNOWN_LIST: list[tuple[str, str]] = [
    ("protection_coordination", "Protection coordination / selectivity study"),
    ("arc_flash", "Arc-flash incident energy and PPE labelling (IEEE 1584 / NFPA 70E)"),
    ("xr_asymmetry", "X/R (asymmetry) adjustment of breaker interrupting ratings"),
    ("seismic_anchorage", "Seismic anchorage and structural attachment"),
    ("heat_dissipation", "Heat dissipation and room cooling"),
]

# NEC Table 110.26(A)(1), metres: voltage to ground band -> (Condition 1, 2, 3)
_WORKING_SPACE_M = {"0-150": (0.9, 0.9, 0.9), "151-600": (0.9, 1.07, 1.22)}
# NEMA 250 indoor ladder (each type adds protection to the previous)
_NEMA_LADDER = ["1", "2", "12"]
# NEMA 250 Annex: a NEMA type meets at least this IP code (one-way conversion)
_NEMA_TO_IP = {"1": "IP10", "2": "IP11", "3": "IP54", "3R": "IP14", "3S": "IP54", "4": "IP56", "4X": "IP56",
               "5": "IP52", "6": "IP67", "6P": "IP67", "12": "IP52", "12K": "IP52", "13": "IP54"}


# ------------------------------------------------------------------------------------------------ models

class FaultSource(BaseModel):
    name: str
    kind: Literal["transformer", "generator", "motors"]
    kva: Optional[float] = None
    voltage_v: Optional[float] = None
    impedance_pct: Optional[float] = None                 # transformer %Z (nameplate)
    impedance_neg_tolerance_pct: float = TX_NEG_TOLERANCE_PCT_DEFAULT
    subtransient_reactance_pu: Optional[float] = None     # generator X"d
    motor_fla_a: Optional[float] = None                   # total running motor full-load current
    contribution_multiplier: Optional[float] = None       # motors: x FLA (must be stated)
    evidence: list[EvidenceReference] = Field(default_factory=list)


class SwitchgearScenario(BaseModel):
    name: str
    continuous_load_a: float
    noncontinuous_load_a: float = 0.0
    sources: list[str]                                    # FaultSource names connected in this state
    transformer_at_min_impedance: bool = False            # apply the negative %Z tolerance
    mandatory: bool = True
    evidence: list[EvidenceReference] = Field(default_factory=list)


class SwitchgearRoom(BaseModel):
    name: str = "electrical room"
    length_mm: Optional[float] = None                     # wall the line-up stands along
    depth_mm: Optional[float] = None                      # from that wall to the opposite wall
    floor_rating_kpa: Optional[float] = None
    entrances: Optional[int] = None                       # to the working space
    working_space_condition: Optional[Literal[1, 2, 3]] = None
    evidence: list[EvidenceReference] = Field(default_factory=list)


class SwitchgearSystem(BaseModel):
    """The real system the switchboard goes into: spec requirements + single-line + room."""
    tag: str
    nominal_voltage_v: Optional[float] = None
    voltage_to_ground_v: Optional[float] = None
    phases: Optional[int] = None
    wires: Optional[int] = None
    frequency_hz: Optional[float] = None
    required_bus_a: Optional[float] = None
    required_sccr_ka: Optional[float] = None              # what the spec states (a line item, not the real fault)
    enclosure_required: Optional[str] = None              # e.g. "NEMA 1", "IP31"
    cable_entry_required: Optional[Literal["top", "bottom", "either"]] = None
    sources: list[FaultSource] = Field(default_factory=list)
    scenarios: list[SwitchgearScenario] = Field(default_factory=list)
    room: SwitchgearRoom = Field(default_factory=SwitchgearRoom)
    requirements: list[Requirement] = Field(default_factory=list)   # the cited spec lines behind the fields above


class SwitchgearConfiguration(BaseModel):
    id: str
    equipment_class: Literal["lv_switchgear"] = "lv_switchgear"   # lets governance take it as a ConfigurationRef
    manufacturer: str
    model: str
    configuration_code: str = ""
    revision: int = 1
    rated_voltage_v: Optional[float] = None               # maximum rated voltage (e.g. 600)
    phases: Optional[int] = None
    wires: Optional[int] = None
    frequency_hz: Optional[float] = None
    bus_rating_a: Optional[float] = None
    main_breaker_a: Optional[float] = None
    main_breaker_100pct_rated: Optional[bool] = None
    short_circuit_rating_ka: Optional[float] = None       # assembly short-circuit current rating / bus withstand
    main_interrupting_ka: Optional[float] = None
    feeder_interrupting_ka: Optional[float] = None        # lowest feeder device rating
    enclosure: Optional[str] = None
    cable_entry: list[Literal["top", "bottom"]] = Field(default_factory=list)
    width_mm: Optional[float] = None
    depth_mm: Optional[float] = None
    weight_kg: Optional[float] = None
    rear_access_required: Optional[bool] = None
    pull_section_width_mm: Optional[float] = None         # optional top-entry pull section, if the maker offers one
    pull_section_weight_kg: Optional[float] = None
    provenance: DataProvenance = DataProvenance.SYNTHETIC_DEMO
    field_evidence: dict[str, EvidenceReference] = Field(default_factory=dict)


# ------------------------------------------------------------------------------------------------ helpers

def calc_ev(text: str) -> EvidenceReference:
    return EvidenceReference(source_type="calculation", document_title="Equiva deterministic engineering engine",
                             excerpt=text, extraction_method=ExtractionMethod.CALCULATED)


def full_load_current_a(kva: float, voltage_v: float) -> float:
    return kva * 1000.0 / (SQRT3 * voltage_v)


def source_fault_ka(src: FaultSource, system_v: float, min_impedance: bool) -> tuple[Optional[float], str]:
    """(kA, formula text) or (None, reason)."""
    if src.kind == "transformer":
        if not (src.kva and src.impedance_pct):
            return None, f"{src.name}: kVA or %Z not stated"
        v = src.voltage_v or system_v
        z = src.impedance_pct * ((1 - src.impedance_neg_tolerance_pct / 100) if min_impedance else 1.0)
        i = full_load_current_a(src.kva, v) / (z / 100) / 1000
        return i, (f"{src.name}: {src.kva:g} kVA / (sqrt3 x {v:g} V) / {z:.4g} %Z"
                   + (f" (nameplate {src.impedance_pct:g} % at -{src.impedance_neg_tolerance_pct:g} % tolerance)"
                      if min_impedance else "") + f" = {i:.2f} kA")
    if src.kind == "generator":
        if not (src.kva and src.subtransient_reactance_pu):
            return None, f"{src.name}: kVA or X\"d not stated"
        v = src.voltage_v or system_v
        i = full_load_current_a(src.kva, v) / src.subtransient_reactance_pu / 1000
        return i, f"{src.name}: {src.kva:g} kVA / (sqrt3 x {v:g} V) / X\"d {src.subtransient_reactance_pu:g} = {i:.2f} kA"
    if not (src.motor_fla_a and src.contribution_multiplier):
        return None, f"{src.name}: motor FLA or contribution multiplier not stated"
    i = src.motor_fla_a * src.contribution_multiplier / 1000
    return i, f"{src.name}: {src.contribution_multiplier:g} x {src.motor_fla_a:g} A = {i:.2f} kA"


def available_fault_ka(system: SwitchgearSystem, sc: SwitchgearScenario) -> tuple[Optional[float], list[str]]:
    if not system.nominal_voltage_v:
        return None, ["system nominal voltage not stated"]
    by_name = {s.name: s for s in system.sources}
    total, parts = 0.0, []
    for name in sc.sources:
        src = by_name.get(name)
        if src is None:
            return None, [f"scenario {sc.name!r} names an undefined source {name!r}"]
        ka, text = source_fault_ka(src, system.nominal_voltage_v, sc.transformer_at_min_impedance)
        if ka is None:
            return None, [text]
        total += ka
        parts.append(text)
    return total, parts


def working_space_m(voltage_to_ground_v: float, condition: int) -> Optional[float]:
    if voltage_to_ground_v <= 150:
        return _WORKING_SPACE_M["0-150"][condition - 1]
    if voltage_to_ground_v <= 600:
        return _WORKING_SPACE_M["151-600"][condition - 1]
    return None


def _norm_enclosure(s: str) -> tuple[str, str] | None:
    import re
    t = s.upper().replace(" ", "")
    m = re.search(r"IP(\d)(\d|X)", t)
    if m:
        return "IP", m.group(1) + m.group(2)
    m = re.search(r"(?:NEMA|TYPE)(?:TYPE)?(\d{1,2}[A-Z]?)", t)
    if m:
        return "NEMA", m.group(1)
    return None


def _ip_meets(have: str, need: str) -> Optional[bool]:
    h1, h2 = have[0], have[1]
    n1, n2 = need[0], need[1]
    if int(h1) < int(n1):
        return False
    if n2 == "X":
        return True
    if h2 == "X":
        return None
    if int(n2) > 6 or int(h2) > 6:
        return True if h2 == n2 else None     # IPX7/X8 do not cover jets (X5/X6); only equal is certain
    return int(h2) >= int(n2)


def enclosure_meets(have: Optional[str], need: Optional[str]) -> tuple[Optional[bool], str]:
    if not have or not need:
        return None, "enclosure rating not stated"
    h, n = _norm_enclosure(have), _norm_enclosure(need)
    if not h or not n:
        return None, f"cannot read enclosure rating ({have!r} vs {need!r})"
    if h == n:
        return True, "same rating"
    if h[0] == "NEMA" and n[0] == "NEMA":
        if h[1] in _NEMA_LADDER and n[1] in _NEMA_LADDER:
            ok = _NEMA_LADDER.index(h[1]) >= _NEMA_LADDER.index(n[1])
            return ok, "NEMA 250 indoor ladder 1 < 2 < 12"
        return None, "NEMA types outside the 1/2/12 ladder: confirm against NEMA 250 with the manufacturer"
    if h[0] == "IP" and n[0] == "IP":
        ok = _ip_meets(h[1], n[1])
        return ok, "IEC 60529 digits compared" if ok is not None else "IEC 60529: IPX7/X8 do not imply X5/X6"
    if h[0] == "NEMA" and n[0] == "IP":
        ip = _NEMA_TO_IP.get(h[1])
        if ip and _ip_meets(ip[2:], n[1]):
            return True, f"NEMA {h[1]} meets at least {ip} (NEMA 250 conversion)"
        return None, f"NEMA {h[1]} -> {ip or 'no listed IP'} does not show {need}: ask the manufacturer"
    return None, "an IP code cannot be converted to a NEMA type: ask the manufacturer"


def _spec_ev(system: SwitchgearSystem, key: str) -> list[EvidenceReference]:
    return [e for r in system.requirements if r.key == key for e in r.evidence]


def _sub_ev(cfg: SwitchgearConfiguration, *fields: str) -> list[EvidenceReference]:
    return [cfg.field_evidence[f] for f in fields if f in cfg.field_evidence]


def _check(key, category, status, *, scenario=None, required=None, observed=None, margin=None, message="",
           spec=None, sub=None, calc=None, repair=None, mandatory=True) -> Check:
    return Check(requirement_key=key, category=category, scenario=scenario, status=status, required=required,
                 observed=observed, margin=None if margin is None else round(margin, 4), message=message,
                 spec_evidence=spec or [], submittal_evidence=sub or [], calc_evidence=calc or [],
                 resolvable_by_modification=repair, mandatory=mandatory,
                 requires_human_review=status != CheckStatus.PASS)


def _unknown(key, category, message, *, scenario=None, spec=None, sub=None) -> Check:
    return _check(key, category, CheckStatus.UNKNOWN, scenario=scenario, message=message, spec=spec, sub=sub)


# ------------------------------------------------------------------------------------------------ the class

class LowVoltageSwitchgear(EquipmentClass):
    id = "lv_switchgear"
    label = "Low-voltage switchgear / switchboard (600 V class)"

    def required_spec_fields(self) -> list[SpecField]:
        return [SpecField("nominal_voltage", "System nominal voltage", "V", critical=True),
                SpecField("system_configuration", "Phases and wires (e.g. 3-phase 4-wire)", critical=True),
                SpecField("frequency", "Frequency", "Hz", critical=True),
                SpecField("bus_rating", "Main bus rating", "A", critical=True),
                SpecField("short_circuit_rating", "Short-circuit current rating", "kA", critical=True),
                SpecField("enclosure", "Enclosure type (NEMA or IP)"),
                SpecField("cable_entry", "Cable entry (top / bottom)"),
                SpecField("fault_sources", "Upstream sources: transformer kVA and %Z, generator X\"d, motor load "
                                           "(single-line diagram)", critical=True),
                SpecField("load_by_scenario", "Continuous load in each operating state (load schedule)",
                          "A", critical=True),
                SpecField("room", "Room length, depth, floor rating, entrances, NEC 110.26 condition")]

    def scenario_set(self, system: SwitchgearSystem) -> list[str]:
        return [s.name for s in system.scenarios]

    def repair_library(self) -> list[RepairOption]:
        return [
            RepairOption(id="top_entry_pull_section", name="Top-entry pull section (manufacturer option)",
                         implemented=True,
                         applicability="Cables arrive from above but the offered line-up is bottom-entry only, and "
                                       "the manufacturer offers a pull section",
                         resolves=("cable_entry",),
                         required_evidence=("pull section width and weight from the manufacturer",),
                         required_approvals=("Electrical engineer approval of the revised line-up",
                                             "Structural check of the added weight")),
            RepairOption(id="hundred_percent_main", name="100 %-rated main breaker (factory option)",
                         implemented=False,
                         applicability="Main device not listed for 100 % continuous operation; a factory option, "
                                       "so the supplier must confirm it, its price and its lead time",
                         resolves=("main_device_continuous_load",)),
            RepairOption(id="bottom_entry_transition", name="Bottom-entry transition section", implemented=False,
                         applicability="Cables arrive from below but the line-up is top-entry only",
                         resolves=("cable_entry",)),
        ]

    def unknown_list(self) -> list[tuple[str, str]]:
        return list(UNKNOWN_LIST)

    # -------------------------------------------------------------------------------------------- checks
    def run_checks(self, cfg: SwitchgearConfiguration, system: SwitchgearSystem, repair_id: Optional[str] = None):
        checks: list[Check] = []
        values: dict = {}
        assumptions: list[str] = []
        not_specified: list[str] = []
        width, weight = cfg.width_mm, cfg.weight_kg
        entry = list(cfg.cable_entry)
        repair_note = ""
        if repair_id == "top_entry_pull_section":
            if cfg.pull_section_width_mm is None or cfg.pull_section_weight_kg is None:
                checks.append(_unknown("cable_entry", "mechanical",
                                       "Top-entry pull section: width and weight not stated by the manufacturer",
                                       sub=_sub_ev(cfg, "pull_section")))
            else:
                width = None if width is None else width + cfg.pull_section_width_mm
                weight = None if weight is None else weight + cfg.pull_section_weight_kg
                entry = sorted(set(entry) | {"top"})
                repair_note = (f" (with the top-entry pull section: +{cfg.pull_section_width_mm:g} mm, "
                               f"+{cfg.pull_section_weight_kg:g} kg)")

        # 1. voltage
        if system.nominal_voltage_v is None:
            not_specified.append("System nominal voltage")
            checks.append(_unknown("voltage", "electrical", "System nominal voltage not stated in the spec"))
        elif cfg.rated_voltage_v is None:
            checks.append(_unknown("voltage", "electrical", "Rated voltage not stated in the datasheet",
                                   spec=_spec_ev(system, "nominal_voltage")))
        else:
            ok = cfg.rated_voltage_v >= system.nominal_voltage_v
            checks.append(_check("voltage", "electrical", CheckStatus.PASS if ok else CheckStatus.FAIL,
                                 required=f">= {system.nominal_voltage_v:g} V", observed=f"{cfg.rated_voltage_v:g} V",
                                 margin=cfg.rated_voltage_v - system.nominal_voltage_v,
                                 message="Rated voltage covers the system voltage" if ok else
                                 "Rated voltage is below the system voltage",
                                 spec=_spec_ev(system, "nominal_voltage"), sub=_sub_ev(cfg, "rated_voltage_v")))
        # 2. phases / wires, frequency
        for key, need, have, label in (("system_configuration", (system.phases, system.wires),
                                        (cfg.phases, cfg.wires), "Phases / wires"),
                                       ("frequency", (system.frequency_hz,), (cfg.frequency_hz,), "Frequency")):
            if all(n is None for n in need):
                not_specified.append(label)
                checks.append(_unknown(key, "electrical", f"{label} not stated in the spec"))
            elif any(n is not None and h is None for n, h in zip(need, have)):
                checks.append(_unknown(key, "electrical", f"{label} not stated in the datasheet",
                                       spec=_spec_ev(system, key)))
            else:
                ok = all(n is None or n == h for n, h in zip(need, have))
                fmt = lambda t: " / ".join(f"{x:g}" for x in t if x is not None)   # noqa: E731
                checks.append(_check(key, "electrical", CheckStatus.PASS if ok else CheckStatus.FAIL,
                                     required=fmt(need), observed=fmt(have),
                                     message=f"{label} {'match' if ok else 'do not match'}",
                                     spec=_spec_ev(system, key),
                                     sub=_sub_ev(cfg, "phases", "wires", "frequency_hz")))
        # 3. bus rating against the spec line
        if system.required_bus_a is None:
            not_specified.append("Main bus rating")
            checks.append(_unknown("bus_rating", "electrical", "Main bus rating not stated in the spec"))
        elif cfg.bus_rating_a is None:
            checks.append(_unknown("bus_rating", "electrical", "Bus rating not stated in the datasheet",
                                   spec=_spec_ev(system, "bus_rating")))
        else:
            ok = cfg.bus_rating_a >= system.required_bus_a
            checks.append(_check("bus_rating", "electrical", CheckStatus.PASS if ok else CheckStatus.FAIL,
                                 required=f">= {system.required_bus_a:g} A", observed=f"{cfg.bus_rating_a:g} A",
                                 margin=cfg.bus_rating_a - system.required_bus_a,
                                 message="Bus rating meets the spec" if ok else "Bus rating is below the spec",
                                 spec=_spec_ev(system, "bus_rating"), sub=_sub_ev(cfg, "bus_rating_a")))
        # 4. short-circuit rating against the spec line
        if system.required_sccr_ka is not None:
            if cfg.short_circuit_rating_ka is None:
                checks.append(_unknown("short_circuit_rating", "electrical",
                                       "Short-circuit rating not stated in the datasheet",
                                       spec=_spec_ev(system, "short_circuit_rating")))
            else:
                ok = cfg.short_circuit_rating_ka >= system.required_sccr_ka
                checks.append(_check("short_circuit_rating", "electrical",
                                     CheckStatus.PASS if ok else CheckStatus.FAIL,
                                     required=f">= {system.required_sccr_ka:g} kA (spec)",
                                     observed=f"{cfg.short_circuit_rating_ka:g} kA",
                                     margin=cfg.short_circuit_rating_ka - system.required_sccr_ka,
                                     message="Short-circuit rating meets the spec line" if ok else
                                     "Short-circuit rating is below the spec line",
                                     spec=_spec_ev(system, "short_circuit_rating"),
                                     sub=_sub_ev(cfg, "short_circuit_rating_ka")))
        # 5. per scenario: load on the main device, fault current vs withstand and interrupting ratings
        if not system.scenarios:
            not_specified.append("Operating states (load and connected sources)")
            checks.append(_unknown("main_device_continuous_load", "electrical",
                                   "No operating states given: load and fault current cannot be checked"))
        motors = [s for s in system.sources if s.kind == "motors"]
        if motors:
            assumptions.append("Motor fault contribution = stated multiplier x running motor full-load current")
        assumptions.append("Fault contributions added arithmetically; utility source impedance ignored "
                           "(both conservative)")
        for sc in system.scenarios:
            # 5a. continuous load
            total = sc.continuous_load_a + sc.noncontinuous_load_a
            if cfg.main_breaker_a is None or cfg.main_breaker_100pct_rated is None:
                missing = "main device rating" if cfg.main_breaker_a is None else \
                    "whether the main device is listed for 100 % continuous operation"
                checks.append(_unknown("main_device_continuous_load", "electrical",
                                       f"Datasheet does not state the {missing}", scenario=sc.name,
                                       sub=_sub_ev(cfg, "main_breaker_a", "main_breaker_100pct_rated")))
            else:
                duty = total if cfg.main_breaker_100pct_rated else 1.25 * sc.continuous_load_a + sc.noncontinuous_load_a
                ok = duty <= cfg.main_breaker_a
                rule = ("100 %-rated: continuous + non-continuous" if cfg.main_breaker_100pct_rated else
                        "not 100 %-rated: 125 % x continuous + non-continuous (NEC 215.3 / 230.42(A))")
                values[f"main_device_duty_a[{sc.name}]"] = round(duty, 2)
                checks.append(_check(
                    "main_device_continuous_load", "electrical", CheckStatus.PASS if ok else CheckStatus.FAIL,
                    scenario=sc.name, required=f"duty <= {cfg.main_breaker_a:g} A",
                    observed=f"{duty:.1f} A ({rule})", margin=cfg.main_breaker_a - duty,
                    message=("Main device carries this state's load" if ok else
                             f"Main device overloaded in this state: duty {duty:.1f} A exceeds {cfg.main_breaker_a:g} A"
                             + ("" if cfg.main_breaker_100pct_rated else
                                f" (an 80 %-rated device carries at most {0.8 * cfg.main_breaker_a:g} A continuous)")),
                    spec=list(sc.evidence), sub=_sub_ev(cfg, "main_breaker_a", "main_breaker_100pct_rated"),
                    calc=[calc_ev(f"{sc.name}: continuous {sc.continuous_load_a:g} A, non-continuous "
                                  f"{sc.noncontinuous_load_a:g} A -> duty {duty:.1f} A ({rule})")],
                    repair=None if ok else "hundred_percent_main"))
            # 5b. fault current
            fault, parts = available_fault_ka(system, sc)
            if fault is None:
                for key in ("short_circuit_withstand", "interrupting_rating"):
                    checks.append(_unknown(key, "electrical", "Available fault current cannot be computed: "
                                           + "; ".join(parts), scenario=sc.name))
                continue
            values[f"available_fault_ka[{sc.name}]"] = round(fault, 3)
            cev = [calc_ev(f"{sc.name}: " + " + ".join(parts) + f" -> {fault:.2f} kA available")]
            for key, have, label, fields in (
                    ("short_circuit_withstand", cfg.short_circuit_rating_ka, "Short-circuit current rating",
                     ("short_circuit_rating_ka",)),
                    ("interrupting_rating",
                     None if cfg.main_interrupting_ka is None or cfg.feeder_interrupting_ka is None
                     else min(cfg.main_interrupting_ka, cfg.feeder_interrupting_ka),
                     "Lowest breaker interrupting rating", ("main_interrupting_ka", "feeder_interrupting_ka"))):
                if have is None:
                    checks.append(_unknown(key, "electrical", f"{label} not stated in the datasheet",
                                           scenario=sc.name, sub=_sub_ev(cfg, *fields)))
                    continue
                ok = have >= fault
                checks.append(_check(key, "electrical", CheckStatus.PASS if ok else CheckStatus.FAIL,
                                     scenario=sc.name, required=f">= {fault:.2f} kA available",
                                     observed=f"{have:g} kA", margin=have - fault,
                                     message=f"{label} {'covers' if ok else 'is below'} the available fault current",
                                     spec=list(sc.evidence), sub=_sub_ev(cfg, *fields), calc=cev))
        # 6. enclosure
        if system.enclosure_required is None:
            not_specified.append("Enclosure type")
        else:
            ok, why = enclosure_meets(cfg.enclosure, system.enclosure_required)
            st = CheckStatus.UNKNOWN if ok is None else (CheckStatus.PASS if ok else CheckStatus.FAIL)
            checks.append(_check("enclosure", "mechanical", st, required=system.enclosure_required,
                                 observed=cfg.enclosure or "not stated", message=why,
                                 spec=_spec_ev(system, "enclosure"), sub=_sub_ev(cfg, "enclosure")))
        # 7. cable entry
        need = system.cable_entry_required
        if need is None:
            not_specified.append("Cable entry")
        elif not entry:
            checks.append(_unknown("cable_entry", "mechanical", "Cable entry not stated in the datasheet",
                                   spec=_spec_ev(system, "cable_entry")))
        else:
            ok = need == "either" or need in entry
            fixable = "top_entry_pull_section" if (not ok and need == "top" and cfg.pull_section_width_mm) else \
                ("bottom_entry_transition" if not ok and need == "bottom" else None)
            checks.append(_check("cable_entry", "mechanical", CheckStatus.PASS if ok else CheckStatus.FAIL,
                                 required=need, observed="/".join(entry) + repair_note,
                                 message="Cable entry matches the room" if ok else
                                 f"Cables arrive from the {need} but the line-up is {'/'.join(entry)}-entry only"
                                 + (": a top-entry pull section is offered" if fixable == "top_entry_pull_section"
                                    else ""),
                                 spec=_spec_ev(system, "cable_entry"), sub=_sub_ev(cfg, "cable_entry", "pull_section"),
                                 repair=fixable))
        # 8. room: working space depth, length, egress, floor
        self._room_checks(cfg, system, width, weight, repair_note, checks, values, not_specified)
        checks += unsupported_checks(self.unknown_list(), NOTE_UNSUPPORTED)
        return checks, values, assumptions, not_specified

    def _room_checks(self, cfg, system, width, weight, repair_note, checks, values, not_specified) -> None:
        room = system.room
        rev = list(room.evidence)
        dims_sub = _sub_ev(cfg, "width_mm", "depth_mm", "pull_section")
        # working-space depth
        vtg = system.voltage_to_ground_v
        if None in (room.depth_mm, room.working_space_condition, vtg):
            not_specified.append("Room depth, NEC 110.26 condition and voltage to ground")
            checks.append(_unknown("working_space", "mechanical",
                                   "Room depth, NEC 110.26 condition or voltage to ground not given", spec=rev))
        elif cfg.depth_mm is None or cfg.rear_access_required is None:
            checks.append(_unknown("working_space", "mechanical",
                                   "Datasheet does not state the depth or whether rear access is needed", sub=dims_sub))
        else:
            ws = working_space_m(vtg, room.working_space_condition)
            if ws is None:
                checks.append(_unknown("working_space", "mechanical", "Voltage to ground above 600 V: out of scope"))
            else:
                need = cfg.depth_mm + ws * 1000 * (2 if cfg.rear_access_required else 1)
                ok = need <= room.depth_mm
                values["working_space_depth_needed_mm"] = round(need, 1)
                checks.append(_check(
                    "working_space", "mechanical", CheckStatus.PASS if ok else CheckStatus.FAIL,
                    required=f"<= room depth {room.depth_mm:g} mm",
                    observed=f"{need:.0f} mm = {cfg.depth_mm:g} mm gear + {ws * 1000:.0f} mm in front"
                             + (f" + {ws * 1000:.0f} mm behind" if cfg.rear_access_required else ""),
                    margin=room.depth_mm - need,
                    message=(f"NEC Table 110.26(A)(1): {ws:g} m working space at {vtg:g} V to ground, "
                             f"Condition {room.working_space_condition}") + ("" if ok else " - does not fit"),
                    spec=rev, sub=dims_sub,
                    calc=[calc_ev(f"working space {ws:g} m (NEC 110.26(A)(1), {vtg:g} V to ground, Condition "
                                  f"{room.working_space_condition})")]))
        # line-up length along the wall
        if room.length_mm is None:
            checks.append(_unknown("room_length", "mechanical", "Room length not given", spec=rev))
        elif width is None:
            checks.append(_unknown("room_length", "mechanical", "Line-up width not stated in the datasheet",
                                   sub=dims_sub))
        else:
            ok = width <= room.length_mm
            checks.append(_check("room_length", "mechanical", CheckStatus.PASS if ok else CheckStatus.FAIL,
                                 required=f"<= {room.length_mm:g} mm", observed=f"{width:g} mm{repair_note}",
                                 margin=room.length_mm - width,
                                 message="Line-up fits along the wall" if ok else "Line-up is longer than the wall",
                                 spec=rev, sub=dims_sub))
        # egress for large equipment
        rating = cfg.bus_rating_a
        if rating is not None and width is not None and rating >= 1200 and width > 1800:
            if room.entrances is None:
                checks.append(_unknown("egress", "mechanical",
                                       "NEC 110.26(C)(2) needs an entrance at each end; number of entrances not given",
                                       spec=rev))
            else:
                ok = room.entrances >= 2
                checks.append(_check("egress", "mechanical", CheckStatus.PASS if ok else CheckStatus.FAIL,
                                     required=">= 2 entrances (NEC 110.26(C)(2): >= 1200 A, wider than 1.8 m)",
                                     observed=f"{room.entrances}", spec=rev,
                                     message="Two entrances to the working space" if ok else
                                     "Large equipment needs an entrance at each end of the working space"))
        # floor loading
        if room.floor_rating_kpa is None:
            checks.append(_unknown("floor_load", "mechanical", "Floor rating not given", spec=rev))
        elif None in (weight, width, cfg.depth_mm):
            checks.append(_unknown("floor_load", "mechanical", "Weight or footprint not stated in the datasheet",
                                   sub=_sub_ev(cfg, "weight_kg", "width_mm", "depth_mm")))
        else:
            area = (width / 1000) * (cfg.depth_mm / 1000)
            kpa = weight * G / area / 1000
            ok = kpa <= room.floor_rating_kpa
            values["floor_load_kpa"] = round(kpa, 3)
            checks.append(_check("floor_load", "mechanical", CheckStatus.PASS if ok else CheckStatus.FAIL,
                                 required=f"<= {room.floor_rating_kpa:g} kPa", observed=f"{kpa:.2f} kPa{repair_note}",
                                 margin=room.floor_rating_kpa - kpa,
                                 message="Uniform floor load within the rating" if ok else
                                 "Uniform floor load exceeds the floor rating",
                                 spec=rev, sub=_sub_ev(cfg, "weight_kg", "width_mm", "depth_mm", "pull_section"),
                                 calc=[calc_ev(f"{weight:g} kg x {G} / ({width:g} mm x {cfg.depth_mm:g} mm) = "
                                               f"{kpa:.3f} kPa")]))


SWITCHGEAR = LowVoltageSwitchgear()
