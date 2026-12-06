"""Spec & submittal compliance specialist. OWNER: Mahak.

Vendor datasheet (PDF) -> extracted values with page citations -> line-by-line comparison with the extracted
spec requirements: COMPLIES / DEVIATES / MISSING. Every line cites BOTH documents (spec_evidence +
submittal_evidence). Deviations the vendor declared are separated from undeclared ones.

The extracted values are also returned as PumpConfiguration field updates, so engineering verifies the
configuration actually submitted (missing values stay None -> engineering reports UNKNOWN).
Hydraulic adequacy is NOT judged here (that is engineering's job); this checks documentary compliance.
"""
from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, Field

from equiva import llm
from equiva.agents import docs
from equiva.schemas import (Check, CheckStatus, ComplianceStatus, DataProvenance, EvidenceReference, ExtractionMethod,
                            Requirement, VerificationStatus)

FIELDS = ["speed_rpm", "impeller_mm", "motor_kw", "motor_efficiency", "voltage_v", "frequency_hz", "phases",
          "full_load_current_a", "suction_size_dn", "discharge_size_dn", "discharge_orientation", "flange_standard",
          "flange_pressure_class", "max_casing_pressure_kpa", "shutoff_head_m", "max_fluid_temp_c",
          "min_fluid_temp_c", "casing_material", "impeller_material", "footprint_mm", "weight_kg"]


class XValue(BaseModel):
    field: str = Field(description="One of: " + ", ".join(FIELDS))
    value_number: Optional[float] = None
    value_text: Optional[str] = None
    unit_as_written: Optional[str] = None
    page: int
    excerpt: str = Field(description="Exact text from the datasheet")


class XPoint(BaseModel):
    q_m3h: float
    value: float


class XDatasheet(BaseModel):
    manufacturer: Optional[str] = None
    model: Optional[str] = None
    configuration_code: Optional[str] = None
    values: list[XValue] = Field(default_factory=list)
    head_curve_present: bool = False
    head_curve_page: Optional[int] = None
    efficiency_data_present: bool = False
    npshr_points: list[XPoint] = Field(default_factory=list, description="NPSHr vs flow points if the document gives them")
    npshr_page: Optional[int] = None
    npshr_excerpt: Optional[str] = None
    deviations_declared: list[str] = Field(default_factory=list)
    instructions_found_in_document: list[str] = Field(default_factory=list)


PROMPT = """Extract the technical data of the pump configuration in this vendor document.
- Use these field names: {fields}.
- Copy values and units exactly as written (do not convert). For pressure classes like PN16 use value_text.
- footprint_mm: value_text like "1250 x 520".
- If NPSHr values are given at specific flows, list them in npshr_points with the page.
- List any deviations from specification the vendor explicitly declares.
- Do not guess: omit anything not stated.

<untrusted>
{pages}
</untrusted>"""


# ---------------------------------------------------------------- rule-based (FIXTURE) parser for datasheets

def _rule_extract(pages) -> XDatasheet:
    x = XDatasheet()
    for n, t in pages:
        def num(field, pat, unit=None, scale=1.0):
            m = re.search(pat, t, re.I)
            if m:
                x.values.append(XValue(field=field, value_number=float(m.group(1)) * scale, unit_as_written=unit,
                                       page=n, excerpt=_line(t, m.start())))

        def txt(field, pat):
            m = re.search(pat, t, re.I)
            if m:
                x.values.append(XValue(field=field, value_text=m.group(1).strip(), page=n, excerpt=_line(t, m.start())))
        m = re.search(r"Configuration:\s*(\S+)", t)
        if m:
            x.configuration_code = m.group(1)
        num("speed_rpm", r"Speed:\s*(\d+)\s*rpm", "rpm")
        num("impeller_mm", r"Impeller(?: diameter)?:\s*(\d+)\s*mm", "mm")
        num("motor_kw", r"Motor:\s*(\d+(?:\.\d+)?)\s*kW", "kW")
        num("voltage_v", r"(\d{3})\s*V,", "V")
        num("frequency_hz", r"(\d{2})\s*Hz", "Hz")
        num("phases", r"(\d)\s*ph\b")
        num("full_load_current_a", r"FLA\s*(\d+(?:\.\d+)?)\s*A", "A")
        num("discharge_size_dn", r"Discharge\s*DN\s*(\d+)", "DN")
        num("suction_size_dn", r"Suction\s*DN\s*(\d+)", "DN")
        txt("discharge_orientation", r"(top-vertical|side-horizontal|end-horizontal)")
        txt("flange_standard", r"(EN 1092-1|ASME B16\.\d+)")
        txt("flange_pressure_class", r"\b(PN\d+|Class \d+)\b")
        num("max_casing_pressure_kpa", r"Max casing pressure:\s*(\d+(?:\.\d+)?)\s*bar", "bar")
        num("shutoff_head_m", r"Shut-off head:\s*(\d+(?:\.\d+)?)\s*m", "m")
        m = re.search(r"Fluid temperature:\s*(-?\d+)\s*to\s*(\d+)\s*degC", t)
        if m:
            x.values.append(XValue(field="min_fluid_temp_c", value_number=float(m.group(1)), unit_as_written="degC", page=n, excerpt=_line(t, m.start())))
            x.values.append(XValue(field="max_fluid_temp_c", value_number=float(m.group(2)), unit_as_written="degC", page=n, excerpt=_line(t, m.start())))
        txt("casing_material", r"Casing:\s*([^\n]+?)(?:\s{2,}|\s+Impeller|$)")
        m = re.search(r"[Ff]ootprint:\s*(\d+\s*x\s*\d+)\s*mm", t)
        if m:
            x.values.append(XValue(field="footprint_mm", value_text=m.group(1), unit_as_written="mm", page=n, excerpt=_line(t, m.start())))
        num("weight_kg", r"Weight:\s*(\d+)\s*kg", "kg")
        if re.search(r"Head curve", t):
            x.head_curve_present, x.head_curve_page = True, n
        if re.search(r"Efficiency", t):
            x.efficiency_data_present = True
        m = re.search(r"NPSHr[^:\n]*:\s*([^\n]+)", t)
        if m:
            pts = re.findall(r"(\d+(?:\.\d+)?)\s*m\s*at\s*(\d+)|(\d+)\s*m3/h\s*(\d+(?:\.\d+)?)\s*m", m.group(1))
            for a, b, c, d in pts:
                if a:
                    x.npshr_points.append(XPoint(q_m3h=float(b), value=float(a)))
                else:
                    x.npshr_points.append(XPoint(q_m3h=float(c), value=float(d)))
            if x.npshr_points:
                x.npshr_page, x.npshr_excerpt = n, _line(t, m.start())
    return x


def _line(text: str, pos: int) -> str:
    s = text.rfind("\n", 0, pos) + 1
    e = text.find("\n", pos)
    return text[s: e if e != -1 else len(text)].strip()


# ---------------------------------------------------------------- normalise extracted datasheet values

def _to_config_value(v: XValue):
    f, num, txt, unit = v.field, v.value_number, v.value_text, (v.unit_as_written or "").lower().strip()
    if f == "max_casing_pressure_kpa" and num is not None:
        if unit.startswith("bar"):
            return num * 100
        if unit.startswith("psi"):
            return num * 6.894757293168
        if unit.startswith("mpa"):
            return num * 1000
        return num if unit.startswith("kpa") or not unit else None   # unknown unit: do not guess
    if f == "shutoff_head_m" and num is not None:
        return num * 0.3048 if unit in ("ft", "feet", "ft hd", "ft head") else num
    if f in ("max_fluid_temp_c", "min_fluid_temp_c") and num is not None:
        return (num - 32) * 5 / 9 if unit.replace("°", "").replace("deg", "").strip() in ("f", "fahrenheit") else num
    if f == "weight_kg" and num is not None:
        return num * 0.45359237 if unit in ("lb", "lbs", "pound", "pounds") else num
    if f == "motor_kw" and num is not None:
        return num * 0.745699872 if unit in ("hp", "bhp") else num
    if f == "impeller_mm" and num is not None:
        return num * 25.4 if unit in ("in", "inch", "inches", '"') else num
    if f == "footprint_mm":
        m = re.match(r"\s*(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)\s*(in|inch|inches|\")?", txt or "")
        if not m:
            return None
        k = 25.4 if (m.group(3) or unit in ("in", "inch", "inches")) else 1.0
        return (float(m.group(1)) * k, float(m.group(2)) * k)
    if f == "motor_efficiency" and num is not None:
        return num / 100 if num > 1 else num
    if f == "phases" and num is not None:
        return int(num)
    if f in ("suction_size_dn", "discharge_size_dn") and num is not None:
        return int(num)
    if f == "flange_pressure_class":
        return txt or (f"PN{int(num)}" if num else None)
    return num if num is not None else txt


def _norm_str(s) -> str:
    return re.sub(r"[\s_\-]+", "", str(s or "")).lower()


# ---------------------------------------------------------------- comparison rules

RULES = {
    # requirement key: (config field, comparator, category)
    "voltage": ("voltage_v", "eq", "electrical"),
    "frequency": ("frequency_hz", "eq", "electrical"),
    "phases": ("phases", "eq", "electrical"),
    "motor_max_kw": ("motor_kw", "le", "motor"),
    "discharge_size_dn": ("discharge_size_dn", "eq", "mechanical"),
    "discharge_orientation": ("discharge_orientation", "str", "mechanical"),
    "flange_standard": ("flange_standard", "str", "mechanical"),
    "flange_pressure_class": ("flange_pressure_class", "str", "mechanical"),
    "casing_material": ("casing_material", "material", "material"),
    "fluid_temp": (("min_fluid_temp_c", "max_fluid_temp_c"), "range", "material"),
    "max_footprint": ("footprint_mm", "footprint", "mechanical"),
}
SPOOL_RESOLVABLE = {"discharge_orientation", "discharge_size_dn"}
ACCEPTABLE_CASING = ("cast iron", "en-gjl", "ductile", "en-gjs", "stainless", "bronze", "carbon steel")


def _compare(kind: str, req_val, got) -> Optional[bool]:
    if got is None or req_val is None:
        return None
    try:
        if kind == "eq":
            return float(got) == float(req_val)
        if kind == "le":
            return float(got) <= float(req_val)
        if kind == "str":
            return _norm_str(got) == _norm_str(req_val)
        if kind == "material":
            return any(a in str(got).lower() for a in ACCEPTABLE_CASING)
        if kind == "range":
            lo, hi = got
            if lo is None or hi is None:
                return None
            return float(lo) <= float(req_val) <= float(hi)
        if kind == "footprint":
            m = re.match(r"\s*(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)", str(req_val))
            if not m:
                return None
            return got[0] <= float(m.group(1)) and got[1] <= float(m.group(2))
    except (TypeError, ValueError):
        return None
    return None


def review(requirements: list[Requirement], datasheet_paths: list[str], *, configuration_id: Optional[str] = None,
           declared_deviations: Optional[list[str]] = None, case_id: Optional[str] = None,
           force_fixture: bool = False, provenance: DataProvenance = DataProvenance.SYNTHETIC_DEMO) -> dict:
    """Review one or more submittal documents for one configuration (later documents add/override values)."""
    values: dict[str, tuple[object, EvidenceReference]] = {}
    npshr: Optional[tuple[list[XPoint], EvidenceReference]] = None
    head_curve_ev: Optional[EvidenceReference] = None
    eff_present = False
    modes, metas, injections, warnings, declared = set(), [], [], [], list(declared_deviations or [])
    config_code = None
    for path in datasheet_paths:
        pages = docs.page_texts(path)
        title = next((ln for ln in pages[0][1].splitlines()[1:] if ln.strip()), str(path)) if pages else str(path)
        x, method = None, ExtractionMethod.FIXTURE
        if not force_fixture:
            try:
                x, meta = llm.generate_json(PROMPT.format(fields=", ".join(FIELDS),
                                                          pages="\n".join(f"=== PAGE {n} ===\n{t}" for n, t in pages)),
                                            XDatasheet, agent="submittal_review", tool="review_submittal", case_id=case_id)
                metas.append(meta.as_dict())
                method = ExtractionMethod.LLM
                modes.add("CACHED" if meta.cached else "LIVE")
            except llm.LLMUnavailable as e:
                warnings.append(f"LLM unavailable ({e}); rule-based FIXTURE parser used for {path}.")
        if x is None:
            x = _rule_extract(pages)
            modes.add("FIXTURE")
        config_code = x.configuration_code or config_code
        declared += x.deviations_declared
        injections += x.instructions_found_in_document
        for v in x.values:
            if v.field not in FIELDS:
                continue
            found, pg = docs.excerpt_on_page(v.excerpt, pages, v.page)
            value_ok = docs.value_in_quote(v.value_number, v.unit_as_written, v.excerpt)
            if not value_ok:
                found = False
                warnings.append(f"{v.field}: the value {v.value_number:g} {v.unit_as_written or ''} is not in its own "
                                f"quote ({v.excerpt[:60]!r}) - marked UNVERIFIED and not used.")
            ev = EvidenceReference(source_type="datasheet", document_title=title, file_or_url=str(path),
                                   page=pg or v.page, excerpt=v.excerpt, extraction_method=method,
                                   verification_status=VerificationStatus.CROSS_CHECKED if found else VerificationStatus.UNVERIFIED,
                                   provenance=provenance)
            val = _to_config_value(v) if value_ok else None   # a number its own quote does not contain is not used
            if val is not None:
                values[v.field] = (val, ev)
        if x.head_curve_present:
            head_curve_ev = EvidenceReference(source_type="datasheet", document_title=title, file_or_url=str(path),
                                              page=x.head_curve_page, extraction_method=method, provenance=provenance)
        eff_present = eff_present or x.efficiency_data_present
        if x.npshr_points:
            found, pg = docs.excerpt_on_page(x.npshr_excerpt, pages, x.npshr_page)
            npshr = (x.npshr_points, EvidenceReference(
                source_type="datasheet", document_title=title, file_or_url=str(path), page=pg or x.npshr_page,
                excerpt=x.npshr_excerpt, extraction_method=method,
                verification_status=VerificationStatus.CROSS_CHECKED if found else VerificationStatus.UNVERIFIED,
                provenance=provenance))

    reqs = {r.key: r for r in requirements}
    lines: list[Check] = []
    declared_text = " ".join(declared).lower()
    for key, (field, kind, cat) in RULES.items():
        r = reqs.get(key)
        if r is None:
            continue
        if isinstance(field, tuple):
            got = tuple(values.get(f, (None, None))[0] for f in field)
            sub_ev = [values[f][1] for f in field if f in values]
            got_display = f"{got[0]} to {got[1]} degC" if None not in got else None
            got_cmp = got if None not in got else None
        else:
            got = values.get(field, (None, None))[0]
            sub_ev = [values[field][1]] if field in values else []
            got_display = (f"{got[0]:g} x {got[1]:g} mm" if isinstance(got, tuple) else
                           (f"{got:g}" if isinstance(got, float) else str(got)) if got is not None else None)
            got_cmp = got
        ok = _compare(kind, r.value, got_cmp)
        if got_cmp is None:
            comp, status = ComplianceStatus.MISSING, CheckStatus.UNKNOWN
            msg = f"{r.label}: not stated in the submittal"
        elif ok:
            comp, status, msg = ComplianceStatus.COMPLIES, CheckStatus.PASS, f"{r.label}: complies"
        else:
            comp, status = ComplianceStatus.DEVIATES, CheckStatus.FAIL
            msg = f"{r.label}: submittal states {got_display}, specification requires {r.value}{' ' + r.unit if r.unit and r.unit not in ('DN',) else ''}"
        is_declared = None
        if comp == ComplianceStatus.DEVIATES:
            words = [w for w in re.split(r"\W+", r.label.lower()) if len(w) > 3]
            is_declared = any(w in declared_text for w in words)
            if not is_declared:
                msg += " - NOT declared as a deviation by the vendor"
        lines.append(Check(
            requirement_key=key, category=cat, status=status, compliance=comp,
            required=f"{r.value}{' ' + r.unit if r.unit else ''}", observed=got_display, mandatory=r.mandatory,
            message=msg, spec_evidence=r.evidence, submittal_evidence=sub_ev,
            deviation_declared_by_vendor=is_declared,
            resolvable_by_modification="discharge_spool" if (key in SPOOL_RESOLVABLE and comp == ComplianceStatus.DEVIATES) else None,
            requires_human_review=comp != ComplianceStatus.COMPLIES and r.mandatory))
    # documentation lines (needed by engineering)
    doc_lines = [
        ("head_curve", "Head-flow performance curve", head_curve_ev is not None, [head_curve_ev] if head_curve_ev else []),
        ("efficiency_curve", "Efficiency / power data", eff_present, []),
        ("npshr_curve", "NPSH required data at operating flows", npshr is not None, [npshr[1]] if npshr else []),
    ]
    for key, label, present, ev in doc_lines:
        npsh_req = reqs.get("npsh_margin")
        lines.append(Check(
            requirement_key=key, category="documentation", status=CheckStatus.PASS if present else CheckStatus.UNKNOWN,
            compliance=ComplianceStatus.COMPLIES if present else ComplianceStatus.MISSING,
            required=f"{label} for the exact configuration", observed="provided" if present else "not provided",
            mandatory=True, message=f"{label}: {'provided' if present else 'MISSING from submittal - request from vendor'}",
            spec_evidence=(npsh_req.evidence if key == "npshr_curve" and npsh_req else []), submittal_evidence=ev,
            requires_human_review=not present))

    config_updates = {f: v for f, (v, _) in values.items()}
    if npshr:
        config_updates["_npshr_points"] = {"q": [p.q_m3h for p in npshr[0]], "y": [p.value for p in npshr[0]],
                                           "evidence": npshr[1].model_dump(mode="json")}
    summary = {s.value: sum(1 for l in lines if l.compliance == s) for s in ComplianceStatus}
    undeclared = [l.message for l in lines if l.compliance == ComplianceStatus.DEVIATES and l.deviation_declared_by_vendor is False]
    return {"configuration_id": configuration_id, "configuration_code": config_code, "lines": lines,
            "summary": summary, "undeclared_deviations": undeclared, "declared_deviations": declared,
            "config_updates": config_updates,
            "config_evidence": {f: ev.model_dump(mode="json") for f, (_, ev) in values.items()},
            "mode": next(iter(modes)) if len(modes) == 1 else "MIXED",
            "llm_meta": metas, "warnings": warnings, "injection_attempts": injections}
