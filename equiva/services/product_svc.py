"""Spec, submittal, nameplate, discovery, sourcing and dossier tools (Agents 1, 2, 4 + reports).
OWNER: Mahak. Signatures are the MCP/REST contract.

Stateless tools (extract_requirements, review_submittal, read_nameplate, discover_candidates, discover_vendors)
work on any input. Stateful tools (generate_rfq, process_supplier_reply, generate_technical_clarification,
generate_substitution_dossier) act on a persisted case.
"""
from __future__ import annotations

import time
from typing import Optional

from equiva.agents import catalogue, discovery, nameplate, spec_intel, submittal_review
from equiva.schemas import (EngineeringResult, EvidenceReference, Finding, Requirement, ToolResponse, ToolStatus,
                            VerificationStatus)


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 1)


def _model(meta) -> Optional[str]:
    if isinstance(meta, list):
        meta = meta[0] if meta else None
    return (meta or {}).get("model") if meta else None


def _cost(meta) -> Optional[str]:
    if isinstance(meta, list):
        return "; ".join(m.get("cost_note", "") for m in meta) or None
    return (meta or {}).get("cost_note") if meta else None


def _evidence_score(evs: list[EvidenceReference], has_missing: bool, has_conflict: bool, synthetic: bool) -> float:
    """docs/EVIDENCE_RUBRIC.md, simplified for extraction outputs."""
    if not evs:
        return 0.0
    verified = sum(e.verification_status in (VerificationStatus.CROSS_CHECKED, VerificationStatus.HUMAN_VERIFIED)
                   for e in evs) / len(evs)
    authority = 0.5 if synthetic else 1.0
    completeness = 0.5 if has_missing else 1.0
    extraction = 0.0 if has_conflict else (0.5 + 0.5 * verified)
    return round(0.2 * authority + 0.25 * completeness + 0.15 * extraction + 0.15 * 1.0 + 0.15 * 1.0 + 0.1 * 1.0, 3)


# ---- Agent 1: Specification intelligence ----------------------------------------------------------
def extract_requirements(document_path: str, document_revision: Optional[str] = None) -> ToolResponse:
    """PDF -> result = {"requirements": [Requirement...], "scenarios": [...], "suction": {...},
    "ambiguities": [...], "conflicts": [...]}. Every requirement carries EvidenceReference(page, verbatim excerpt,
    citation verified against the PDF text). Ambiguous units and revision conflicts are flagged, never resolved."""
    t0 = time.perf_counter()
    try:
        out = spec_intel.extract(document_path)
    except Exception as e:  # unreadable file etc.
        return ToolResponse(tool_name="extract_requirements", status=ToolStatus.ERROR, errors=[str(e)],
                            requires_human_review=True, execution_time_ms=_ms(t0))
    reqs: list[Requirement] = out["requirements"]
    evs = [e for r in reqs for e in r.evidence]
    findings = [Finding(severity="warning", message=a, business_message="Specification is ambiguous: " + a)
                for a in out["ambiguities"]]
    findings += [Finding(severity="warning", message=c, business_message="Specification revisions disagree: " + c)
                 for c in out["conflicts"]]
    missing = [k for k in ("duty_flow", "duty_head", "voltage", "frequency") if k not in {r.key for r in reqs}]
    if not out["scenarios"]:
        missing.append("operating scenarios (flow ranges / system resistance)")
    return ToolResponse(
        tool_name="extract_requirements", status=ToolStatus.PARTIAL if (missing or out["ambiguities"] or out["conflicts"]) else ToolStatus.OK,
        result={"requirements": [r.model_dump(mode="json") for r in reqs],
                "scenarios": [s.model_dump(mode="json") for s in out["scenarios"]],
                "suction": out["suction"].model_dump(mode="json"), "ambiguities": out["ambiguities"],
                "conflicts": out["conflicts"], "extraction_mode": out["mode"], "pages": out["pages"]},
        findings=findings, evidence=evs,
        confidence_score=_evidence_score(evs, bool(missing), bool(out["conflicts"]), True),
        assumptions=["Units normalised deterministically (Pint); ambiguous units are not converted",
                     f"Extraction mode: {out['mode']}" + (" (rule-based fallback, no LLM)" if out["mode"] == "FIXTURE" else "")],
        missing_information=missing + out["warnings"], requires_human_review=bool(out["ambiguities"] or out["conflicts"] or missing),
        execution_time_ms=_ms(t0), model_used=_model(out["llm_meta"]), estimated_model_cost=_cost(out["llm_meta"]),
        errors=[f"Untrusted instruction found in document: {i}" for i in out["injection_attempts"]])


def review_submittal(requirements: list[Requirement], datasheet_path: str,
                     configuration_id: Optional[str] = None,
                     declared_deviations: Optional[list[str]] = None) -> ToolResponse:
    """Line-by-line COMPLIES / DEVIATES / MISSING with spec_evidence AND submittal_evidence.
    result = {"lines": [Check...], "summary": {...}, "undeclared_deviations": [...], "config_updates": {...}}"""
    t0 = time.perf_counter()
    out = submittal_review.review(requirements, [p.strip() for p in datasheet_path.split(";") if p.strip()],
                                  configuration_id=configuration_id, declared_deviations=declared_deviations)
    lines = out["lines"]
    evs = [e for l in lines for e in l.submittal_evidence]
    findings = [Finding(severity="blocking" if l.mandatory else "warning", message=l.message,
                        business_message=l.message, evidence=l.spec_evidence + l.submittal_evidence)
                for l in lines if l.compliance and l.compliance.value != "COMPLIES"]
    return ToolResponse(
        tool_name="review_submittal", candidate_id=configuration_id,
        status=ToolStatus.OK if out["summary"].get("DEVIATES", 0) == 0 and out["summary"].get("MISSING", 0) == 0 else ToolStatus.PARTIAL,
        result={"lines": [l.model_dump(mode="json") for l in lines], "summary": out["summary"],
                "undeclared_deviations": out["undeclared_deviations"], "declared_deviations": out["declared_deviations"],
                "config_updates": {k: v for k, v in out["config_updates"].items()}, "extraction_mode": out["mode"]},
        findings=findings, evidence=evs,
        confidence_score=_evidence_score(evs, out["summary"].get("MISSING", 0) > 0, False, True),
        assumptions=["Documentary compliance only; hydraulic adequacy is judged by engineering verification"],
        missing_information=[l.message for l in lines if l.compliance and l.compliance.value == "MISSING"],
        requires_human_review=any(l.requires_human_review for l in lines), execution_time_ms=_ms(t0),
        model_used=_model(out["llm_meta"]), estimated_model_cost=_cost(out["llm_meta"]),
        errors=[f"Untrusted instruction found in document: {i}" for i in out["injection_attempts"]])


def read_nameplate(image_path: str, equipment_tag: Optional[str] = None) -> ToolResponse:
    """Photo -> result = OriginalEquipment (per-field confidence; low confidence -> needs_review)."""
    t0 = time.perf_counter()
    out = nameplate.read(image_path, equipment_tag)
    oe = out["original_equipment"]
    conf = [v for v in oe.field_confidence.values()]
    return ToolResponse(
        tool_name="read_nameplate", status=ToolStatus.NEEDS_HUMAN if oe.needs_review else ToolStatus.OK,
        result={"original_equipment": oe.model_dump(mode="json"), "plausibility_issues": out["plausibility_issues"],
                "mode": out["mode"], "review_threshold": out["review_threshold"]},
        findings=[Finding(severity="warning", message=f"Field '{f}' needs human confirmation",
                          business_message=f"Nameplate field {f} could not be read reliably")
                  for f in oe.needs_review],
        evidence=oe.evidence, confidence_score=round(sum(conf) / len(conf), 3) if conf else 0.0,
        assumptions=["Per-field confidence = model-reported legibility, lowered by deterministic plausibility checks"],
        missing_information=oe.needs_review + out["warnings"], requires_human_review=bool(oe.needs_review),
        execution_time_ms=_ms(t0), model_used=_model(out["llm_meta"]), estimated_model_cost=_cost(out["llm_meta"]))


# ---- Agent 2: Equipment discovery -----------------------------------------------------------------
def discover_candidates(requirements: list[Requirement], catalogue_path: Optional[str] = None) -> ToolResponse:
    """result = {"candidates": [{configuration: PumpConfiguration, match_reasons: [...],
    shortfalls: [...], suppliers: [...]}], "shortlisted": [...]}"""
    t0 = time.perf_counter()
    out = discovery.discover(requirements, catalogue_path)
    return ToolResponse(
        tool_name="discover_candidates", status=ToolStatus.OK, result=out,
        findings=[Finding(severity="info", message=f"{c['configuration_id']}: falls short - " + "; ".join(c["shortfalls"]))
                  for c in out["candidates"] if c["shortfalls"]],
        evidence=[EvidenceReference.model_validate(e) for c in out["candidates"] for e in c["configuration"]["evidence"]],
        confidence_score=0.5,
        assumptions=[out["note"], "Catalogue is a curated synthetic demo catalogue (SYNTHETIC_DEMO)"],
        requires_human_review=False, execution_time_ms=_ms(t0), model_used=None)


# ---- Agent 4: Sourcing ------------------------------------------------------------------------------
# Words that make a public quote relevant, per equipment class (ranking only counts what the cited quote says).
_PUBLIC_TERMS = {
    "centrifugal_pump": ["chilled water", "hvac", "air conditioning", "heating", "cooling", "end suction", "end-suction",
                         "split case", "in-line", "building"],
    "lv_switchgear": ["low voltage", "low-voltage", "switchgear", "switchboard", "data cent", "power distribution"],
}


def public_vendor_candidates(equipment_class: Optional[str] = None) -> list[dict]:
    """Real companies from the committed public-source registry (data/vendors_public.json), ranked deterministically by
    how many of the class's relevance terms their cited quote contains, then by whether the quote was machine-checked,
    then by name. Never adds prices, lead times, availability or a qualification."""
    import json as _json
    from equiva.config import REPO_ROOT
    doc = _json.loads((REPO_ROOT / "data" / "vendors_public.json").read_text(encoding="utf-8"))
    out = []
    for v in doc["vendors"]:
        if equipment_class and v["equipment_class"] != equipment_class:
            continue
        q = v["quote"].lower().replace("‑", "-")
        hits = [t for t in _PUBLIC_TERMS.get(v["equipment_class"], []) if t in q]
        out.append({**v, "matched_terms": hits,
                    "label": "Real company from a public source; not qualified, not contacted. Run prequalify_vendor "
                             "with evidence before any RFQ.",
                    "evidence": {"source_type": "public_web", "file_or_url": v["url"], "excerpt": v["quote"],
                                 "retrieved_on": v.get("retrieved_on"),
                                 "verification": ("quote found on the live page by scripts/check_public_vendors.py"
                                                  if v.get("quote_check") == "script" else
                                                  "quote read through a web-fetch tool; the site refuses scripted downloads")}})
    out.sort(key=lambda v: (-len(v["matched_terms"]), v.get("quote_check") != "script", v["name"].lower()))
    for i, v in enumerate(out, 1):
        v["rank"] = i
    return out


def discover_vendors(configuration_ids: list[str], include_public: bool = False,
                     equipment_class: Optional[str] = None) -> ToolResponse:
    """Suppliers able to supply the given configurations, distinguishing manufacturer / distributor / supplier.
    Never guesses contact details; synthetic vendors are labelled. result = {"vendors": [Vendor...]}.
    Opt-in (include_public=True): also result["public_vendors"], real companies from cited public pages
    (equipment_class 'centrifugal_pump' or 'lv_switchgear'; omitted = both), each with its URL and a verbatim quote,
    ranked by what the quote says. They are discovery leads only: no prices, lead times or qualification."""
    t0 = time.perf_counter()
    vendors = {v.id: v for v in catalogue.load_vendors()}
    out = []
    for cid in configuration_ids:
        try:
            e = catalogue.get_entry(cid)
        except KeyError:
            continue
        for d in e.get("distributors", []):
            if d in vendors:
                out.append({"configuration_id": cid, "manufacturer": e["manufacturer"],
                            "vendor": vendors[d].model_dump(mode="json")})
    result: dict = {"vendors": out}
    assumptions = ["Curated synthetic supplier records; authorisation status as recorded, not independently verified"]
    if include_public:
        result["public_vendors"] = public_vendor_candidates(equipment_class)
        assumptions.append("Public vendors: real companies from data/vendors_public.json (official pages, verbatim quotes, "
                           "retrieved 2026-12-08); ranked by the cited quote only; not qualified and not contacted")
    return ToolResponse(tool_name="discover_vendors", result=result, confidence_score=0.5,
                        assumptions=assumptions,
                        missing_information=[c for c in configuration_ids if not any(v["configuration_id"] == c for v in out)],
                        execution_time_ms=_ms(t0), model_used=None)


def generate_rfq(case_id: str, vendor_id: str, candidate_id: str) -> ToolResponse:
    """Creates an RFQ in DRAFT for a persisted case (needs human approval before sending).
    result = {"rfq_id", "subject", "body", "status"}"""
    from equiva import db
    from equiva.agents.sourcing import rfq as rfqmod
    from equiva.workflow import orchestrator as o
    t0 = time.perf_counter()
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        if not case:
            return ToolResponse(tool_name="generate_rfq", status=ToolStatus.ERROR, errors=[f"unknown case {case_id}"])
        reqs = o.current_requirements(s, case_id)
        sm = o.system_model(case)
    scen = [f"{sc.name}: {sc.q_min:g}-{sc.q_max:g} m3/h" for sc in sm.scenarios]
    r = rfqmod.draft_rfq(case_id, vendor_id, candidate_id, reqs, scen, required_day=case.target_ready_day)
    return ToolResponse(tool_name="generate_rfq", candidate_id=candidate_id,
                        result={"rfq_id": r.id, "status": r.status, **r.payload},
                        assumptions=["Draft only: a human must approve before anything is sent",
                                     "Simulated supplier environment"],
                        requires_human_review=True, execution_time_ms=_ms(t0), model_used=None)


def process_supplier_reply(message_id: str) -> ToolResponse:
    """Parse an inbound message (untrusted) -> QuoteRevision; detects missing fields, contradictions,
    duplicates and injection attempts. Triggers reverification if configuration changed."""
    from equiva import db
    from equiva.workflow import orchestrator as o
    t0 = time.perf_counter()
    with db.session() as s:
        m = s.get(db.Message, message_id)
        rfq = s.get(db.RFQ, m.rfq_id) if m and m.rfq_id else None
    if not rfq:
        return ToolResponse(tool_name="process_supplier_reply", status=ToolStatus.ERROR, errors=[f"unknown message {message_id}"])
    out = o.process_message(rfq.case_id, message_id)
    flags = (out.get("missing_fields") or []) + (out.get("contradictions") or [])
    return ToolResponse(tool_name="process_supplier_reply", status=ToolStatus.PARTIAL if flags else ToolStatus.OK,
                        result=out, missing_information=out.get("missing_fields") or [],
                        findings=[Finding(severity="warning", message=f) for f in flags] +
                                 [Finding(severity="blocking", message=f"Ignored instruction in supplier e-mail: {i}")
                                  for i in out.get("injection_attempts") or []],
                        requires_human_review=bool(flags or out.get("injection_attempts")),
                        execution_time_ms=_ms(t0), model_used=None if out.get("mode") not in ("LIVE", "CACHED") else "see AgentExecutionLog")


def generate_technical_clarification(case_id: str, candidate_id: str,
                                     engineering_result: Optional[EngineeringResult] = None) -> ToolResponse:
    """Targeted questions from FAIL/UNKNOWN checks (e.g. NPSHr missing, orientation deviation). Creates a DRAFT
    clarification for a persisted case; if engineering_result is given and no case exists, returns questions only."""
    from equiva.agents.sourcing import clarification
    from equiva.workflow import orchestrator as o
    t0 = time.perf_counter()
    try:
        r = o.request_clarification(case_id, candidate_id, "mcp-client", "ENGINEER")
        return ToolResponse(tool_name="generate_technical_clarification", candidate_id=candidate_id,
                            result={"rfq_id": r.id, "status": r.status, **r.payload}, requires_human_review=True,
                            assumptions=["Draft only: human approval required before sending"],
                            execution_time_ms=_ms(t0), model_used=r.payload.get("generated_by"))
    except Exception as e:
        if engineering_result is None:
            return ToolResponse(tool_name="generate_technical_clarification", status=ToolStatus.ERROR, errors=[str(e)])
        qs = clarification.questions_for(engineering_result.checks, None)
        return ToolResponse(tool_name="generate_technical_clarification", candidate_id=candidate_id,
                            result={"questions": qs}, requires_human_review=True, execution_time_ms=_ms(t0))


# ---- Reports --------------------------------------------------------------------------------------
def generate_substitution_dossier(case_id: str, candidate_id: str) -> ToolResponse:
    """result = full dossier JSON; HTML available at /api/cases/{case_id}/dossier.html"""
    from equiva.reports import dossier
    t0 = time.perf_counter()
    try:
        d = dossier.build(case_id, candidate_id)
    except Exception as e:
        return ToolResponse(tool_name="generate_substitution_dossier", status=ToolStatus.ERROR, errors=[str(e)])
    return ToolResponse(tool_name="generate_substitution_dossier", candidate_id=candidate_id, result=d,
                        assumptions=[d["banner"]], requires_human_review=True, execution_time_ms=_ms(t0))


# ---- Handoff to the buying agent (board L35) -----------------------------------------------------------
def prepare_order_handoff(case_id: str, candidate_id: Optional[str] = None) -> ToolResponse:
    """What exactly to order, from whom, on what terms, and by when - or why nothing may be ordered yet.

    Call this before placing a purchase order for a substitute. status READY carries the order package (supplier,
    quote revision, exact configuration, PO clauses that lock the configuration, decide-by day, approvals, goods-
    receipt checklist). BLOCKED carries no order lines, only the blocking reasons and which role must act.
    ALREADY_ORDERED means do not order again; CHANGED_AFTER_ORDER means the supplier changed the unit after the order.
    Equiva never places the order itself."""
    from equiva.reports import handoff
    t0 = time.perf_counter()
    try:
        h = handoff.build(case_id, candidate_id)
    except KeyError as e:
        return ToolResponse(tool_name="prepare_order_handoff", status=ToolStatus.ERROR, errors=[str(e)])
    ready = h["status"] in ("READY", "ALREADY_ORDERED")
    findings = [Finding(severity="blocking", message=r) for r in h.get("blocking_reasons", [])]
    findings += [Finding(severity="warning", message=w) for w in ((h.get("deadlines") or {}).get("warnings") or [])]
    return ToolResponse(tool_name="prepare_order_handoff", candidate_id=h.get("candidate_id"),
                        configuration_revision=h.get("configuration_revision"),
                        status=ToolStatus.OK if ready else ToolStatus.NEEDS_HUMAN, result=h, findings=findings,
                        evidence=[EvidenceReference.model_validate(e) for e in h.get("evidence", [])],
                        assumptions=[h["label"]], missing_information=list(h.get("blocking_reasons", [])),
                        requires_human_review=True, execution_time_ms=_ms(t0))


# ---- Document understanding: pump-curve charts ------------------------------------------------------
def digitize_pump_curve(image_path: str, rated_flow: Optional[float] = None, rated_head: Optional[float] = None,
                        shutoff_head: Optional[float] = None) -> ToolResponse:
    """Read a pump performance chart image (PNG/JPG) into a curve table (CSV, curve_table format) with
    deterministic plausibility checks: unambiguous units, readings inside the axes, head falling with flow,
    smoothness, NPSHr rising, and agreement with the datasheet's rated point / shut-off head (chart units).
    result = {"usable", "curve_table_csv", "chart", "checks", "mode"}. Always requires engineer verification."""
    from equiva.agents import curve_digitizer
    t0 = time.perf_counter()
    try:
        out = curve_digitizer.digitize(image_path, rated_flow=rated_flow, rated_head=rated_head,
                                       shutoff_head=shutoff_head)
    except Exception as e:  # unreadable / disallowed path
        return ToolResponse(tool_name="digitize_pump_curve", status=ToolStatus.ERROR, errors=[str(e)],
                            requires_human_review=True, execution_time_ms=_ms(t0))
    checks = out["checks"]
    bad = [c for c in checks if c.status.value != "PASS"]
    return ToolResponse(
        tool_name="digitize_pump_curve",
        status=ToolStatus.OK if out["usable"] and not bad else (ToolStatus.PARTIAL if out["usable"] else ToolStatus.NEEDS_HUMAN),
        result={"usable": out["usable"], "curve_table_csv": out["curve_table_csv"],
                "chart": out["chart"].model_dump(mode="json") if out["chart"] else None,
                "checks": [c.model_dump(mode="json") for c in checks], "mode": out["mode"]},
        findings=[Finding(severity="blocking" if c.mandatory else "warning", message=c.message,
                          business_message=f"Curve reading: {c.message}") for c in bad],
        evidence=[e for c in checks[:1] for e in c.submittal_evidence],
        confidence_score=0.5 if out["usable"] and not bad else (0.3 if out["usable"] else 0.0),
        assumptions=["Values read from an image by a vision model, then checked deterministically",
                     "A digitised curve is not a manufacturer-certified curve: verify before relying on it"],
        missing_information=out["warnings"], requires_human_review=True, execution_time_ms=_ms(t0),
        model_used=(out["llm_meta"] or {}).get("model"), estimated_model_cost=(out["llm_meta"] or {}).get("cost_note"),
        errors=[f"Untrusted instruction found in image: {i}" for i in out.get("injection_attempts") or []])



# ---- Goods receipt ------------------------------------------------------------------------------------
def check_delivered_equipment(approved_configuration: dict, nameplate_fields: dict) -> ToolResponse:
    """Compare the delivered unit's nameplate (fields read from a photo or typed) with the approved configuration
    (PumpConfiguration fields). result = {"result": CONFORMS | NONCONFORMING | INCOMPLETE, "lines": [...]}.
    Deterministic; a field not read is UNKNOWN, never assumed to match."""
    from equiva.agents import receipt
    t0 = time.perf_counter()
    out = receipt.check(approved_configuration or {}, nameplate_fields or {})
    bad = [l for l in out["lines"] if l["status"] == "FAIL"]
    return ToolResponse(
        tool_name="check_delivered_equipment",
        status=ToolStatus.OK if out["result"] == "CONFORMS" else ToolStatus.NEEDS_HUMAN, result=out,
        findings=[Finding(severity="blocking", message=f"{l['field']}: {l['note']}",
                          business_message=f"Delivered unit differs from what was approved: {l['field']} ({l['note']}). "
                                           "Do not install until engineering has reviewed it.") for l in bad],
        missing_information=[f"{l['field']}: {l['note']}" for l in out["lines"] if l["status"] == "UNKNOWN"],
        assumptions=["Tolerances: motor kW ±0.5 %, voltage ±1 %, speed ±3 %, full-load current ±5 %; text fields must match"],
        requires_human_review=out["result"] != "CONFORMS", execution_time_ms=_ms(t0), model_used=None)
