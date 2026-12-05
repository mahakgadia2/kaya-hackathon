"""Engineering substitution dossier (spec §19). OWNER: Mahak. JSON + HTML from persisted records only."""
from __future__ import annotations

from typing import Optional

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlmodel import select

from equiva import db
from equiva.config import REPO_ROOT
from equiva.schemas import EngineeringResult, OriginalEquipment, PumpConfiguration, Requirement
from equiva.workflow import orchestrator as o

BANNER = ("ENGINEERING SCREENING REPORT - requires review by a responsible engineer. Not an approval to purchase, "
          "fabricate or install. All manufacturers, products, vendors, prices and e-mails in this demo are SYNTHETIC.")


def build(case_id: str, candidate_id: Optional[str] = None) -> dict:
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        if case is None:
            raise KeyError(f"unknown case {case_id}")
        project = s.get(db.Project, case.project_id)
        candidate_id = candidate_id or case.selected_candidate_id
        reqs = o.current_requirements(s, case_id)
        cands = o.candidates(s, case_id)
        out_cands = []
        for c in cands:
            res = o.latest_result(s, c.id)
            q = o.current_quote(s, case_id, c.id)
            mod = o.applied_modification(s, case_id, c.id)
            out_cands.append({
                "id": c.id, "label": c.label, "classification": c.classification,
                "configuration": PumpConfiguration.model_validate(c.payload).model_dump(mode="json"),
                "configuration_revision": c.configuration_revision, "history": c.history,
                "submittal": c.extras.get("submittal"), "discovery": c.extras.get("discovery"),
                "engineering": EngineeringResult.model_validate(res.payload).model_dump(mode="json") if res else None,
                "engineering_tool": res.payload.get("_tool") if res else None,
                "quote": q.model_dump(mode="json") if q else None,
                "modification": mod.model_dump(mode="json") if mod else None,
                "commercial": (case.extras.get("commercial") or {}).get("candidates", {}).get(c.id),
            })
        rfqs = s.exec(select(db.RFQ).where(db.RFQ.case_id == case_id)).all()
        msgs = s.exec(select(db.Message).where(db.Message.rfq_id.in_([r.id for r in rfqs]))).all() if rfqs else []
        apprs = o.approvals(s, case_id, include_voided=True)
        pos = s.exec(select(db.PurchaseOrder).where(db.PurchaseOrder.case_id == case_id)).all()
        snap = o.snapshot(s, case_id, candidate_id) if candidate_id else None
    from equiva.services import governance_svc
    gate = governance_svc.check_release(snap).model_dump(mode="json") if snap else None
    from equiva.reports import handoff
    order_handoff = handoff.build(case_id, candidate_id) if candidate_id else None   # L35: what the buyer may order
    return {
        "banner": BANNER,
        "project": {"id": project.id, "name": project.name, "sim_day": project.sim_day},
        "case": {"id": case.id, "tag": case.equipment_tag, "title": case.title, "reason": case.reason,
                 "budget_inr": case.budget_inr, "target_ready_day": case.target_ready_day, "state": case.state,
                 "requirements_revision": case.requirements_revision},
        "original_equipment": OriginalEquipment.model_validate(case.original_equipment).model_dump(mode="json")
        if case.original_equipment else None,
        "requirements": [r.model_dump(mode="json") for r in reqs],
        "scenarios": o.system_model(case).model_dump(mode="json")["scenarios"],
        "selected_candidate_id": candidate_id,
        "candidates": out_cands,
        "leveling": (case.extras.get("commercial") or {}).get("leveling"),
        "ranking": (case.extras.get("commercial") or {}).get("ranking"),
        "communications": [{"rfq_id": m.rfq_id, "direction": m.direction, "subject": m.payload.get("subject"),
                            "sim_day": m.payload.get("sim_day"), "generated_by": m.payload.get("generated_by"),
                            "simulated": m.payload.get("simulated"), "body": m.payload.get("body")}
                           for m in sorted(msgs, key=lambda m: m.created_at)],
        "approvals": [a.model_dump(mode="json") for a in apprs],
        "purchase_orders": [{"id": p.id, "status": p.status, **p.payload} for p in pos],
        "release_gate": gate,
        "order_handoff": order_handoff,
    }


_env = Environment(loader=FileSystemLoader(str(REPO_ROOT / "equiva" / "reports" / "templates")),
                   autoescape=select_autoescape(["html"]))


def render_html(case_id: str, candidate_id: Optional[str] = None) -> str:
    d = build(case_id, candidate_id)
    return _env.get_template("dossier.html").render(d=d)
