"""Load the SYNTHETIC_DEMO catalogue / project into schema models (tests, MCP demo client, Amber stand-in)."""
from __future__ import annotations

import json
from pathlib import Path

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
