"""Deterministic workflow orchestrator. OWNER: Mahak.

Explicit step functions for the spec §6 workflow. Each step loads records from the DB, calls specialist
services/agents, persists structured results, writes audit events and notifications, and moves the case state.
No LLM decides anything here; the LLM only appears inside agents for language tasks.
Governance decisions (approval validity, release gates, change impact) come from equiva.services.governance_svc.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Optional

from sqlmodel import select

from equiva import config, db
from equiva.agents import catalogue, discovery, docs, nameplate, receipt, spec_intel, submittal_review
from equiva.agents.receipt import SNAPSHOT_FIELDS as RECEIPT_FIELDS
from equiva.agents.sourcing import clarification, followups, replies, rfq as rfqmod
from equiva.agents.sourcing.transport import SimulatedEmailTransport
from equiva.schemas import (ApprovalDecision, ApprovalKind, ApprovalRecord, CaseSnapshot, CheckStatus, Classification,
                            DataProvenance, EngineeringResult, EvidenceReference, ExtractionMethod, ModificationPlan,
                            OperatingScenario, OriginalEquipment, PerformanceCurve, ProjectSystemModel,
                            PumpConfiguration, QuoteRevision, Requirement, Role, ScheduleActivity, SuctionConditions,
                            ToolStatus, VerificationStatus, WorkflowState, new_id)
from equiva.services import commercial_svc, engineering_svc, governance_svc

DEMO = config.DEMO_DIR
UPLOADS = config.REPO_ROOT / "uploads"


class WorkflowError(Exception):
    """A step was refused. `reasons` are shown to the user."""

    def __init__(self, message: str, reasons: Optional[list[str]] = None):
        super().__init__(message)
        self.reasons = reasons or [message]


# =============================================================================================== helpers

def _load(model, data: dict):
    return model.model_validate(data) if data else None


def _notify(s, case_id: Optional[str], role: str, message: str) -> None:
    s.add(db.Notification(case_id=case_id, role=role, message=message))


def _log_agent(s, case_id, agent, tool, resp=None, summary: str = "", **detail) -> None:
    s.add(db.AgentExecutionLog(
        case_id=case_id, agent=agent, tool=tool,
        model_used=getattr(resp, "model_used", None), latency_ms=getattr(resp, "execution_time_ms", None),
        status=(resp.status.value if resp is not None and hasattr(resp, "status") else "OK"),
        summary=summary[:500], detail=detail))


_HOP_STATES = (WorkflowState.ENGINEERING_REVIEW, WorkflowState.MANAGER_APPROVAL_PENDING,
               WorkflowState.PROCUREMENT_REVIEW)


def _allowed(frm: WorkflowState, to: WorkflowState) -> bool:
    r = governance_svc.can_transition(frm, to)
    if r.status == ToolStatus.STUB or not isinstance(r.result, dict):
        return True
    return bool(r.result.get("allowed"))


def set_state(s, case: db.ProcurementCase, to: WorkflowState, actor: str = "orchestrator", role: str = "AGENT",
              strict: bool = False) -> bool:
    """Move the case along the governance transition table. A user step may pass through one neutral
    intermediate state (e.g. COMMERCIALLY_APPROVED -> PROCUREMENT_REVIEW -> PO_DRAFTED). Automated (non-strict)
    steps simply leave the state unchanged when the move is not legal (e.g. early screening during SOURCING)."""
    frm = WorkflowState(case.state)
    if frm == to:
        return True
    path = [to] if _allowed(frm, to) else next(([m, to] for m in _HOP_STATES
                                                if m not in (frm, to) and _allowed(frm, m) and _allowed(m, to)), None)
    if path is None:
        if strict:
            raise WorkflowError(f"Case is {frm.value}; it cannot move to {to.value} from here.",
                                [f"{frm.value} -> {to.value} is not a permitted transition"])
        return False
    for st in path:
        db.audit(s, "state_changed", actor=actor, role=role, case_id=case.id, frm=case.state, to=st.value)
        case.state = st.value
    case.updated_at = db.utcnow()
    s.add(case)
    return True


def system_model(case: db.ProcurementCase) -> ProjectSystemModel:
    return ProjectSystemModel.model_validate(case.system_model) if case.system_model.get("scenarios") is not None \
        else ProjectSystemModel(scenarios=[])


def current_requirements(s, case_id: str) -> list[Requirement]:
    rows = s.exec(select(db.RequirementRow).where(db.RequirementRow.case_id == case_id,
                                                  db.RequirementRow.current == True)).all()  # noqa: E712
    return [Requirement.model_validate(r.payload) for r in rows]


def applied_modification(s, case_id: str, candidate_id: str) -> Optional[ModificationPlan]:
    row = s.exec(select(db.ModificationRow).where(db.ModificationRow.case_id == case_id,
                                                  db.ModificationRow.candidate_id == candidate_id,
                                                  db.ModificationRow.applied == True)).first()  # noqa: E712
    return ModificationPlan.model_validate(row.payload) if row else None


def latest_result(s, candidate_id: str, valid_only: bool = True) -> Optional[db.EngineeringResultRow]:
    q = select(db.EngineeringResultRow).where(db.EngineeringResultRow.candidate_id == candidate_id)
    if valid_only:
        q = q.where(db.EngineeringResultRow.valid == True)  # noqa: E712
    rows = s.exec(q).all()
    return max(rows, key=lambda r: r.created_at) if rows else None


def current_quote(s, case_id: str, candidate_id: str) -> Optional[QuoteRevision]:
    row = s.exec(select(db.QuoteRow).where(db.QuoteRow.case_id == case_id, db.QuoteRow.candidate_id == candidate_id,
                                           db.QuoteRow.current == True)).first()  # noqa: E712
    return QuoteRevision.model_validate(row.payload) if row else None


def approvals(s, case_id: str, include_voided: bool = False) -> list[ApprovalRecord]:
    rows = s.exec(select(db.ApprovalRow).where(db.ApprovalRow.case_id == case_id)).all()
    out = [ApprovalRecord.model_validate(r.payload) for r in sorted(rows, key=lambda r: r.created_at)]
    return out if include_voided else [a for a in out if a.decision != ApprovalDecision.VOIDED]


def snapshot(s, case_id: str, candidate_id: Optional[str]) -> CaseSnapshot:
    case = s.get(db.ProcurementCase, case_id)
    proj = s.get(db.Project, case.project_id)
    cand = s.get(db.Candidate, candidate_id) if candidate_id else None
    res = latest_result(s, candidate_id) if candidate_id else None
    po = s.exec(select(db.PurchaseOrder).where(db.PurchaseOrder.case_id == case_id,
                                               db.PurchaseOrder.status == "DRAFT")).first()
    return CaseSnapshot(
        case_id=case_id, state=WorkflowState(case.state), current_day=proj.sim_day, candidate_id=candidate_id,
        configuration=PumpConfiguration.model_validate(cand.payload) if cand else None,
        requirements_revision=case.requirements_revision,
        engineering_result=EngineeringResult.model_validate(res.payload) if res else None,
        modification=applied_modification(s, case_id, candidate_id) if candidate_id else None,
        quote=current_quote(s, case_id, candidate_id) if candidate_id else None,
        approvals=approvals(s, case_id), purchase_order_drafted=po is not None)


# =============================================================================================== seeding

def reset_demo() -> dict:
    """Wipe the DB and load the synthetic Data Centre Alpha project (spec §15). Repeatable."""
    eng = db.get_engine()
    db.SQLModel.metadata.drop_all(eng)
    db.SQLModel.metadata.create_all(eng)
    pa = json.loads((DEMO / "project_alpha.json").read_text(encoding="utf-8"))
    with db.session() as s:
        p = db.Project(id=pa["project"]["id"], name=pa["project"]["name"], description=pa["project"]["description"])
        s.add(p)
        for v in catalogue.load_vendors():
            s.add(db.VendorRow(id=v.id, name=v.name, payload=v.model_dump(mode="json")))
        s.commit()
    return {"project_id": pa["project"]["id"]}


def create_case(project_id: str, equipment_tag: str, title: str, reason: str, budget_inr: Optional[int],
                target_ready_day: Optional[int], actor: str = "demo-manager", role: str = "MANAGER",
                case_id: Optional[str] = None) -> str:
    """Step 1 (manager). Project-level system assumptions for the demo project are attached as
    USER_PROVIDED inputs (suction pipe, fluid properties, schedule, commercial inputs)."""
    pa = json.loads((DEMO / "project_alpha.json").read_text(encoding="utf-8"))
    with db.session() as s:
        case = db.ProcurementCase(id=case_id or new_id("case_"), project_id=project_id, equipment_tag=equipment_tag,
                                  title=title, reason=reason, budget_inr=budget_inr, target_ready_day=target_ready_day,
                                  state=WorkflowState.DRAFT.value)
        if project_id == pa["project"]["id"]:
            sm = pa["system_model"]
            base = ProjectSystemModel(
                scenarios=[], suction=SuctionConditions(
                    suction_pipe_id_mm=sm["suction"].get("suction_pipe_id_mm"),
                    density_kg_m3=sm["suction"].get("density_kg_m3"), p_vapor_kpa=sm["suction"].get("p_vapor_kpa"),
                    evidence=[EvidenceReference(source_type="user_input", document_title="Project system data (demo)",
                                                file_or_url="data/demo/project_alpha.json",
                                                excerpt="system_model.suction (pipe ID, density, vapour pressure)",
                                                extraction_method=ExtractionMethod.MANUAL,
                                                provenance=DataProvenance.USER_PROVIDED)]),
                discharge_pipe_id_mm=sm.get("discharge_pipe_id_mm"))
            case.system_model = base.model_dump(mode="json")
            case.extras = {"commercial_inputs": pa["commercial_inputs"], "schedule": pa["schedule"],
                           "modification_inputs": pa["modification_inputs"],
                           "operating_profile": {x["name"]: x["annual_hours"] for x in sm["scenarios"]
                                                 if x.get("annual_hours")}}
        s.add(case)
        db.audit(s, "case_created", actor=actor, role=role, case_id=case.id, tag=equipment_tag, budget=budget_inr,
                 target_day=target_ready_day)
        _notify(s, case.id, "ENGINEER", f"New procurement case {equipment_tag}: upload specifications.")
        s.commit()
        return case.id


def add_document(case_id: Optional[str], path: str, title: str, kind: str = "spec", revision: str = "A",
                 candidate_id: Optional[str] = None, actor: str = "demo-engineer", role: str = "ENGINEER",
                 provenance: str = "SYNTHETIC_DEMO") -> str:
    p = docs.resolve(path)
    pages = 0
    if p.suffix.lower() == ".pdf":
        pages = len(docs.page_texts(p))
    with db.session() as s:
        existing = s.exec(select(db.Document).where(db.Document.case_id == case_id, db.Document.path == str(path),
                                                    db.Document.candidate_id == candidate_id)).first()
        if existing:
            return existing.id
        d = db.Document(case_id=case_id, title=title, kind=kind, path=str(path).replace("\\", "/"), revision=revision,
                        sha256=docs.sha256(p), pages=pages, provenance=provenance, candidate_id=candidate_id)
        s.add(d)
        db.audit(s, "document_added", actor=actor, role=role, case_id=case_id, document=d.id, title=title, kind=kind)
        s.commit()
        return d.id


def save_upload(case_id: str, filename: str, content: bytes, kind: str, actor: str, role: str) -> str:
    UPLOADS.mkdir(exist_ok=True)
    safe = Path(filename).name.replace(" ", "_")
    dest = UPLOADS / f"{case_id}_{safe}"
    dest.write_bytes(content)
    return add_document(case_id, f"uploads/{dest.name}", safe, kind=kind, actor=actor, role=role,
                        provenance="USER_PROVIDED")


# =============================================================================================== steps 2-3

def run_extraction(case_id: str, document_id: str, force_fixture: bool = False, actor: str = "demo-engineer") -> dict:
    with db.session() as s:
        d = s.get(db.Document, document_id)
        path = d.path
        prov = DataProvenance(d.provenance)
    out = spec_intel.extract(path, case_id=case_id, force_fixture=force_fixture, provenance=prov)
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        rev = case.requirements_revision + 1
        for old in s.exec(select(db.RequirementRow).where(db.RequirementRow.case_id == case_id,
                                                          db.RequirementRow.current == True)).all():  # noqa: E712
            old.current = False
            s.add(old)
        for r in out["requirements"]:
            r.revision = rev
            s.add(db.RequirementRow(id=new_id("reqrow_"), case_id=case_id, key=r.key, revision=rev, current=True,
                                    payload=r.model_dump(mode="json")))
        sm = system_model(case)
        suc = out["suction"]
        merged_suction = sm.suction.model_copy(update={k: v for k, v in suc.model_dump().items()
                                                       if v not in (None, []) and k != "evidence"})
        merged_suction.evidence = sm.suction.evidence + suc.evidence
        profile = case.extras.get("operating_profile", {})   # USER_PROVIDED operating hours per scenario
        for sc in out["scenarios"]:
            if sc.annual_hours is None and sc.name in profile:
                sc.annual_hours = float(profile[sc.name])
        static = next((r for r in out["requirements"] if r.key == "static_pressure"), None)
        sm = sm.model_copy(update={"scenarios": out["scenarios"], "suction": merged_suction,
                                   "requirements": out["requirements"],
                                   "static_pressure_kpa": static.value if static and isinstance(static.value, (int, float)) else sm.static_pressure_kpa})
        case.system_model = sm.model_dump(mode="json")
        case.requirements_revision = rev
        set_state(s, case, WorkflowState.REQUIREMENTS_PENDING)
        _log_agent(s, case_id, "spec_intel", "extract_requirements",
                   summary=f"{len(out['requirements'])} requirements, {len(out['scenarios'])} scenarios, "
                           f"{len(out['ambiguities'])} ambiguities, {len(out['conflicts'])} conflicts ({out['mode']})",
                   mode=out["mode"], llm=out["llm_meta"])
        if out["ambiguities"] or out["conflicts"]:
            _notify(s, case_id, "ENGINEER", f"Requirements need confirmation: {len(out['ambiguities'])} ambiguous, "
                                            f"{len(out['conflicts'])} conflicting.")
        db.audit(s, "requirements_extracted", actor=actor, role="ENGINEER", case_id=case_id, revision=rev,
                 mode=out["mode"])
        s.commit()
    return {**out, "requirements_revision": rev}


def confirm_requirement(case_id: str, key: str, value: Any, unit: Optional[str], note: str,
                        actor: str, role: str) -> Requirement:
    """Engineer resolves an ambiguity/conflict explicitly (recorded, never silent)."""
    if role != Role.ENGINEER.value:
        raise WorkflowError("Only an engineer can confirm requirement values.")
    with db.session() as s:
        row = s.exec(select(db.RequirementRow).where(db.RequirementRow.case_id == case_id,
                                                     db.RequirementRow.key == key,
                                                     db.RequirementRow.current == True)).first()  # noqa: E712
        if not row:
            raise WorkflowError(f"No requirement {key}")
        r = Requirement.model_validate(row.payload)
        r.evidence.append(EvidenceReference(source_type="user_input", document_title=f"Confirmed by {actor}",
                                            excerpt=note, extraction_method=ExtractionMethod.MANUAL,
                                            verification_status=VerificationStatus.HUMAN_VERIFIED,
                                            provenance=DataProvenance.USER_PROVIDED))
        resolved = {"was_ambiguity": r.ambiguity, "was_conflict": r.conflict}
        r = r.model_copy(update={"value": value, "unit": unit, "ambiguity": None, "conflict": None})
        row.payload = r.model_dump(mode="json")
        s.add(row)
        case = s.get(db.ProcurementCase, case_id)
        sm = system_model(case)
        sm.requirements = [r if x.key == key else x for x in sm.requirements]
        if key == "static_pressure" and isinstance(value, (int, float)):
            sm.static_pressure_kpa = float(value)
        case.system_model = sm.model_dump(mode="json")
        s.add(case)
        db.audit(s, "requirement_confirmed", actor=actor, role=role, case_id=case_id, key=key, value=value, unit=unit,
                 note=note, **resolved)
        s.commit()
        return r


def read_nameplate(case_id: str, document_id: str, force_fixture: bool = False) -> dict:
    with db.session() as s:
        d = s.get(db.Document, document_id)
        case = s.get(db.ProcurementCase, case_id)
        path, tag = d.path, case.equipment_tag
    out = nameplate.read(path, tag, case_id=case_id, force_fixture=force_fixture)
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        case.original_equipment = out["original_equipment"].model_dump(mode="json")
        s.add(case)
        _log_agent(s, case_id, "nameplate", "read_nameplate", summary=f"{out['mode']}; review: "
                   f"{out['original_equipment'].needs_review}", llm=out["llm_meta"])
        if out["original_equipment"].needs_review:
            _notify(s, case_id, "ENGINEER", "Nameplate fields need confirmation: "
                    + ", ".join(out["original_equipment"].needs_review))
        s.commit()
    return out


def confirm_nameplate_field(case_id: str, field: str, value: Any, actor: str, role: str) -> OriginalEquipment:
    """Engineer confirms or corrects one nameplate field (-> HUMAN_VERIFIED). Only fields the reader produces."""
    from equiva.agents.nameplate import FIELDS as NAMEPLATE_FIELDS
    if role != Role.ENGINEER.value:
        raise WorkflowError("Only an engineer can confirm nameplate readings.")
    if field not in NAMEPLATE_FIELDS:
        raise WorkflowError(f"'{field}' is not a nameplate field.", [f"allowed: {', '.join(NAMEPLATE_FIELDS)}"])
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        if not case or not case.original_equipment:
            raise WorkflowError("No nameplate has been read for this case yet.")
        oe = OriginalEquipment.model_validate(case.original_equipment)
        oe.fields[field] = value
        oe.field_confidence[field] = 1.0
        oe.needs_review = [f for f in oe.needs_review if f != field]
        oe.evidence.append(EvidenceReference(source_type="user_input", document_title=f"Confirmed by {actor}",
                                             section=field, excerpt=f"{field} = {value}",
                                             extraction_method=ExtractionMethod.MANUAL,
                                             verification_status=VerificationStatus.HUMAN_VERIFIED,
                                             provenance=DataProvenance.USER_PROVIDED))
        case.original_equipment = oe.model_dump(mode="json")
        s.add(case)
        db.audit(s, "nameplate_field_confirmed", actor=actor, role=role, case_id=case_id, field=field, value=value)
        s.commit()
        return oe


# =============================================================================================== step 4

def run_discovery(case_id: str, original_configuration_id: Optional[str] = "cfg_A") -> dict:
    """Candidates from the catalogue. The originally specified configuration (late) is kept as the baseline."""
    with db.session() as s:
        reqs = current_requirements(s, case_id)
    out = discovery.discover(reqs)
    labels = {"cfg_A": "A", "cfg_B": "B", "cfg_C": "C", "cfg_D": "D"}
    with db.session() as s:
        existing = {c.configuration_id for c in s.exec(select(db.Candidate).where(db.Candidate.case_id == case_id)).all()}
        for item in out["candidates"]:
            if item["configuration_id"] in existing:
                continue
            entry = catalogue.get_entry(item["configuration_id"])
            cfg = catalogue.to_configuration(entry)
            is_orig = item["configuration_id"] == original_configuration_id
            lab = labels.get(item["configuration_id"], item["configuration_id"])
            cand = db.Candidate(id=f"{case_id}_{item['configuration_id']}", case_id=case_id,
                                configuration_id=cfg.id, configuration_revision=cfg.revision,
                                label=f"{lab} (originally specified)" if is_orig else lab, is_original=is_orig,
                                payload=cfg.model_dump(mode="json"),
                                extras={"discovery": {k: item[k] for k in ("match_reasons", "shortfalls", "shortlisted")},
                                        "suppliers": item["suppliers"], "datasheets": [entry.get("datasheet")] if entry.get("datasheet") else []})
            s.add(cand)
            for ds in cand.extras["datasheets"]:
                s.add(db.Document(case_id=case_id, title=Path(ds).name, kind="datasheet", path=f"data/demo/{ds}",
                                  revision="1", sha256=docs.sha256(f"data/demo/{ds}"),
                                  pages=len(docs.page_texts(f"data/demo/{ds}")), candidate_id=cand.id))
        case = s.get(db.ProcurementCase, case_id)
        set_state(s, case, WorkflowState.SOURCING)
        _log_agent(s, case_id, "discovery", "discover_candidates",
                   summary=f"{len(out['candidates'])} configurations screened, {len(out['shortlisted'])} shortlisted")
        s.commit()
    return out


def candidates(s, case_id: str) -> list[db.Candidate]:
    return s.exec(select(db.Candidate).where(db.Candidate.case_id == case_id)).all()


# =============================================================================================== submittal review

def review_submittals(case_id: str, candidate_id: Optional[str] = None, force_fixture: bool = False) -> dict:
    results = {}
    with db.session() as s:
        reqs = current_requirements(s, case_id)
        targets = [c for c in candidates(s, case_id) if (candidate_id is None or c.id == candidate_id)]
        jobs = []
        for c in targets:
            ds = s.exec(select(db.Document).where(db.Document.candidate_id == c.id,
                                                  db.Document.kind.in_(["datasheet", "drawing", "quote_attachment"]))).all()
            q = current_quote(s, case_id, c.id)
            declared = list(q.technical_exceptions) if q else []
            jobs.append((c.id, c.configuration_id, [d.path for d in sorted(ds, key=lambda d: d.created_at)], declared))
    for cid, cfg_id, paths, declared in jobs:
        if not paths:
            continue
        out = submittal_review.review(reqs, paths, configuration_id=cfg_id, declared_deviations=declared,
                                      case_id=case_id, force_fixture=force_fixture)
        _apply_submittal(case_id, cid, out)
        results[cid] = out
    return results


def _apply_submittal(case_id: str, candidate_id: str, out: dict, bump_revision: bool = False,
                     reason: str = "") -> bool:
    """Store the submittal review and push datasheet values into the configuration. Returns True if the
    configuration changed (then the caller re-verifies)."""
    with db.session() as s:
        c = s.get(db.Candidate, candidate_id)
        cfg = PumpConfiguration.model_validate(c.payload)
        updates = dict(out["config_updates"])
        npshr = updates.pop("_npshr_points", None)
        changed = {}
        for k, v in updates.items():
            if hasattr(cfg, k) and v is not None and getattr(cfg, k) != v:
                changed[k] = [getattr(cfg, k), v]
        new = cfg.model_copy(update={k: v for k, v in updates.items() if hasattr(cfg, k) and v is not None})
        if npshr and not any(cv.kind == "npshr" for cv in cfg.curves):
            ev = EvidenceReference.model_validate(npshr["evidence"])
            new.curves = list(new.curves) + [PerformanceCurve(
                configuration_id=cfg.id, kind="npshr", q_points=npshr["q"], y_points=npshr["y"],
                q_min_valid=min(npshr["q"]), q_max_valid=max(npshr["q"]), speed_rpm=cfg.speed_rpm,
                impeller_mm=cfg.impeller_mm, frequency_hz=cfg.frequency_hz, evidence=[ev])]
            changed["npshr_curve"] = [None, f"{len(npshr['q'])} points"]
        for f, evd in out.get("config_evidence", {}).items():
            new.evidence.append(EvidenceReference.model_validate(evd))
        if changed and bump_revision:
            c.history = list(c.history) + [{"revision": cfg.revision, "configuration": c.payload, "reason": reason}]
            new.revision = cfg.revision + 1
            c.configuration_revision = new.revision
        c.payload = new.model_dump(mode="json")
        c.extras = {**c.extras, "submittal": {
            "lines": [l.model_dump(mode="json") for l in out["lines"]], "summary": out["summary"],
            "undeclared_deviations": out["undeclared_deviations"], "declared_deviations": out["declared_deviations"],
            "mode": out["mode"], "warnings": out["warnings"]}}
        s.add(c)
        _log_agent(s, case_id, "submittal_review", "review_submittal",
                   summary=f"{c.label}: {out['summary']} ({out['mode']})")
        if out["undeclared_deviations"]:
            _notify(s, case_id, "ENGINEER", f"Candidate {c.label}: undeclared deviation(s) in the submittal.")
        s.commit()
        return bool(changed)


# =============================================================================================== step 7 engineering

def verify_candidates(case_id: str, candidate_id: Optional[str] = None, reason: str = "verification") -> dict:
    out = {}
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        sm = system_model(case)
        cands = [c for c in candidates(s, case_id) if candidate_id is None or c.id == candidate_id]
        jobs = [(c.id, PumpConfiguration.model_validate(c.payload), applied_modification(s, case_id, c.id))
                for c in cands]
        rev = case.requirements_revision
    for cid, cfg, mod in jobs:
        resp = engineering_svc.verify_candidate(cfg, sm, mod)
        out[cid] = resp
        with db.session() as s:
            if resp.status in (ToolStatus.STUB, ToolStatus.ERROR) or resp.result is None:
                _log_agent(s, case_id, "engineering", "verify_candidate", resp, summary=f"{cid}: {resp.errors}")
                s.commit()
                continue
            er = EngineeringResult.model_validate(resp.result)
            er.requirements_revision = rev
            er.candidate_id = cid     # results belong to the case candidate (governance pins on this id)
            for old in s.exec(select(db.EngineeringResultRow).where(db.EngineeringResultRow.candidate_id == cid,
                                                                    db.EngineeringResultRow.valid == True)).all():  # noqa: E712
                old.valid = False
                old.invalidated_reason = f"superseded by new {reason}"
                s.add(old)
            row = db.EngineeringResultRow(case_id=case_id, candidate_id=cid, configuration_revision=cfg.revision,
                                          requirements_revision=rev, modification_id=mod.id if mod else None,
                                          payload={**er.model_dump(mode="json"),
                                                   "_tool": resp.model_dump(mode="json", exclude={"result"})})
            s.add(row)
            c = s.get(db.Candidate, cid)
            c.classification = er.classification.value
            s.add(c)
            _log_agent(s, case_id, "engineering", "verify_candidate", resp,
                       summary=f"{c.label}: {er.classification.value}" + (" (with modification)" if mod else ""))
            s.commit()
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        if WorkflowState(case.state) in (WorkflowState.QUOTATIONS_RECEIVED, WorkflowState.RETURNED_FOR_REVISION,
                                         WorkflowState.TECHNICAL_CLARIFICATION_REQUIRED):
            set_state(s, case, WorkflowState.ENGINEERING_REVIEW)
        s.commit()
    return out


def simulate_modification(case_id: str, candidate_id: str, type_id: str = "discharge_spool",
                          delta_k: Optional[float] = None, geometry: Optional[dict] = None):
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        c = s.get(db.Candidate, candidate_id)
        sm, cfg = system_model(case), PumpConfiguration.model_validate(c.payload)
        mi = case.extras.get("modification_inputs", {}).get(type_id, {})
    plan = ModificationPlan(candidate_id=candidate_id, type_id=type_id,
                            delta_k=delta_k if delta_k is not None else (None if geometry else mi.get("delta_k")),
                            k_flow_unit=mi.get("k_flow_unit", "m3/h"), geometry=geometry,
                            cost_inr=mi.get("cost_inr"), extra_days=mi.get("extra_days"),
                            required_approvals=mi.get("required_approvals", []),
                            evidence=[EvidenceReference(source_type="assumption", document_title="Project modification inputs",
                                                        file_or_url="data/demo/project_alpha.json",
                                                        excerpt=mi.get("geometry_note", ""),
                                                        extraction_method=ExtractionMethod.MANUAL,
                                                        provenance=DataProvenance.ENGINEERING_ASSUMPTION)])
    resp = engineering_svc.evaluate_modification(cfg, sm, plan)
    with db.session() as s:
        _log_agent(s, case_id, "engineering", "evaluate_modification", resp,
                   summary=f"simulate {type_id} on {candidate_id}: {resp.status.value}")
        s.commit()
    return plan, resp


def apply_modification(case_id: str, candidate_id: str, actor: str, role: str, type_id: str = "discharge_spool",
                       delta_k: Optional[float] = None, geometry: Optional[dict] = None) -> dict:
    if role != Role.ENGINEER.value:
        raise WorkflowError("Only an engineer can apply a modification to a candidate.")
    plan, resp = simulate_modification(case_id, candidate_id, type_id, delta_k, geometry)
    if resp.status in (ToolStatus.ERROR, ToolStatus.NEEDS_HUMAN, ToolStatus.STUB):
        raise WorkflowError("Modification cannot be applied", resp.errors or [f.message for f in resp.findings])
    plan = ModificationPlan.model_validate(resp.result["modification"])
    with db.session() as s:
        for old in s.exec(select(db.ModificationRow).where(db.ModificationRow.candidate_id == candidate_id,
                                                           db.ModificationRow.applied == True)).all():  # noqa: E712
            old.applied = False
            s.add(old)
        n = len(s.exec(select(db.ModificationRow).where(db.ModificationRow.candidate_id == candidate_id)).all())
        plan.revision = n + 1
        s.add(db.ModificationRow(id=plan.id, case_id=case_id, candidate_id=candidate_id, type_id=type_id,
                                 revision=plan.revision, applied=True, payload=plan.model_dump(mode="json")))
        db.audit(s, "modification_applied", actor=actor, role=role, case_id=case_id, candidate_id=candidate_id,
                 type_id=type_id, delta_k=plan.delta_k, new_failures=resp.result.get("new_failures"))
        s.commit()
    verify_candidates(case_id, candidate_id, reason="modification applied")
    return {"plan": plan, "evaluation": resp}


# =============================================================================================== steps 5-6, 9-10 sourcing

def draft_rfqs(case_id: str) -> list[str]:
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        reqs = current_requirements(s, case_id)
        sm = system_model(case)
        cands = candidates(s, case_id)
        target = case.target_ready_day
    scen = [f"{sc.name}: {sc.q_min:g}-{sc.q_max:g} m3/h with system H = {sc.h_static_m:g} + {sc.k_system:g}·Q² (Q in {sc.k_flow_unit})"
            for sc in sm.scenarios]
    ids = []
    for c in cands:
        if not c.extras.get("discovery", {}).get("shortlisted") and not c.is_original:
            continue
        for sup in c.extras.get("suppliers", []):
            r = rfqmod.draft_rfq(case_id, sup["id"], c.id, reqs, scen, required_day=target)
            ids.append(r.id)
    with db.session() as s:
        _notify(s, case_id, "PROCUREMENT", f"{len(ids)} RFQ draft(s) awaiting approval before sending.")
        _log_agent(s, case_id, "sourcing", "generate_rfq", summary=f"{len(ids)} RFQs drafted")
        s.commit()
    return ids


def approve_and_send(case_id: str, rfq_id: str, actor: str, role: str) -> db.RFQ:
    if role not in (Role.PROCUREMENT.value, Role.ENGINEER.value):
        raise WorkflowError("Only procurement (or the engineer, for technical clarifications) can approve outbound "
                            "supplier messages.")
    rfqmod.approve(rfq_id, actor, role)
    with db.session() as s:
        day = s.get(db.Project, s.get(db.ProcurementCase, case_id).project_id).sim_day
    return rfqmod.send(rfq_id, day)


def advance_clock(case_id: str, days: int = 1, auto_process: bool = True, force_fixture: bool = False) -> dict:
    with db.session() as s:
        pid = s.get(db.ProcurementCase, case_id).project_id
    out = followups.advance(pid, days, case_id=case_id)
    processed = []
    if auto_process:
        for mid in out["delivered"]:
            processed.append(process_message(case_id, mid, force_fixture=force_fixture))
    out["processed"] = processed
    return out


def process_message(case_id: str, message_id: str, force_fixture: bool = False) -> dict:
    res = replies.process(message_id, case_id=case_id, force_fixture=force_fixture)
    if res["status"] != "OK":
        return _jsonable(res)
    with db.session() as s:
        m = s.get(db.Message, message_id)
        rfq = s.get(db.RFQ, m.rfq_id)
        cand = s.get(db.Candidate, rfq.candidate_id)
        label = cand.label
        cand_id = cand.id
    summary = {"message_id": message_id, "candidate": label, "trigger": res["trigger"], "mode": res["mode"],
               "missing_fields": res["missing_fields"], "contradictions": res["contradictions"],
               "injection_attempts": res["injection_attempts"], "warnings": res["warnings"]}
    with db.session() as s:
        if res["injection_attempts"]:
            _notify(s, case_id, "PROCUREMENT", f"{label}: supplier message contained instructions to automated "
                                               "systems - ignored and flagged.")
        if res["missing_fields"] or res["contradictions"]:
            _notify(s, case_id, "PROCUREMENT", f"{label}: quote incomplete/contradictory - "
                    + "; ".join(res["missing_fields"] + res["contradictions"]))
        _log_agent(s, case_id, "sourcing", "process_supplier_reply", summary=f"{label}: {res['trigger']} ({res['mode']})",
                   injection=res["injection_attempts"], llm=res.get("llm_meta"))
        s.commit()

    if res["trigger"] == "clarification":
        # attachments (e.g. certified GA rev 2) become submittal documents; re-review -> new config revision
        for a in res["attachments"]:
            add_document(case_id, a, Path(a).name, kind="drawing", revision="2", candidate_id=cand_id,
                         actor="sourcing-agent", role="AGENT")
        with db.session() as s:
            reqs = current_requirements(s, case_id)
            paths = [d.path for d in sorted(s.exec(select(db.Document).where(db.Document.candidate_id == cand_id)).all(),
                                            key=lambda d: d.created_at)]
        cd = res["clarification_data"] or {}
        declared = cd.get("declared_deviations", [])
        out = submittal_review.review(reqs, paths, configuration_id=cand_id, declared_deviations=declared,
                                      case_id=case_id, force_fixture=force_fixture)
        if not out["config_updates"].get("_npshr_points") and cd.get("npshr_points"):
            pts = cd["npshr_points"]
            out["config_updates"]["_npshr_points"] = {"q": [p["q_m3h"] for p in pts], "y": [p["value"] for p in pts],
                                                      "evidence": cd["evidence"]}
        changed = _apply_submittal(case_id, cand_id, out, bump_revision=True, reason=f"supplier clarification {message_id}")
        summary["configuration_updated"] = changed
        if changed:
            _invalidate_and_reverify(case_id, cand_id, f"new supplier evidence ({message_id})")
        summary["factory_alternative"] = cd.get("factory_alternative")
    elif res.get("config_change"):
        cc = res["config_change"]
        with db.session() as s:
            c = s.get(db.Candidate, cand_id)
            old = PumpConfiguration.model_validate(c.payload)
            new = old.model_copy(update={**cc["updates"], "revision": old.revision + 1})
            c.history = list(c.history) + [{"revision": old.revision, "configuration": c.payload,
                                            "reason": f"supplier change {message_id}"}]
            c.payload = new.model_dump(mode="json")
            c.configuration_revision = new.revision
            s.add(c)
            s.commit()
        impact = governance_svc.diff_configuration(old, new)
        summary["config_change"] = cc
        summary["impact"] = _apply_change_impact(case_id, cand_id, impact, f"supplier changed configuration "
                                                 f"{cc['from']} -> {cc['to']}")
        _invalidate_and_reverify(case_id, cand_id, f"configuration revision {new.revision}")
    else:
        with db.session() as s:
            case = s.get(db.ProcurementCase, case_id)
            moved = WorkflowState(case.state) == WorkflowState.SOURCING and set_state(s, case, WorkflowState.QUOTATIONS_RECEIVED)
            s.commit()
        if moved:   # step 7 follows step 6: verify the quoted configurations
            verify_candidates(case_id, reason="quotations received")
        if res.get("quote_changes"):
            summary["quote_changes"] = res["quote_changes"]
    # Living case: once cost/readiness has been computed, any new supplier information refreshes it, so nobody
    # decides on stale numbers (e.g. a motor swap that pushes the installed cost over budget).
    with db.session() as s:
        had_commercial = bool(s.get(db.ProcurementCase, case_id).extras.get("commercial"))
    if had_commercial and (res.get("quote") is not None or summary.get("config_change")
                           or summary.get("configuration_updated")):
        cm = run_commercial(case_id)
        c = (cm.get("candidates") or {}).get(cand_id) or {}
        ic = ((c.get("installed_cost") or {}).get("result") or {})
        summary["commercial_refreshed"] = {"installed_total_inr": ic.get("installed_total_inr")}
        with db.session() as s:
            case = s.get(db.ProcurementCase, case_id)
            tot = ic.get("installed_total_inr")
            if tot is not None and case.budget_inr is not None and tot > case.budget_inr:
                for rl in ("MANAGER", "PROCUREMENT"):
                    _notify(s, case_id, rl, f"{label}: installed cost now INR {tot:,} after the supplier's change - "
                                            f"over the INR {case.budget_inr:,} budget.")
                s.commit()
    return _jsonable(summary)


def _invalidate_and_reverify(case_id: str, candidate_id: str, reason: str) -> None:
    with db.session() as s:
        for row in s.exec(select(db.EngineeringResultRow).where(db.EngineeringResultRow.candidate_id == candidate_id,
                                                                db.EngineeringResultRow.valid == True)).all():  # noqa: E712
            row.valid = False
            row.invalidated_reason = reason
            s.add(row)
        db.audit(s, "engineering_results_invalidated", case_id=case_id, candidate_id=candidate_id, reason=reason)
        _notify(s, case_id, "ENGINEER", f"Results for {s.get(db.Candidate, candidate_id).label} invalidated ({reason}); "
                                        "re-verified automatically.")
        s.commit()
    verify_candidates(case_id, candidate_id, reason=reason)


def _apply_change_impact(case_id: str, candidate_id: str, impact_resp, reason: str) -> dict:
    """Void approvals and reopen the case per governance. If governance is not available (STUB), be
    conservative: void every approval for this candidate and reopen engineering review."""
    if impact_resp.status == ToolStatus.STUB or not isinstance(impact_resp.result, dict):
        kinds = [k.value for k in ApprovalKind]
        reopen = WorkflowState.ENGINEERING_REVIEW
        changed = {}
        conservative = True
    else:
        r = impact_resp.result
        kinds = [k if isinstance(k, str) else k.value for k in r.get("void_approval_kinds", [])]
        reopen = WorkflowState(r["reopen_state"]) if r.get("reopen_state") else None
        changed = r.get("changed_fields", {})
        conservative = False
    voided = []
    with db.session() as s:
        for row in s.exec(select(db.ApprovalRow).where(db.ApprovalRow.case_id == case_id)).all():
            a = ApprovalRecord.model_validate(row.payload)
            if a.decision == ApprovalDecision.APPROVED and a.kind.value in kinds and \
                    (a.candidate_id in (None, candidate_id)):
                a.decision = ApprovalDecision.VOIDED
                a.voided_reason = reason
                row.decision = a.decision.value
                row.payload = a.model_dump(mode="json")
                s.add(row)
                voided.append({"id": a.id, "kind": a.kind.value})
        for po in s.exec(select(db.PurchaseOrder).where(db.PurchaseOrder.case_id == case_id,
                                                        db.PurchaseOrder.status == "DRAFT")).all():
            po.status = "VOIDED"
            po.payload = {**po.payload, "voided_reason": reason}
            s.add(po)
        case = s.get(db.ProcurementCase, case_id)
        if reopen is not None:
            case.state = reopen.value     # reopening is a governance decision, applied directly
            s.add(case)
        db.audit(s, "approvals_voided", case_id=case_id, candidate_id=candidate_id, reason=reason, voided=voided,
                 reopen=reopen.value if reopen else None, conservative_fallback=conservative)
        for rl in ("ENGINEER", "MANAGER", "PROCUREMENT"):
            _notify(s, case_id, rl, f"Material change: {reason}. {len(voided)} approval(s) voided; re-approval needed.")
        s.commit()
    return {"voided": voided, "reopen_state": reopen.value if reopen else None, "changed_fields": changed,
            "conservative_fallback": conservative}


def request_clarification(case_id: str, candidate_id: str, actor: str, role: str, polish: bool = True) -> db.RFQ:
    with db.session() as s:
        c = s.get(db.Candidate, candidate_id)
        res = latest_result(s, candidate_id)
        checks = []
        if res:
            checks += EngineeringResult.model_validate(res.payload).checks
        from equiva.schemas import Check
        checks += [Check.model_validate(l) for l in c.extras.get("submittal", {}).get("lines", [])]
        parent = s.exec(select(db.RFQ).where(db.RFQ.case_id == case_id, db.RFQ.candidate_id == candidate_id,
                                             db.RFQ.kind == "rfq")).first()
        if not parent:
            raise WorkflowError("Send an RFQ to this candidate's supplier before requesting clarification.")
        vendor = s.get(db.VendorRow, parent.vendor_id)
        code = c.payload.get("configuration_code")
    qs = clarification.questions_for(checks, code)
    if not qs:
        raise WorkflowError("No open technical questions for this candidate.")
    text, gen = clarification.polish(qs, vendor.name if vendor else parent.vendor_id, parent.id, case_id) if polish \
        else (None, "TEMPLATE")
    r = rfqmod.draft_clarification(case_id, parent.id, qs, wording=text, generated_by=gen)
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        set_state(s, case, WorkflowState.TECHNICAL_CLARIFICATION_REQUIRED, actor, role)   # when legal
        db.audit(s, "clarification_requested", actor=actor, role=role, case_id=case_id, rfq_id=r.id, questions=qs)
        s.commit()
    return r


def push_supplier_event(case_id: str, rfq_id: str, trigger: str = "post_approval_change",
                        force_fixture: bool = False) -> list[dict]:
    """Demo control: the simulated supplier sends an unsolicited update now."""
    with db.session() as s:
        day = s.get(db.Project, s.get(db.ProcurementCase, case_id).project_id).sim_day
    mids = SimulatedEmailTransport().push_event(rfq_id, trigger, day)
    return [process_message(case_id, m, force_fixture=force_fixture) for m in mids]


# =============================================================================================== step 11 commercial

def _activities(case: db.ProcurementCase, cand: db.Candidate, quote: Optional[QuoteRevision],
                release_day: float = 0.0) -> list[ScheduleActivity]:
    """Schedule for one candidate. Supply starts at the PO release milestone (`po_release`, board L27): the order
    cannot start before it is released, so readiness is computed from the real release day, not from day 0."""
    sched = case.extras.get("schedule", {})
    acts: list[ScheduleActivity] = [ScheduleActivity(id="po_release", name="PO release", duration_days=0,
                                                     fixed_finish_day=float(release_day))]
    if quote and quote.lead_time_days_min is not None:
        lo, hi = quote.lead_time_days_min, quote.lead_time_days_max or quote.lead_time_days_min
        acts.append(ScheduleActivity(id="delivery", name=f"Supply & delivery ({quote.availability.value})",
                                     duration_days=(lo + hi) / 2, duration_min=lo, duration_max=hi,
                                     predecessors=["po_release"]))
    infra_day = sched.get("infrastructure_ready_day", {}).get(cand.configuration_id)
    if infra_day is not None:
        acts.append(ScheduleActivity(id="infrastructure", name="Infrastructure / modification ready", duration_days=0,
                                     fixed_finish_day=float(infra_day)))
    for a in sched.get("common", []):
        preds = ["delivery", "infrastructure"] if a["id"] == "install" else ["install"]
        acts.append(ScheduleActivity(id=a["id"], name=a["name"], duration_days=a["duration_days"],
                                     duration_min=a.get("duration_min"), duration_max=a.get("duration_max"),
                                     predecessors=[p for p in preds if any(x.id == p for x in acts) or p == "install"]))
    return acts


def run_commercial(case_id: str) -> dict:
    """Installed cost, readiness (point + forecast), bid leveling and ranking — all via commercial services."""
    out: dict = {"candidates": {}, "leveling": None, "ranking": None, "pending": []}
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        ci = case.extras.get("commercial_inputs", {})
        cands = candidates(s, case_id)
        quotes, tech, rank_in = [], {}, []
        rows = []
        for c in cands:
            q = current_quote(s, case_id, c.id)
            mod = applied_modification(s, case_id, c.id)
            res = latest_result(s, c.id)
            rows.append((c, q, mod, res))
            if q:
                quotes.append(q)
            if c.classification:
                tech[c.id] = Classification(c.classification)
        day = s.get(db.Project, case.project_id).sim_day
        target = case.target_ready_day
        released = s.exec(select(db.PurchaseOrder).where(db.PurchaseOrder.case_id == case_id,
                                                         db.PurchaseOrder.status != "VOIDED")).all()
        rel_days = [p.payload.get("released_day") for p in released if p.payload.get("released_day") is not None]
        # the PO cannot go out before today; once released, the real release day is used
        release_day = float(min(rel_days)) if rel_days else float(day)
    for c, q, mod, res in rows:
        entry: dict = {"label": c.label, "classification": c.classification}
        if q:
            cv = res.payload.get("calculated_values", {}) if res else {}
            kw = {k[len("electrical_kw["):-1]: v for k, v in cv.items() if k.startswith("electrical_kw[") and v is not None}
            hours = {sc.name: sc.annual_hours for sc in system_model(case).scenarios if sc.annual_hours}
            cost = commercial_svc.calculate_installed_cost(
                q, mod, ci.get("installation_and_commissioning_inr"), None,
                electrical_kw_by_scenario=kw or None, annual_hours_by_scenario=hours or None,
                electricity_inr_per_kwh=ci.get("electricity_inr_per_kwh"), discount_rate=ci.get("discount_rate"),
                evaluation_years=ci.get("evaluation_years"))
            acts = _activities(case, c, q, release_day)
            ready = commercial_svc.calculate_commissioning_readiness(c.id, acts, target)
            fc = commercial_svc.forecast_readiness(c.id, acts, q, target)
            entry.update({"installed_cost": cost.model_dump(mode="json"), "readiness": ready.model_dump(mode="json"),
                          "forecast": fc.model_dump(mode="json"),
                          "activities": [a.model_dump(mode="json") for a in acts]})
            for r in (cost, ready, fc):
                if r.status == ToolStatus.STUB:
                    out["pending"].append(r.tool_name)
            rank_in.append({"candidate_id": c.id, "classification": c.classification,
                            "installed_total_inr": (cost.result or {}).get("installed_total_inr") if isinstance(cost.result, dict) else None,
                            "lifecycle_inr": (cost.result or {}).get("lifecycle_undiscounted_inr") if isinstance(cost.result, dict) else None,
                            "p50_ready_day": (fc.result or {}).get("p50_ready_day") if isinstance(fc.result, dict) else None,
                            "prob_ready_by_target": (fc.result or {}).get("prob_ready_by_target") if isinstance(fc.result, dict) else None,
                            "open_risks": len([x for x in (res.payload.get("checks", []) if res else [])
                                               if x.get("status") != "PASS"]),
                            "modification_complexity": 1 if mod else 0,
                            "evidence_score": (res.payload.get("_tool", {}) or {}).get("confidence_score") if res else None})
        out["candidates"][c.id] = entry
    lv = commercial_svc.level_bids(quotes, tech, day)
    rk = commercial_svc.rank_substitutions(rank_in)
    out["leveling"], out["ranking"] = lv.model_dump(mode="json"), rk.model_dump(mode="json")
    for r in (lv, rk):
        if r.status == ToolStatus.STUB:
            out["pending"].append(r.tool_name)
    out["pending"] = sorted(set(out["pending"]))
    out["release_day_assumed"] = release_day
    out["release_day_basis"] = "actual PO release day" if rel_days else "today (simulated day); the PO cannot be released earlier"
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        case.extras = {**case.extras, "commercial": out}
        s.add(case)
        _log_agent(s, case_id, "commercial", "rank_substitutions",
                   summary="commercial analysis" + (f" (pending: {out['pending']})" if out["pending"] else ""))
        s.commit()
    return out


# =============================================================================================== steps 12-16 approvals

APPROVAL_TARGET_STATE = {
    ApprovalKind.TECHNICAL: WorkflowState.TECHNICALLY_APPROVED,
    ApprovalKind.COMMERCIAL: WorkflowState.COMMERCIALLY_APPROVED,
    ApprovalKind.PROCUREMENT: WorkflowState.READY_FOR_RELEASE,
}


def record_approval(case_id: str, kind: ApprovalKind, decision: ApprovalDecision, actor: str, role: str,
                    candidate_id: Optional[str], comments: str = "", check_id: Optional[str] = None,
                    outstanding_conditions: Optional[list[str]] = None) -> ApprovalRecord:
    with db.session() as s:
        snap = snapshot(s, case_id, candidate_id)
        mod = snap.modification
        a = ApprovalRecord(case_id=case_id, kind=kind, decision=decision, actor=actor, role=Role(role),
                           candidate_id=candidate_id,
                           configuration_revision=snap.configuration.revision if snap.configuration else None,
                           requirements_revision=snap.requirements_revision,
                           quote_revision=snap.quote.revision if snap.quote else None,
                           modification_revision=mod.revision if mod else None, check_id=check_id,
                           comments=comments, outstanding_conditions=outstanding_conditions or [])
    v = governance_svc.validate_approval(snap, a)
    if v.status == ToolStatus.STUB:
        raise WorkflowError("Approval refused: governance rules are not available yet (safe default).",
                            ["governance_svc.validate_approval is not implemented"])
    res = v.result if isinstance(v.result, dict) else {}
    if not res.get("allowed"):
        with db.session() as s:
            db.audit(s, "approval_refused", actor=actor, role=role, case_id=case_id, kind=kind.value,
                     decision=decision.value, candidate_id=candidate_id, reasons=res.get("reasons"))
            s.commit()
        raise WorkflowError(f"{kind.value} {decision.value.lower()} refused", res.get("reasons") or v.errors)
    with db.session() as s:
        s.add(db.ApprovalRow(id=a.id, case_id=case_id, kind=kind.value, decision=decision.value,
                             candidate_id=candidate_id, payload=a.model_dump(mode="json")))
        case = s.get(db.ProcurementCase, case_id)
        if kind == ApprovalKind.TECHNICAL and decision == ApprovalDecision.APPROVED:
            case.selected_candidate_id = candidate_id
        nxt = res.get("next_state")
        if decision == ApprovalDecision.REJECTED and candidate_id and case.selected_candidate_id != candidate_id:
            nxt = None   # rejecting one alternative option does not reject the whole procurement case
        if nxt:
            set_state(s, case, WorkflowState(nxt), actor, role)
        s.add(case)
        db.audit(s, "approval_recorded", actor=actor, role=role, case_id=case_id, kind=kind.value,
                 decision=decision.value, candidate_id=candidate_id, check_id=check_id, comments=comments,
                 revisions={"configuration": a.configuration_revision, "quote": a.quote_revision,
                            "requirements": a.requirements_revision, "modification": a.modification_revision})
        nxt_role = {ApprovalKind.TECHNICAL: "MANAGER", ApprovalKind.COMMERCIAL: "PROCUREMENT"}.get(kind)
        if nxt_role and decision == ApprovalDecision.APPROVED:
            _notify(s, case_id, nxt_role, f"{kind.value.title()} approval recorded by {actor}; your decision is needed.")
        s.commit()
    return a


def draft_po(case_id: str, actor: str, role: str) -> db.PurchaseOrder:
    if role != Role.PROCUREMENT.value:
        raise WorkflowError("Only procurement can draft a purchase order.")
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        cid = case.selected_candidate_id
        if not cid:
            raise WorkflowError("No technically approved candidate selected.")
        q = current_quote(s, case_id, cid)
        if not q:
            raise WorkflowError("No current quotation for the selected candidate.")
        c = s.get(db.Candidate, cid)
        po = db.PurchaseOrder(case_id=case_id, candidate_id=cid, quote_revision_id=q.id, status="DRAFT",
                              payload={"SIMULATED": True, "vendor_id": q.vendor_id,
                                       "configuration_code": c.payload.get("configuration_code"),
                                       "configuration_revision": c.configuration_revision,
                                       "approved_configuration": {k: c.payload.get(k) for k in RECEIPT_FIELDS},
                                       "quote_id": q.quote_id, "quote_revision": q.revision,
                                       "unit_price_inr": q.unit_price_inr, "quantity": q.quantity or 1,
                                       "delivery": f"{q.lead_time_days_min}-{q.lead_time_days_max} days {q.lead_time_trigger or ''}",
                                       "note": "SIMULATED PURCHASE ORDER - hackathon demonstration; never sent to any supplier."})
        s.add(po)
        set_state(s, case, WorkflowState.PO_DRAFTED, actor, role, strict=True)
        db.audit(s, "po_drafted", actor=actor, role=role, case_id=case_id, po=po.id)
        s.commit()
        return po


def release_po(case_id: str, actor: str, role: str) -> dict:
    """Backend-enforced release gate (spec §12). Returns {"released": bool, "blocking_reasons": [...]}"""
    if role != Role.PROCUREMENT.value:
        raise WorkflowError("Only procurement can release a purchase order.")
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        snap = snapshot(s, case_id, case.selected_candidate_id)
    gate = governance_svc.check_release(snap)
    if gate.status == ToolStatus.STUB or not isinstance(gate.result, dict):
        reasons = ["Release gates not available (governance not implemented) - release blocked by default."]
        allowed = False
    else:
        allowed, reasons = bool(gate.result.get("allowed")), list(gate.result.get("blocking_reasons", []))
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        if not allowed:
            db.audit(s, "po_release_blocked", actor=actor, role=role, case_id=case_id, reasons=reasons)
            _notify(s, case_id, "PROCUREMENT", "PO release blocked: " + "; ".join(reasons[:3]))
            s.commit()
            return {"released": False, "blocking_reasons": reasons}
        po = s.exec(select(db.PurchaseOrder).where(db.PurchaseOrder.case_id == case_id,
                                                   db.PurchaseOrder.status == "DRAFT")).first()
        if not po:
            raise WorkflowError("No draft purchase order to release.")
        po.status = "RELEASED_SIMULATED"
        po.payload = {**po.payload, "released_by": actor, "released_day": snap.current_day}
        s.add(po)
        set_state(s, case, WorkflowState.READY_FOR_RELEASE, actor, role)
        set_state(s, case, WorkflowState.ORDERED_SIMULATED, actor, role, strict=True)
        db.audit(s, "po_released_simulated", actor=actor, role=role, case_id=case_id, po=po.id)
        for rl in ("ENGINEER", "MANAGER"):
            _notify(s, case_id, rl, f"Simulated PO {po.id} released by {actor}.")
        s.commit()
        return {"released": True, "blocking_reasons": [], "po_id": po.id}


# =============================================================================================== util

def _jsonable(x):
    if hasattr(x, "model_dump"):
        return x.model_dump(mode="json")
    if isinstance(x, dict):
        return {k: _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    return x


def bootstrap_demo(through: str = "case") -> dict:
    """Reset + create the demo case and attach the demo documents (steps 1-2). Used by reset scripts/tests."""
    ids = reset_demo()
    case_id = create_case(ids["project_id"], "CHWP-001", "Primary chilled-water pump CHWP-001 - substitution",
                          "Specified pump (Option A) quoted delivery day 35; equipment needed in service by day 21.",
                          300000, 21, case_id="case_chwp001")
    spec = add_document(case_id, "data/demo/spec_alpha.pdf", "DCA-MECH-SPEC 23 21 23 Hydronic Pumps", kind="spec",
                        revision="A+B")
    plate = add_document(case_id, "data/demo/nameplate_alpha.png", "Nameplate photo - sister unit CHWP-002",
                         kind="nameplate")
    add_document(case_id, "data/demo/nameplate_delivered_C.png", "Nameplate photo - delivered unit (goods receipt)",
                 kind="delivery_nameplate")
    return {"project_id": ids["project_id"], "case_id": case_id, "spec_document_id": spec,
            "nameplate_document_id": plate}



# =============================================================================================== goods receipt (L23)

def _approved_configuration(s, po: db.PurchaseOrder) -> dict:
    """Configuration fields of the revision the PO was released for (snapshot, else candidate history)."""
    snap = po.payload.get("approved_configuration")
    if snap:
        return snap
    c = s.get(db.Candidate, po.candidate_id)
    rev = po.payload.get("configuration_revision")
    if c.configuration_revision == rev:
        return c.payload
    for h in c.history:
        if h.get("revision") == rev:
            return h.get("configuration") or {}
    return {}


def verify_delivery(case_id: str, actor: str, role: str, fields: Optional[dict] = None,
                    document_id: Optional[str] = None, force_fixture: bool = False) -> dict:
    """Goods-receipt check: the delivered unit's nameplate against the configuration the released PO approved.
    Fields typed by a person win over fields read from the photo. NONCONFORMING reopens engineering review."""
    if role not in (Role.PROCUREMENT.value, Role.ENGINEER.value):
        raise WorkflowError("Only procurement or an engineer can record a goods-receipt check.")
    with db.session() as s:
        po = s.exec(select(db.PurchaseOrder).where(db.PurchaseOrder.case_id == case_id,
                                                   db.PurchaseOrder.status.in_(["RELEASED_SIMULATED",
                                                                                "RECEIVED_SIMULATED",
                                                                                "RECEIVED_NONCONFORMING"]))).first()
        if not po:
            raise WorkflowError("No released purchase order to receive against.")
        approved = _approved_configuration(s, po)
        doc_path = s.get(db.Document, document_id).path if document_id else None
    read, mode = {}, "MANUAL"
    if doc_path:
        out = nameplate.read(doc_path, None, case_id=case_id, force_fixture=force_fixture)
        read = {k: v for k, v in out["original_equipment"].fields.items() if v not in (None, "")}
        mode = out["mode"]
    typed = {k: v for k, v in (fields or {}).items() if k in nameplate.FIELDS and v not in (None, "")}
    delivered = {**read, **typed}
    chk = receipt.check(approved, delivered)
    record = {"result": chk["result"], "lines": chk["lines"], "by": actor, "role": role, "mode": mode,
              "typed_fields": sorted(typed), "document_id": document_id}
    with db.session() as s:
        po = s.get(db.PurchaseOrder, po.id)
        po.payload = {**po.payload, "receipts": list(po.payload.get("receipts", [])) + [record]}
        po.status = {"CONFORMS": "RECEIVED_SIMULATED", "NONCONFORMING": "RECEIVED_NONCONFORMING"}.get(
            chk["result"], po.status)
        s.add(po)
        case = s.get(db.ProcurementCase, case_id)
        bad = [l for l in chk["lines"] if l["status"] == "FAIL"]
        db.audit(s, "goods_receipt_checked", actor=actor, role=role, case_id=case_id, po=po.id,
                 result=chk["result"], failures=[l["field"] for l in bad])
        if chk["result"] == "NONCONFORMING":
            set_state(s, case, WorkflowState.ENGINEERING_REVIEW, actor, role)
            msg = ("Delivered unit does not match the approved configuration: "
                   + "; ".join(f"{l['field']} {l['note']}" for l in bad) + ". Do not install; engineering review needed.")
            for rl in ("ENGINEER", "MANAGER", "PROCUREMENT"):
                _notify(s, case_id, rl, msg)
        elif chk["result"] == "INCOMPLETE":
            _notify(s, case_id, "PROCUREMENT", "Goods receipt incomplete: confirm "
                    + ", ".join(l["field"] for l in chk["lines"] if l["status"] == "UNKNOWN" and l["critical"]) + " on site.")
        s.commit()
    return {**record, "po_id": po.id, "approved_configuration_code": approved.get("configuration_code"),
            "po_status": po.status}



# =============================================================================================== reservation (L29)

def request_hold(case_id: str, candidate_id: str, actor: str, role: str) -> db.RFQ:
    """Ask the supplier for a WRITTEN hold on the exact quoted configuration (a draft: approve & send as usual).
    Reported stock is not a reservation; this turns it into evidence with an expiry, or shows it cannot be had."""
    if role != Role.PROCUREMENT.value:
        raise WorkflowError("Only procurement can request a supplier hold.")
    with db.session() as s:
        q = current_quote(s, case_id, candidate_id)
        parent = s.exec(select(db.RFQ).where(db.RFQ.case_id == case_id, db.RFQ.candidate_id == candidate_id,
                                             db.RFQ.kind == "rfq")).first()
        if not q or not parent:
            raise WorkflowError("No quotation from this candidate's supplier yet.")
        day = s.get(db.Project, s.get(db.ProcurementCase, case_id).project_id).sim_day
        if q.reservation.status == "HOLD_CONFIRMED" and (q.reservation.hold_until_day or -1) >= day:
            raise WorkflowError(f"A written hold is already confirmed until day {q.reservation.hold_until_day}.")
        case = s.get(db.ProcurementCase, case_id)
        n = len(s.exec(select(db.RFQ).where(db.RFQ.parent_rfq_id == parent.id, db.RFQ.kind == "hold_request")).all()) + 1
        rid = f"HLD-{parent.id.removeprefix('RFQ-')}-{n:02d}"
        body = "\n".join([
            "Dear Supplier,", "",
            f"Against your quotation for {parent.id} (quote {q.quote_id} rev {q.revision}), please place a written hold on",
            f"  {q.quantity or 1} no. of the exact configuration {q.configuration_code}",
            f"for equipment tag {case.equipment_tag} while our engineering review completes, and confirm in writing:",
            "1. the hold expiry (date or project day), 2. your reservation reference, 3. the serial number or stock location.",
            "If you cannot hold the unit, please say so, and state how long the stock is likely to remain available.", "",
            "This request is not a purchase order. SIMULATED DEMONSTRATION MESSAGE generated by Equiva (hackathon prototype)."])
        r = db.RFQ(id=rid, case_id=case_id, vendor_id=parent.vendor_id, candidate_id=candidate_id, kind="hold_request",
                   parent_rfq_id=parent.id, status="DRAFT", idempotency_key=f"{parent.id}:hold:{n}",
                   payload={"subject": f"{parent.id} | Request for a written hold on {q.configuration_code}",
                            "body": body, "to": parent.payload.get("to", []),
                            "questions": ["written hold on the exact configuration, with expiry and reference"],
                            "generated_by": "TEMPLATE (reservation policy)"})
        s.add(r)
        db.audit(s, "hold_requested", actor=actor, role=role, case_id=case_id, rfq_id=rid,
                 configuration_code=q.configuration_code, sim_day=day)
        s.commit()
        return r
