"""Rule-based reader for switchgear specs, datasheets and project data. OWNER: Udityt0989.

Deterministic (regular expressions, no model). Every value it returns sits inside a quote taken from the page it
cites, and the quote is checked against that page (docs.excerpt_on_page) and the number against the quote
(docs.value_in_quote) before it is used. A field stated twice with different values is a conflict: it is reported
and left empty (UNKNOWN), never resolved. Anything the patterns do not find stays empty (UNKNOWN).
Extraction mode is reported as RULE_BASED.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Optional

from equiva.agents import docs
from equiva.engineering.equipment.switchgear import (FaultSource, SwitchgearConfiguration, SwitchgearRoom,
                                                     SwitchgearScenario, SwitchgearSystem)
from equiva.schemas import DataProvenance, EvidenceReference, ExtractionMethod, Requirement

MODE = "RULE_BASED"
_F = r"(\d[\d,]*(?:\.\d+)?)"


def _f(s: str) -> float:
    return float(s.replace(",", ""))


# (field, regex, parse(match) -> value). Applied line by line, case-insensitive.
_SYSTEM = [
    ("nominal_voltage_v", rf"\b{_F}\s*Y\s*/\s*{_F}\s*V\b", lambda m: _f(m.group(1))),
    ("voltage_to_ground_v", rf"\b{_F}\s*Y\s*/\s*{_F}\s*V\b", lambda m: _f(m.group(2))),
    ("phases", r"\b(\d)\s*-?\s*(?:phase|ph)\b", lambda m: int(m.group(1))),
    ("wires", r"\b(\d)\s*-?\s*wire\b", lambda m: int(m.group(1))),
    ("frequency_hz", r"\b(50|60)\s*Hz\b", lambda m: float(m.group(1))),
    ("bus_rating_a", rf"\bmain\s+bus(?:\s+rating)?\s*[:=]?\s*{_F}\s*A\b", lambda m: _f(m.group(1))),
    ("short_circuit_rating_ka", rf"\bshort[- ]circuit\s+(?:current\s+)?rating\s*[:=]?\s*{_F}\s*kA\b",
     lambda m: _f(m.group(1))),
    ("enclosure", r"\benclosure\s*[:=]?\s*((?:NEMA|Type)\s*(?:Type\s*)?\d{1,2}[A-Z]?|IP\s?\d[\dX])",
     lambda m: re.sub(r"\s+", " ", m.group(1)).upper().replace("TYPE ", "NEMA ").replace("IP ", "IP")),
]
_SPEC_ONLY = [
    ("cable_entry_required", r"\bcable\s+entry\s*[:=]?\s*(top|bottom)\b(?!\s+or\b)", lambda m: m.group(1).lower()),
    ("cable_entry_required", r"\bcable\s+entry\s*[:=]?\s*(?:top\s+or\s+bottom|bottom\s+or\s+top|either)\b",
     lambda m: "either"),
]
_DATASHEET_ONLY = [
    ("rated_voltage_v", rf"\brated\s+(?:maximum\s+)?voltage\s*[:=]?\s*{_F}\s*V\b", lambda m: _f(m.group(1))),
    ("main_breaker_a", rf"\bmain\s+(?:breaker|device)\s*[:=]\s*{_F}\s*A\b", lambda m: _f(m.group(1))),
    ("main_breaker_100pct_rated", r"\bmain\s+(?:breaker|device)\s*[:=].*?\b(100|80)\s*%\s*rated",
     lambda m: m.group(1) == "100"),
    ("main_interrupting_ka", rf"\bmain\s+(?:breaker\s+)?interrupting\s+rating\s*[:=]?\s*{_F}\s*kA\b",
     lambda m: _f(m.group(1))),
    ("feeder_interrupting_ka", rf"\bfeeder\s+(?:breaker\s+)?interrupting\s+rating\s*[:=]?\s*{_F}\s*kA\b",
     lambda m: _f(m.group(1))),
    ("cable_entry", r"\bcable\s+entry\s*[:=]?\s*(top|bottom)(?:\s+(?:or|and)\s+(top|bottom))?",
     lambda m: sorted({m.group(1).lower(), (m.group(2) or m.group(1)).lower()})),
    ("width_mm", rf"\b{_F}\s*mm\s+wide\s*x\s*{_F}\s*mm\s+deep", lambda m: _f(m.group(1))),
    ("depth_mm", rf"\b{_F}\s*mm\s+wide\s*x\s*{_F}\s*mm\s+deep", lambda m: _f(m.group(2))),
    ("weight_kg", rf"^\s*(?:shipping\s+)?weight\s*[:=]?\s*{_F}\s*kg\b", lambda m: _f(m.group(1))),
    ("rear_access_required", r"\bno\s+rear\s+access\s+required\b", lambda m: False),
    ("rear_access_required", r"(?<!no )\brear\s+access\s+(?:is\s+)?required\b",
     lambda m: True),
    ("pull_section_width_mm", rf"\bpull\s+section\b.*?{_F}\s*mm\s+wide", lambda m: _f(m.group(1))),
    ("pull_section_weight_kg", rf"\bpull\s+section\b.*?{_F}\s*kg\b", lambda m: _f(m.group(1))),
    ("manufacturer", r"^\s*manufacturer\s*:\s*(.+?)\s*$", lambda m: m.group(1)),
    ("model", r"^\s*model\s*:\s*(.+?)\s*$", lambda m: m.group(1)),
]
_UNITS = {"nominal_voltage_v": "V", "voltage_to_ground_v": "V", "bus_rating_a": "A", "rated_voltage_v": "V",
          "short_circuit_rating_ka": "kA", "main_breaker_a": "A", "main_interrupting_ka": "kA",
          "feeder_interrupting_ka": "kA", "width_mm": "mm", "depth_mm": "mm", "weight_kg": "kg",
          "pull_section_width_mm": "mm", "pull_section_weight_kg": "kg", "frequency_hz": "Hz"}
# spec field -> requirement key used by the checks' spec evidence
_REQ_KEY = {"nominal_voltage_v": "nominal_voltage", "voltage_to_ground_v": "nominal_voltage",
            "phases": "system_configuration", "wires": "system_configuration", "frequency_hz": "frequency",
            "bus_rating_a": "bus_rating", "short_circuit_rating_ka": "short_circuit_rating",
            "enclosure": "enclosure", "cable_entry_required": "cable_entry"}


def _scan(path: str, rules: list[tuple[str, str, Callable]], source_type: str, title: str,
          provenance: DataProvenance) -> tuple[dict[str, Any], dict[str, EvidenceReference], list[str]]:
    pages = docs.page_texts(path)
    found: dict[str, list[tuple[Any, EvidenceReference]]] = {}
    for pno, text in pages:
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            for field, rx, parse in rules:
                m = re.search(rx, line, re.IGNORECASE)
                if not m:
                    continue
                value = parse(m)
                ev = EvidenceReference(source_type=source_type, document_title=title, file_or_url=path, page=pno,
                                       excerpt=line, extraction_method=ExtractionMethod.DETERMINISTIC,
                                       provenance=provenance)
                ok, _ = docs.excerpt_on_page(line, pages, pno)
                if ok and (not isinstance(value, (int, float)) or isinstance(value, bool)
                           or docs.value_in_quote(float(value), None, line)):
                    found.setdefault(field, []).append((value, ev))
    values: dict[str, Any] = {}
    evidence: dict[str, EvidenceReference] = {}
    warnings: list[str] = []
    for field, hits in found.items():
        distinct = {json.dumps(v, sort_keys=True) for v, _ in hits}
        if len(distinct) > 1:
            quotes = "; ".join(f"p{e.page}: \"{e.excerpt}\"" for _, e in hits)
            warnings.append(f"{Path(path).name}: {field} stated with different values ({quotes}) - left UNKNOWN; "
                            "ask which one applies")
            continue
        values[field], evidence[field] = hits[0]
    return values, evidence, warnings


def _provenance(path: str) -> DataProvenance:
    text = " ".join(t for _, t in docs.page_texts(path))
    return DataProvenance.SYNTHETIC_DEMO if "SYNTHETIC" in text else DataProvenance.USER_PROVIDED


def read_spec(spec_path: str) -> tuple[dict[str, Any], list[Requirement], list[str]]:
    """-> (system fields, cited requirements, warnings)"""
    prov = _provenance(spec_path)
    values, evidence, warnings = _scan(spec_path, _SYSTEM + _SPEC_ONLY, "document", Path(spec_path).name, prov)
    values = {("required_bus_a" if k == "bus_rating_a" else "required_sccr_ka" if k == "short_circuit_rating_ka"
               else "enclosure_required" if k == "enclosure" else k): v for k, v in values.items()}
    reqs: list[Requirement] = []
    for field, ev in evidence.items():
        key = _REQ_KEY.get(field)
        if key is None:
            continue
        existing = next((r for r in reqs if r.key == key), None)
        if existing:
            if all(e.excerpt != ev.excerpt for e in existing.evidence):
                existing.evidence.append(ev)
            continue
        v = values.get({"bus_rating_a": "required_bus_a", "short_circuit_rating_ka": "required_sccr_ka",
                        "enclosure": "enclosure_required"}.get(field, field))
        reqs.append(Requirement(key=key, label=key.replace("_", " "), value=v if not isinstance(v, bool) else str(v),
                                unit=_UNITS.get(field), original_text=ev.excerpt, evidence=[ev]))
    for r in reqs:
        if r.key == "system_configuration":
            r.value, r.unit = f"{values.get('phases', '?')}-phase {values.get('wires', '?')}-wire", None
    return values, reqs, warnings


def read_datasheet(datasheet_path: str) -> tuple[SwitchgearConfiguration, list[str]]:
    prov = _provenance(datasheet_path)
    rules = [r for r in _SYSTEM if r[0] not in ("nominal_voltage_v", "voltage_to_ground_v")] + _DATASHEET_ONLY
    values, evidence, warnings = _scan(datasheet_path, rules, "datasheet", Path(datasheet_path).name, prov)
    stem = Path(datasheet_path).stem
    ev = dict(evidence)
    if "pull_section_width_mm" in ev:
        ev["pull_section"] = ev["pull_section_width_mm"]
    cfg = SwitchgearConfiguration(
        id="ds_" + re.sub(r"[^A-Za-z0-9]+", "_", stem).strip("_"),
        manufacturer=values.pop("manufacturer", "(not stated in the datasheet)"),
        model=values.pop("model", stem), configuration_code=stem, provenance=prov,
        **{k: v for k, v in values.items() if k in SwitchgearConfiguration.model_fields},
        field_evidence={k: v for k, v in ev.items()})
    return cfg, warnings


class ProjectDataError(ValueError):
    pass


def read_project_data(path: str) -> tuple[list[FaultSource], list[SwitchgearScenario], SwitchgearRoom]:
    """Single-line sources, operating states and the room, from a JSON file (data/demo/swgr1/swgr1_project_data.json
    shows the shape). Each item is cited to the file and to its own "_source" note."""
    try:
        raw = json.loads(docs.resolve(path).read_text(encoding="utf-8-sig"))
    except docs.DocumentAccessDenied as e:
        raise ProjectDataError(f"project_data_path: {e}") from None
    except FileNotFoundError:
        raise ProjectDataError(f"project_data_path: file not found ({path})") from None
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ProjectDataError(f"project_data_path: not valid JSON ({e})") from None
    if not isinstance(raw, dict):
        raise ProjectDataError("switchgear project data must be a JSON object")
    prov = DataProvenance.SYNTHETIC_DEMO if raw.get("_provenance") == "SYNTHETIC_DEMO" else DataProvenance.USER_PROVIDED

    def ev(item: dict, what: str) -> list[EvidenceReference]:
        return [EvidenceReference(source_type="user_input", document_title=Path(path).name, file_or_url=path,
                                  excerpt=item.get("_source") or f"project data: {what}",
                                  extraction_method=ExtractionMethod.MANUAL, provenance=prov)]

    def clean(item: Any, what: str) -> dict:
        if not isinstance(item, dict):
            raise ProjectDataError(f"project data: each {what} must be a JSON object")
        return {k: v for k, v in item.items() if not k.startswith("_")}

    try:
        sources = [FaultSource(**clean(s, "source"), evidence=ev(s, f"source {s.get('name')}"))
                   for s in raw.get("sources", [])]
        scenarios = [SwitchgearScenario(**clean(s, "scenario"), evidence=ev(s, f"scenario {s.get('name')}"))
                     for s in raw.get("scenarios", [])]
        room_raw = raw.get("room") or {}
        room = SwitchgearRoom(**clean(room_raw, "room"), evidence=ev(room_raw, "room")) if room_raw else SwitchgearRoom()
    except (TypeError, ValueError) as e:
        if isinstance(e, ProjectDataError):
            raise
        raise ProjectDataError(f"project data could not be applied: {e}") from None
    return sources, scenarios, room


def build_system(spec_path: str, project_data_path: Optional[str]) -> tuple[SwitchgearSystem, list[str]]:
    values, reqs, warnings = read_spec(spec_path)
    sources, scenarios, room = read_project_data(project_data_path) if project_data_path else ([], [], SwitchgearRoom())
    if not project_data_path:
        warnings.append("no project data: fault sources, operating states and room are UNKNOWN")
    tag = re.search(r"\b(SWGR|SWBD|MSB|LVSB)[- ]?\d+\b", " ".join(t for _, t in docs.page_texts(spec_path)))
    fields = {k: v for k, v in values.items() if k in SwitchgearSystem.model_fields}
    return SwitchgearSystem(tag=tag.group(0) if tag else Path(spec_path).stem, sources=sources, scenarios=scenarios,
                            room=room, requirements=reqs, **fields), warnings


def looks_like_switchgear(spec_path: str) -> bool:
    """Strong signal only: names a switchboard / switchgear as the equipment, gives a main bus rating, and never
    mentions a pump. A transformer spec that mentions a 'switchgear interface' does not qualify."""
    text = " ".join(t for _, t in docs.page_texts(spec_path))
    low = text.lower()
    if "pump" in low:
        return False
    named = re.search(r"\b(?:section\s+26\s+2[34]\s+\d\d|switchboards?\b|low[- ]voltage\s+switchgear)", low)
    bus = re.search(rf"\bmain\s+bus(?:\s+rating)?\s*[:=]?\s*{_F}\s*A\b", text, re.IGNORECASE)
    return bool(named and bus)
