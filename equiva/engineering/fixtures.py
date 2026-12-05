"""Load the SYNTHETIC_DEMO catalogue / project into schema models (tests, MCP demo client, Amber stand-in)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from equiva.schemas import (DataProvenance, EvidenceReference, ExtractionMethod, ModificationPlan,
                            ProjectSystemModel, PumpConfiguration, Requirement)

DEMO_DIR = Path(__file__).resolve().parents[2] / "data" / "demo"


def _clean(d: dict) -> dict:
    return {k: v for k, v in d.items() if not k.startswith("_")}


def load_catalogue() -> dict[str, PumpConfiguration]:
    cat = json.loads((DEMO_DIR / "catalogue.json").read_text(encoding="utf-8"))
    out: dict[str, PumpConfiguration] = {}
    for raw in cat["configurations"]:
        c = {k: v for k, v in _clean(raw).items() if k not in ("datasheet", "distributors")}
        ev = EvidenceReference(source_type="catalogue", document_title="Equiva demo catalogue [SYNTHETIC]",
                               file_or_url="data/demo/catalogue.json", excerpt=f"configurations[id={c['id']}]",
                               extraction_method=ExtractionMethod.DETERMINISTIC)
        curves = []
        for i, cv in enumerate(c["curves"]):
            curves.append(dict(cv, id=f"crv_{c['id']}_{cv['kind']}", configuration_id=c["id"],
                               evidence=[ev.model_copy(update={"excerpt": f"configurations[id={c['id']}].curves[{i}]"})]))
        c["curves"] = curves
        c["evidence"] = [ev]
        out[c["id"]] = PumpConfiguration.model_validate(c)
    return out


def load_project() -> dict:
    return json.loads((DEMO_DIR / "project_alpha.json").read_text(encoding="utf-8"))


def load_system(with_requirements: bool = True) -> ProjectSystemModel:
    proj = load_project()
    sm = _clean(proj["system_model"])
    sm["suction"] = _clean(sm["suction"])
    if with_requirements:
        reqs = []
        for r in proj["ground_truth_requirements"]:
            page = r.get("page")
            reqs.append(Requirement(
                key=r["key"], label=r.get("label", ""), value=r.get("value"), unit=r.get("unit"),
                mandatory=r.get("mandatory", True), conflict=r.get("conflict"), ambiguity=r.get("ambiguity"),
                evidence=[EvidenceReference(source_type="document", document_title="Data Centre Alpha pump "
                                            "specification [SYNTHETIC]", file_or_url="data/demo/spec_alpha.pdf",
                                            page=page, extraction_method=ExtractionMethod.FIXTURE,
                                            provenance=DataProvenance.SYNTHETIC_DEMO)]))
        sm["requirements"] = reqs
    return ProjectSystemModel.model_validate(sm)


def demo_spool_plan(candidate_id: str = "cfg_C") -> ModificationPlan:
    m = load_project()["modification_inputs"]["discharge_spool"]
    return ModificationPlan(candidate_id=candidate_id, type_id="discharge_spool", delta_k=m["delta_k"],
                            k_flow_unit=m["k_flow_unit"], cost_inr=m["cost_inr"], extra_days=m["extra_days"],
                            required_approvals=m["required_approvals"],
                            provenance=DataProvenance.ENGINEERING_ASSUMPTION)


def demo_quotes() -> dict[str, "QuoteRevision"]:
    """Initial quote revisions built from the supplier scenarios' `expected_extraction` (what a correct parse
    yields). Received on day delay_days; validity counted from receipt. SYNTHETIC_DEMO."""
    from equiva.schemas import AvailabilityKind, QuoteRevision, ScopeInclusion, ScopeLine
    out: dict[str, QuoteRevision] = {}
    for f in sorted((DEMO_DIR / "supplier_scenarios").glob("*.json")):
        sc = json.loads(f.read_text(encoding="utf-8"))
        x = sc.get("expected_extraction")
        if not x or not sc.get("responses"):
            continue
        day = sc["responses"][0].get("delay_days", 0)
        ev = EvidenceReference(source_type="email", document_title=sc["responses"][0]["subject"],
                               file_or_url=f"data/demo/supplier_scenarios/{f.name}",
                               excerpt="responses[0].body", extraction_method=ExtractionMethod.FIXTURE)
        out[sc["configuration_id"]] = QuoteRevision(
            quote_id=f"quo_{sc['vendor_id']}", rfq_id=f"rfq_{sc['vendor_id']}", vendor_id=sc["vendor_id"],
            candidate_id=sc["configuration_id"], unit_price_inr=x.get("unit_price_inr"), quantity=x.get("quantity"),
            tax_basis=x.get("tax_basis"), freight_inr=x.get("freight_inr"), incoterm=x.get("incoterm"),
            availability=AvailabilityKind(x.get("availability", "UNKNOWN")),
            lead_time_days_min=x.get("lead_time_days_min"), lead_time_days_max=x.get("lead_time_days_max"),
            lead_time_trigger=x.get("lead_time_trigger"),
            validity_until_day=None if x.get("validity_days") is None else day + x["validity_days"],
            payment_terms={"ven_1": "30% advance, balance against delivery", "ven_2": "100% advance",
                           "ven_3": "100% against delivery"}.get(sc["vendor_id"]),
            scope=[ScopeLine(item=k, inclusion=ScopeInclusion(v), evidence=[ev]) for k, v in x.get("scope", {}).items()],
            missing_fields=x.get("missing_fields", []), evidence=[ev])
    return out


# The demo walk (tests/integration/test_demo_21_steps.py) reaches the purchase decision on simulated day 3, and since
# board L27 the app counts readiness from that release day. Callers that should show the app's numbers (the Amber
# stand-in, its console, the MCP demo client) pass this; spec §15's own figures (A d38, C d18) assume day 0.
DEMO_RELEASE_DAY = 3


def demo_activities(candidate_id: str, quote, release_day: Optional[float] = None) -> list:
    """Schedule activities for one demo candidate. release_day=None: PO released on day 0 (spec §15).
    release_day=DEMO_RELEASE_DAY: the same schedule the app computes at the day-3 decision."""
    from equiva.commercial.schedule import candidate_activities
    sched = load_project()["schedule"]
    lo, hi = quote.lead_time_days_min, quote.lead_time_days_max
    mid = None if lo is None and hi is None else ((lo if lo is not None else hi) + (hi if hi is not None else lo)) / 2
    return candidate_activities(mid, sched["infrastructure_ready_day"].get(candidate_id), sched["common"],
                                delivery_min=lo, delivery_max=hi, release_day=release_day)


def demo_clarified_config(candidate_id: str = "cfg_C") -> PumpConfiguration:
    """Configuration revision 2 after the SIMULATED vendor clarification (supplier_scenarios/ven_3): adds the
    tabulated NPSHr curve the vendor supplied. Built from the scenario's expected_extraction (FIXTURE)."""
    from equiva.schemas import PerformanceCurve
    sc = json.loads((DEMO_DIR / "supplier_scenarios" / "ven_3_charlie.json").read_text(encoding="utf-8"))
    p = sc["expected_extraction"]["clarification_npshr_points"]
    base = load_catalogue()[candidate_id]
    ev = EvidenceReference(source_type="email", document_title=sc["responses"][1]["subject"],
                           file_or_url="data/demo/supplier_scenarios/ven_3_charlie.json",
                           excerpt="responses[1].body item 2 (NPSHr table)", extraction_method=ExtractionMethod.FIXTURE)
    npshr = dict(id=f"crv_{candidate_id}_npshr", configuration_id=candidate_id, kind="npshr", q_points=p["q"],
                 y_points=p["npshr_m"], q_min_valid=min(p["q"]), q_max_valid=max(p["q"]), speed_rpm=base.speed_rpm,
                 impeller_mm=base.impeller_mm, evidence=[ev])
    return base.model_copy(update={"revision": base.revision + 1,
                                   "curves": base.curves + [PerformanceCurve.model_validate(npshr)],
                                   "evidence": base.evidence + [ev]})
