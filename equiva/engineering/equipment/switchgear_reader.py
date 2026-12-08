"""Rule-based reader for switchgear specs, datasheets and project data. OWNER: Udityt0989.

Deterministic (regular expressions, no model). Every value it returns sits inside a quote taken from the page it
cites: the value is parsed out of that quote (never from elsewhere) and the quote is checked against the page
(docs.excerpt_on_page) before it is used. A length or weight without a stated unit is not guessed. A field stated twice with different values is a conflict: it is reported
and left empty (UNKNOWN), never resolved. Anything the patterns do not find stays empty (UNKNOWN).
Since reader v2 (after the T2 real-document run, docs/REAL_T2.md), a value is not taken as THE requirement when:
- it is one of several values on the same line ('[480Y/277 V] [208Y/120 V]', 'IP31- IP54'): a conflict;
- it sits in square brackets (an editor's option in a master spec) or next to an 'or' ('480/277 or 208/120',
  'Type 1 or 3R'): an option, reported, left empty;
- it describes metering, instrument transformers, coils or relays rather than the system (phases, wires,
  frequency and voltage only).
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
_N = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
_AMP = r"\s*(?:A|amps?|amperes?)\b"
_KA = rf"{_N}\s*(?P<ku>kA(?:IC)?|k\s*A|kA\s*rms|(?:A|amps?|amperes?)\b)"
_LU = r"(?P<lu>mm|millimet(?:er|re)s?|inch(?:es)?|in\b\.?|\"|ft\b|feet)"
_WU = r"(?P<wu>kg|kgs|kilograms?|lbs?\b\.?|pounds?)"
_PULL = r"pull\s+(?:section|box)|top[- ]entry\s+(?:section|transition)|auxiliary\s+(?:top\s+)?section|transition\s+section"
_WORDNUM = {"single": 1, "one": 1, "two": 2, "three": 3, "four": 4}


def _f(s: str) -> float:
    return float(s.replace(",", ""))


def _ka(m: re.Match, g: int = 1) -> Optional[float]:
    v, u = _f(m.group(g)), (m.group("ku") or "").lower().replace(" ", "")
    if u.startswith("k"):
        return v
    return v / 1000 if v >= 1000 else None          # "65,000 A" -> 65 kA; "65 A" is not a fault rating


def _mm(v: float, unit: Optional[str]) -> Optional[float]:
    u = (unit or "").lower().rstrip(".")
    if u.startswith("mm") or u.startswith("millimet"):
        return v
    if u in ("in", "inch", "inches", '"'):
        return round(v * 25.4, 1)
    if u in ("ft", "feet"):
        return round(v * 304.8, 1)
    return None                                       # no unit stated: never guessed


def _kg(v: float, unit: Optional[str]) -> Optional[float]:
    u = (unit or "").lower().rstrip(".")
    if u.startswith("k"):
        return v
    if u.startswith("lb") or u.startswith("pound"):
        return round(v * 0.45359237, 1)
    return None


def _sides(text: str) -> list[str]:
    t = text.lower()
    return sorted({s for s in ("top", "bottom") if re.search(rf"\b{s}\b", t)})


def _dims(m: re.Match) -> tuple[Optional[float], Optional[float]]:
    unit = m.group("lu")
    return _mm(_f(m.group("w")), unit), _mm(_f(m.group("d")), unit)


# Rule = (field, regex, parse(match, line) -> value or None, exclude regex or None).
# Applied to each line, and to "label line + next line" when a label line carries no value (table layouts).
Rule = tuple[str, str, Callable[[re.Match, str], Any], Optional[str]]
_VOLT_WYE = rf"\b{_N}\s*Y?\s*/\s*{_N}\s*(?:V|volts?|VAC)\b"
_DIM_RX = [rf"\b(?P<w>{_N[1:-1]})\s*(?:mm|in\b|inches|\"|ft)?\s*(?:wide|W)\b\s*[x×X]\s*(?P<d>{_N[1:-1]})\s*{_LU}\s*(?:deep|D)\b",
           rf"\b(?P<w>{_N[1:-1]})\s*(?:wide|W)\s*[x×X]\s*(?P<d>{_N[1:-1]})\s*(?:deep|D)\b[^\d]*?{_LU}",
           rf"\bW\s*[x×X]\s*D(?:\s*[x×X]\s*H)?\s*(?:\({_LU}\))?\s*[:=]?\s*(?P<w>{_N[1:-1]})\s*[x×X]\s*"
           rf"(?P<d>{_N[1:-1]})(?:\s*[x×X]\s*{_N})?\s*(?P<lu2>mm|in\b|inches|\"|ft)?"]
_SYSTEM: list[Rule] = [
    ("nominal_voltage_v", _VOLT_WYE, lambda m, l: _f(m.group(1)), None),
    ("voltage_to_ground_v", _VOLT_WYE, lambda m, l: _f(m.group(2)), None),
    ("phases", r"\b(\d)\s*-?\s*(?:phase|ph|Ø|φ)\b", lambda m, l: int(m.group(1)), None),
    ("phases", r"\b(single|three)[- ]phase\b", lambda m, l: _WORDNUM[m.group(1).lower()], None),
    ("wires", r"\b(\d)\s*-?\s*wire\b|\b(\d)W\b", lambda m, l: int(m.group(1) or m.group(2)), None),
    ("wires", r"\b(two|three|four)[- ]wire\b", lambda m, l: _WORDNUM[m.group(1).lower()], None),
    ("frequency_hz", r"\b(50|60)\s*-?\s*(?:Hz|hertz|cycles?)\b", lambda m, l: float(m.group(1)), None),
    ("bus_rating_a", rf"\b(?:main\s+)?(?:horizontal\s+)?bus(?:bar)?(?:\s+(?:rating|ampacity|current))?\s*[:=|]?\s*"
                     rf"(?:of\s+|shall\s+be\s+(?:rated\s+)?(?:at\s+)?|is\s+(?:rated\s+)?|rated\s+(?:at\s+)?)?{_N}{_AMP}",
     lambda m, l: _f(m.group(1)), r"\bvertical|\bsection\s+bus|\bneutral"),
    ("bus_rating_a", rf"\b{_N}{_AMP}\s+(?:copper\s+|aluminum\s+|aluminium\s+)?(?:main\s+)?(?:horizontal\s+)?bus\b",
     lambda m, l: _f(m.group(1)), r"\bvertical|\bneutral"),
    ("short_circuit_rating_ka", r"\b(?:short[- ]circuit\s+(?:current\s+)?(?:rating|withstand(?:\s+rating)?)|SCCR|"
                                r"bus\s+(?:bracing|withstand)|withstand\s+rating)\s*[:=|]?\s*(?:of\s+|is\s+|not\s+less\s+than"
                                r"\s+|minimum\s+|min\.?\s+|braced\s+(?:for|to)\s+)?" + _KA,
     lambda m, l: _ka(m), r"short[- ]time"),
    ("short_circuit_rating_ka", r"\bbraced\s+(?:for|to)\s+" + _KA, lambda m, l: _ka(m), r"short[- ]time"),
    ("enclosure", r"\b(?:NEMA\s*(?:Type\s*)?|Type\s+)(\d{1,2}[A-Z]?)\b",
     lambda m, l: f"NEMA {m.group(1).upper()}" if re.search(r"enclosure|nema", l, re.I) else None,
     r"\bSPD\b|surge|\bPB\s*\d"),
    ("enclosure", r"\bIP\s?(\d[\dX])\b", lambda m, l: f"IP{m.group(1).upper()}", None),
]
_SPEC_ONLY: list[Rule] = [
    ("cable_entry_required", r"\b(?:cable|conduit|cables|feeder)s?\b.*\b(?:entry|entrance|enter|arrive|access)\b|"
                             r"\b(?:entry|entrance)\b.*\b(?:cable|conduit)s?\b|\b(?:top|bottom)[- ](?:entry|fed|feed)\b",
     lambda m, l: (lambda s: None if not s else "either" if len(s) == 2 else s[0])(_sides(l)), _PULL),
]
_DATASHEET_ONLY: list[Rule] = [
    ("rated_voltage_v", rf"\b(?:rated\s+|max(?:imum)?\s+|rated\s+max(?:imum)?\s+)(?:operating\s+|system\s+)?voltage"
                        rf"(?:\s+rating)?\s*[:=|]?\s*{_N}\s*(?:V|volts?|VAC|Vac)\b", lambda m, l: _f(m.group(1)), None),
    ("rated_voltage_v", rf"\bvoltage\s+(?:rating|class)\s*[:=|]?\s*{_N}\s*(?:V|volts?|VAC|Vac)\b",
     lambda m, l: _f(m.group(1)), None),
    ("rated_voltage_v", rf"\b{_N}\s*(?:V|volts?|VAC|Vac)\s+(?:max(?:imum)?|class)\b", lambda m, l: _f(m.group(1)), None),
    ("main_breaker_a", rf"\bmain\s+(?:circuit\s+)?(?:breaker|device|disconnect|protective\s+device)"
                       rf"(?:\s+(?:rating|frame|size|trip))?\s*(?:[:=|]\s*|is\s+(?:rated\s+)?)?{_N}{_AMP}", lambda m, l: _f(m.group(1)), None),
    ("main_breaker_a", rf"\b{_N}{_AMP}\s+(?:frame\s+)?main\s+(?:circuit\s+)?(?:breaker|device)\b",
     lambda m, l: _f(m.group(1)), None),
    ("main_breaker_100pct_rated", r"\b(100|80)\s*(?:%|percent|pct)\s*(?:-\s*)?(?:rated|continuous|rating)\b|"
                                  r"\bstandard[- ]rated\b|\bnot\s+100\s*(?:%|percent)",
     lambda m, l: (None if not re.search(r"\bmain\b", l, re.I) else
                   False if re.search(r"not\s+100|standard[- ]rated|\b80\s*(?:%|percent|pct)", l, re.I)
                   else True if re.search(r"\b100\s*(?:%|percent|pct)", l, re.I) else None), None),
    ("main_interrupting_ka", r"\bmain\s+(?:circuit\s+)?(?:breaker|device)?\s*(?:interrupting\s+(?:rating|capacity)|"
                             r"AIC|IC\s+rating)\s*[:=|]?\s*(?:is\s+)?" + _KA, lambda m, l: _ka(m), None),
    ("main_interrupting_ka", rf"\bmain\s+(?:circuit\s+)?(?:breaker|device)\b[^;]*?{_N}\s*(?P<ku>kAIC|kA\s+interrupting)",
     lambda m, l: _f(m.group(1)), None),
    ("feeder_interrupting_ka", r"\b(?:feeder|branch|distribution)\s+(?:circuit\s+)?(?:breakers?|devices?)?\s*"
                               r"(?:interrupting\s+(?:rating|capacity)|AIC|IC\s+rating)\s*[:=|]?\s*(?:is\s+)?(?:\(min(?:imum)?\.?\)"
                               r"\s*)?" + _KA, lambda m, l: _ka(m), None),
    ("feeder_interrupting_ka", rf"\b(?:feeder|branch|distribution)\s+(?:circuit\s+)?(?:breakers?|devices?)\b[^;]*?"
                               rf"{_N}\s*(?P<ku>kAIC|kA\s+interrupting)", lambda m, l: _f(m.group(1)), None),
    ("cable_entry", r"\b(?:cable|conduit)s?\s+(?:entry|entrance|access)\b|\b(?:top|bottom)[- ](?:entry|fed|feed)\b|"
                    r"\b(?:incoming|outgoing)\s+cables?\b",
     lambda m, l: _sides(l) or None, _PULL + r"|\boption"),
    ("width_mm", "|".join(f"(?:{r})" for r in _DIM_RX[:1]), lambda m, l: _dims(m)[0], _PULL),
    ("depth_mm", "|".join(f"(?:{r})" for r in _DIM_RX[:1]), lambda m, l: _dims(m)[1], _PULL),
    ("width_mm", _DIM_RX[1], lambda m, l: _dims(m)[0], _PULL),
    ("depth_mm", _DIM_RX[1], lambda m, l: _dims(m)[1], _PULL),
    ("width_mm", _DIM_RX[2], lambda m, l: _mm(_f(m.group("w")), m.group("lu") or m.group("lu2")), _PULL),
    ("depth_mm", _DIM_RX[2], lambda m, l: _mm(_f(m.group("d")), m.group("lu") or m.group("lu2")), _PULL),
    ("width_mm", rf"^\s*(?:overall\s+|total\s+|line-?up\s+|assembly\s+)?width\s*(?:\({_LU}\))?\s*[:=|]?\s*"
                 rf"(?P<v>{_N[1:-1]})\s*(?P<lu2>mm|in\b|inches|\"|ft)?",
     lambda m, l: _mm(_f(m.group("v")), m.group("lu") or m.group("lu2")), _PULL + r"|\bsection\s+width|\bper\s+section"),
    ("depth_mm", rf"^\s*(?:overall\s+|total\s+|assembly\s+)?depth\s*(?:\({_LU}\))?\s*[:=|]?\s*"
                 rf"(?P<v>{_N[1:-1]})\s*(?P<lu2>mm|in\b|inches|\"|ft)?",
     lambda m, l: _mm(_f(m.group("v")), m.group("lu") or m.group("lu2")), _PULL),
    ("weight_kg", rf"\b(?:shipping\s+|approx(?:imate|\.)?\s+|total\s+|installed\s+|net\s+)?weight\s*"
                  rf"(?:\((?:approx\.?|{_WU})\))?\s*[:=|]?\s*(?:is\s+)?(?:approx\.?\s*|~\s*)?(?P<v>{_N[1:-1]})\s*(?P<wu2>kg|kgs|lbs?\b|pounds?)?",
     lambda m, l: _kg(_f(m.group("v")), m.group("wu") or m.group("wu2")), _PULL + r"|\bper\s+section|\bfloor"),
    ("rear_access_required", r"\bno\s+rear\s+access\b|\bfront[- ]access(?:ible)?\s+only\b|\bfront[- ]accessible\b|"
                             r"\bfront[- ]connected\b|\brear\s+access\s+not\s+required\b|\bagainst\s+(?:a|the)\s+wall\b",
     lambda m, l: False, r"\bfront\s+and\s+rear\b|\brear[- ]accessible\b(?!.*\bno\b)"),
    ("rear_access_required", r"(?<!no )\brear\s+access\s+(?:is\s+)?required\b|\bfront\s+and\s+rear\s+access(?:ible)?\b"
                             r"|\brear[- ]accessible\b|\brear\s+access\s+for\b",
     lambda m, l: None if re.search(r"\bno\s+rear|\bnot\s+required|\bnot\s+rear", l, re.I) else True, None),
    ("pull_section_width_mm", rf"(?:{_PULL})\b.*?(?P<v>{_N[1:-1]})\s*{_LU}\s*(?:wide|W\b|width)?",
     lambda m, l: _mm(_f(m.group("v")), m.group("lu")), None),
    ("pull_section_weight_kg", rf"(?:{_PULL})\b.*?(?P<v>{_N[1:-1]})\s*{_WU}",
     lambda m, l: _kg(_f(m.group("v")), m.group("wu")), None),
    ("manufacturer", r"^\s*(?:manufacturer|mfr\.?|make|brand)\s*[:=|]\s*(.+?)\s*$", lambda m, l: m.group(1), None),
    ("model", r"^\s*(?:model|catalog(?:ue)?\s+(?:no\.?|number)|series)\s*[:=|]\s*(.+?)\s*$", lambda m, l: m.group(1),
     None),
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


def _candidates(text: str) -> list[tuple[str, bool, str]]:
    """(text, is_pair, previous line): every line, plus 'label line + next line' when the label line carries no
    number and is short (a table cell split from its value). Pairs are used for a field only if no single line gave
    it. The previous line lets a value that continues an 'or' from the line before be recognised as an option."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    out = [(ln, False, prev) for prev, ln in zip([""] + lines, lines)]
    for a, b in zip(lines, lines[1:]):
        if not re.search(r"\d", a) and len(a) <= 45 and not a.endswith("."):
            out.append((f"{a} {b}", True, ""))
    return out


# System fields describe the supply, not the meter, instrument transformers, coils or relays on it.
_SYSTEM_FIELDS = {"nominal_voltage_v", "voltage_to_ground_v", "phases", "wires", "frequency_hz", "rated_voltage_v"}
_NOT_SYSTEM = (r"\bmeter(?:s|ing)?\b|\bmonitor(?:s|ing)?\b|\binstrument|potential\s+transformer|current\s+transformer|"
               r"\b[PC]Ts?\b|\bcoils?\b|\brelays?\b|\bper\s+phase\b|\bphase\s+total\b|\b\d-phase\s+(?:total|average)\b|"
               r"phase[- ](?:protection|loss|failure|unbalance)|\bsecondary\b|\bcycles?\s+(?:time|past|prior)\b")


def _is_option(cand: str, m: re.Match, prev: str) -> bool:
    """An editor's option or one of several alternatives, not a stated requirement."""
    a, b = cand[:m.start()], cand[m.end():]
    if a.count("[") > a.count("]"):                                    # inside [ ... ]
        return True
    if re.match(r"\s*\]?\s*(?:or|and/or)\b", b, re.I) or re.search(r"\b(?:or|and/or)\s*\[?\s*$", a, re.I):
        return True
    return not a.strip() and bool(re.search(r"\b(?:or|and/or)\s*$", prev, re.I))


def _scan(path: str, rules: list[Rule], source_type: str, title: str,
          provenance: DataProvenance) -> tuple[dict[str, Any], dict[str, EvidenceReference], list[str]]:
    pages = docs.page_texts(path)
    found: dict[str, list[tuple[Any, EvidenceReference, bool]]] = {}
    options: dict[str, list[str]] = {}
    for pno, text in pages:
        for cand, is_pair, prev in _candidates(text):
            for field, rx, parse, exclude in rules:
                if exclude and re.search(exclude, cand, re.IGNORECASE):
                    continue
                if field in _SYSTEM_FIELDS and re.search(_NOT_SYSTEM, cand, re.IGNORECASE):
                    continue
                vals = []
                for m in re.finditer(rx, cand, re.IGNORECASE):
                    try:
                        value = parse(m, cand)
                    except (ValueError, TypeError, IndexError):
                        value = None
                    if value is None:
                        continue
                    if _is_option(cand, m, prev):
                        options.setdefault(field, []).append(f"p{pno}: \"{cand}\"")
                        vals = []
                        break
                    if value not in vals:
                        vals.append(value)
                if not vals:
                    continue
                ok, _ = docs.excerpt_on_page(cand, pages, pno)     # the quote is really on the cited page
                if not ok:
                    continue
                ev = EvidenceReference(source_type=source_type, document_title=title, file_or_url=path, page=pno,
                                       excerpt=cand, extraction_method=ExtractionMethod.DETERMINISTIC,
                                       provenance=provenance)
                for value in vals:                     # several values on one line -> a conflict below
                    found.setdefault(field, []).append((value, ev, is_pair))
    values: dict[str, Any] = {}
    evidence: dict[str, EvidenceReference] = {}
    warnings: list[str] = []
    for field, quotes in options.items():
        if field not in found:
            warnings.append(f"{Path(path).name}: {field} given only as an option or alternative ({'; '.join(quotes)})"
                            " - left UNKNOWN; ask which one applies")
    for field, hits in found.items():
        singles = [h for h in hits if not h[2]]
        hits = singles or hits
        distinct = {json.dumps(v, sort_keys=True) for v, _, _ in hits}
        if len(distinct) > 1:
            quotes = "; ".join(f"p{e.page}: \"{e.excerpt}\"" for _, e, _ in hits)
            warnings.append(f"{Path(path).name}: {field} stated with different values ({quotes}) - left UNKNOWN; "
                            "ask which one applies")
            continue
        values[field], evidence[field] = hits[0][0], hits[0][1]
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


_TITLE = r"\b(?:section\s+26\s?24\s?(?:13|00)|switchboards?\b|low[- ]voltage\s+switchgear|26\s?23\s?00)"


def looks_like_switchgear(spec_path: str) -> bool:
    """Strong signal only, and never when a pump is mentioned. Either the document's heading (the first lines of
    page 1) names switchboards / LV switchgear / section 26 24 13, or it names them anywhere and gives a main bus
    rating. A transformer spec that mentions a 'switchgear interface' does not qualify."""
    pages = docs.page_texts(spec_path)
    low = " ".join(t for _, t in pages).lower()
    if "pump" in low:
        return False
    head = " ".join([ln for ln in (pages[0][1] if pages else "").splitlines() if ln.strip()][:15]).lower()
    if re.search(_TITLE, head):
        return True
    named = re.search(_TITLE, low)
    bus_rules = [r for r in _SYSTEM if r[0] == "bus_rating_a"]
    bus = any(re.search(rx, cand, re.IGNORECASE) and not (ex and re.search(ex, cand, re.IGNORECASE))
              for _, text in pages for cand, _, _ in _candidates(text) for _, rx, _, ex in bus_rules)
    return bool(named and bus)
