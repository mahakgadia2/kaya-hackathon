"""FastAPI app: REST API + static frontend. OWNER: Mahak.

Run: uvicorn equiva.api.main:app --port 8000   then open http://127.0.0.1:8000
REST and MCP call the SAME functions (equiva/services + equiva/workflow). Roles come from the X-Demo-Role header:
a DEMO ROLE SWITCHER, not authentication. Every gate is enforced in the backend.
"""
from __future__ import annotations

import re

from typing import Any, Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlmodel import select

from equiva import db
from equiva.agents import docs
from equiva.config import GEMINI_MODEL, REPO_ROOT, llm_available
from equiva.reports import dossier, memo, submittal_docs
from equiva.schemas import (ApprovalDecision, ApprovalKind, EngineeringResult, ModificationPlan, OriginalEquipment,
                            PumpConfiguration, Role)
from equiva.services import engineering_svc, governance_svc
from equiva.workflow import orchestrator as o
from equiva.workflow.orchestrator import WorkflowError

def _known_ids(request: Request) -> None:
    """Every /api/cases/{case_id}/... route: unknown case -> 404; candidate {cid} must exist in that case -> 404."""
    pp = request.path_params
    if "case_id" not in pp:
        return
    with db.session() as s:
        if s.get(db.ProcurementCase, pp["case_id"]) is None:
            raise HTTPException(404, f"case {pp['case_id']} not found")
        if "cid" in pp:
            c = s.get(db.Candidate, pp["cid"])
            if c is None or c.case_id != pp["case_id"]:
                raise HTTPException(404, f"candidate {pp['cid']} not found in case {pp['case_id']}")


app = FastAPI(title="Equiva API", version="0.2.0", dependencies=[Depends(_known_ids)],
              description="Proof Before Procurement - engineering-aware equipment substitution (hackathon prototype). "
                          "X-Demo-Role is a demo role switcher, not authentication.",
              # FastAPI's built-in OpenTelemetry hooks crash with the installed opentelemetry-api; not used here.
              telemetry={"tracing": False, "metrics": False, "logs": False, "operation_spans": False})


_CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; "
        "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    """Defence in depth for a page that shows untrusted supplier text: the page may only talk to this server
    (connect-src 'self'), cannot be framed, and the browser must not guess content types."""
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    if not request.url.path.startswith(("/docs", "/redoc")):   # FastAPI's own docs pages load their assets from a CDN
        resp.headers.setdefault("Content-Security-Policy", _CSP)
    return resp


@app.on_event("startup")
def _startup() -> None:
    db.get_engine()


@app.exception_handler(WorkflowError)
def _wf_error(_: Request, exc: WorkflowError):
    return JSONResponse(status_code=409, content={"error": str(exc), "reasons": exc.reasons})


def _who(role: Optional[str], user: Optional[str]) -> tuple[str, str]:
    r = (role or "ENGINEER").upper()
    if r not in {x.value for x in Role}:
        raise HTTPException(400, f"unknown role {r}")
    return (user or f"demo-{r.lower()}"), r


def _dump(x: Any) -> Any:
    return o._jsonable(x)


# ============================================================================== meta

@app.get("/api/health")
def health() -> dict:
    from equiva import config
    return {"ok": True, "llm_mode": "LIVE" if llm_available() else "FIXTURE", "model": GEMINI_MODEL or None,
            "llm_cache": "on" if config.LLM_CACHE_ON else "off",
            "note": "Demo role switcher is not authentication. All demo data is synthetic. Supplier e-mail is simulated."}


@app.get("/api/tools")
def tools() -> list[dict]:
    from equiva.mcp_server import TOOLS
    return [{"name": f.__name__, "doc": (f.__doc__ or "").strip().split("\n")[0]} for f in TOOLS]


@app.post("/api/demo/reset")
def demo_reset() -> dict:
    return o.bootstrap_demo()


# ============================================================================== projects & cases

class CaseIn(BaseModel):
    project_id: str
    equipment_tag: str
    title: str = ""
    reason: str = ""
    budget_inr: Optional[int] = None
    target_ready_day: Optional[int] = None


@app.get("/api/projects")
def projects() -> list[dict]:
    with db.session() as s:
        out = []
        for p in s.exec(select(db.Project)).all():
            cases = s.exec(select(db.ProcurementCase).where(db.ProcurementCase.project_id == p.id)).all()
            out.append({"id": p.id, "name": p.name, "sim_day": p.sim_day, "synthetic": p.synthetic,
                        "cases": [{"id": c.id, "tag": c.equipment_tag, "title": c.title, "state": c.state} for c in cases]})
        return out


@app.post("/api/cases")
def create_case(body: CaseIn, x_demo_role: Optional[str] = Header(None), x_demo_user: Optional[str] = Header(None)):
    actor, role = _who(x_demo_role, x_demo_user)
    if role != "MANAGER":
        raise WorkflowError("Only a project manager can open a procurement case.")
    cid = o.create_case(body.project_id, body.equipment_tag, body.title, body.reason, body.budget_inr,
                        body.target_ready_day, actor, role)
    return {"case_id": cid}


@app.get("/api/cases/{case_id}")
def case_view(case_id: str) -> dict:
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        if not case:
            raise HTTPException(404, "case not found")
        proj = s.get(db.Project, case.project_id)
        reqs = o.current_requirements(s, case_id)
        cands = []
        for c in o.candidates(s, case_id):
            res = o.latest_result(s, c.id)
            q = o.current_quote(s, case_id, c.id)
            mod = o.applied_modification(s, case_id, c.id)
            cands.append({"id": c.id, "label": c.label, "is_original": c.is_original,
                          "configuration_id": c.configuration_id, "configuration_revision": c.configuration_revision,
                          "classification": c.classification, "configuration": c.payload, "history": c.history,
                          "discovery": c.extras.get("discovery"), "suppliers": c.extras.get("suppliers"),
                          "submittal": c.extras.get("submittal"),
                          "engineering": res.payload if res else None,
                          "engineering_valid": bool(res),
                          "invalidated": [{"reason": r.invalidated_reason, "at": r.created_at.isoformat()}
                                          for r in s.exec(select(db.EngineeringResultRow).where(
                                              db.EngineeringResultRow.candidate_id == c.id,
                                              db.EngineeringResultRow.valid == False)).all()],  # noqa: E712
                          "quote": q.model_dump(mode="json") if q else None,
                          "modification": mod.model_dump(mode="json") if mod else None})
        appr = [a.model_dump(mode="json") for a in o.approvals(s, case_id, include_voided=True)]
        pos = [{"id": p.id, "status": p.status, "candidate_id": p.candidate_id, **p.payload}
               for p in s.exec(select(db.PurchaseOrder).where(db.PurchaseOrder.case_id == case_id)).all()]
        sm = o.system_model(case)
        return {"id": case.id, "project": {"id": proj.id, "name": proj.name, "sim_day": proj.sim_day},
                "equipment_tag": case.equipment_tag, "title": case.title, "reason": case.reason,
                "budget_inr": case.budget_inr, "target_ready_day": case.target_ready_day, "state": case.state,
                "requirements_revision": case.requirements_revision,
                "selected_candidate_id": case.selected_candidate_id,
                "requirements": [r.model_dump(mode="json") for r in reqs],
                "scenarios": [x.model_dump(mode="json") for x in sm.scenarios],
                "suction": sm.suction.model_dump(mode="json"),
                "original_equipment": case.original_equipment or None,
                "candidates": cands, "approvals": appr, "purchase_orders": pos,
                "commercial": case.extras.get("commercial"), "inputs": {k: v for k, v in case.extras.items() if k != "commercial"}}


# ============================================================================== documents

@app.get("/api/cases/{case_id}/documents")
def documents(case_id: str) -> list[dict]:
    with db.session() as s:
        return [d.model_dump(mode="json") for d in
                s.exec(select(db.Document).where(db.Document.case_id == case_id)).all()]


@app.post("/api/cases/{case_id}/documents")
async def upload(case_id: str, file: UploadFile = File(...), kind: str = Form("spec"),
                 x_demo_role: Optional[str] = Header(None), x_demo_user: Optional[str] = Header(None)):
    actor, role = _who(x_demo_role, x_demo_user)
    data = await file.read()
    if len(data) > 25 * 1024 * 1024:
        raise HTTPException(413, "file too large")
    name = (file.filename or "").lower()
    magic = {".pdf": (b"%PDF-",), ".png": (b"\x89PNG\r\n\x1a\n",), ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",)}
    ext = next((e for e in magic if name.endswith(e)), None)
    if ext is None:
        raise HTTPException(415, "only PDF / PNG / JPG")
    if not data.startswith(magic[ext]):   # the extension must match the actual file contents
        raise HTTPException(415, f"file content is not a valid {ext[1:].upper()}")
    return {"document_id": o.save_upload(case_id, file.filename, data, kind, actor, role)}


@app.get("/api/documents/{doc_id}/pages/{page}.png")
def page_png(doc_id: str, page: int):
    with db.session() as s:
        d = s.get(db.Document, doc_id)
    if not d:
        raise HTTPException(404)
    if d.path.lower().endswith((".png", ".jpg", ".jpeg")):
        mt = "image/png" if d.path.lower().endswith(".png") else "image/jpeg"
        return Response(docs.resolve(d.path).read_bytes(), media_type=mt)
    if not 1 <= page <= (d.pages or 0):
        raise HTTPException(404, "no such page")
    return Response(docs.page_png(d.path, page), media_type="image/png")


@app.get("/api/documents/{doc_id}/text")
def doc_text(doc_id: str):
    with db.session() as s:
        d = s.get(db.Document, doc_id)
    if not d or not d.path.lower().endswith(".pdf"):
        raise HTTPException(404)
    return [{"page": n, "text": t} for n, t in docs.page_texts(d.path)]


# ============================================================================== engineer steps

class DocIn(BaseModel):
    document_id: str
    force_fixture: bool = False


@app.post("/api/cases/{case_id}/extract")
def extract(case_id: str, body: DocIn):
    return _dump(o.run_extraction(case_id, body.document_id, body.force_fixture))


class ConfirmIn(BaseModel):
    value: Any
    unit: Optional[str] = None
    note: str = ""


@app.post("/api/cases/{case_id}/requirements/{key}/confirm")
def confirm_req(case_id: str, key: str, body: ConfirmIn, x_demo_role: Optional[str] = Header(None),
                x_demo_user: Optional[str] = Header(None)):
    actor, role = _who(x_demo_role, x_demo_user)
    return _dump(o.confirm_requirement(case_id, key, body.value, body.unit, body.note, actor, role))


@app.post("/api/cases/{case_id}/nameplate")
def nameplate(case_id: str, body: DocIn):
    return _dump(o.read_nameplate(case_id, body.document_id, body.force_fixture))


class FieldIn(BaseModel):
    field: str
    value: Any


@app.post("/api/cases/{case_id}/nameplate/confirm")
def nameplate_confirm(case_id: str, body: FieldIn, x_demo_role: Optional[str] = Header(None),
                      x_demo_user: Optional[str] = Header(None)):
    actor, role = _who(x_demo_role, x_demo_user)
    return _dump(o.confirm_nameplate_field(case_id, body.field, body.value, actor, role))


@app.post("/api/cases/{case_id}/discover")
def discover(case_id: str):
    return _dump(o.run_discovery(case_id))


@app.post("/api/cases/{case_id}/submittals")
def submittals(case_id: str):
    return _dump({k: {kk: vv for kk, vv in v.items() if kk in ("summary", "undeclared_deviations", "mode")}
                  for k, v in o.review_submittals(case_id).items()})


@app.post("/api/cases/{case_id}/verify")
def verify(case_id: str):
    out = o.verify_candidates(case_id)
    return {k: {"status": v.status.value, "classification": (v.result or {}).get("classification")} for k, v in out.items()}


@app.get("/api/cases/{case_id}/candidates/{cid}/envelope")
def envelope(case_id: str, cid: str):
    """Live plot data: pump curve, every scenario's system curve and operating points (with modification)."""
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        c = s.get(db.Candidate, cid)
        mod = o.applied_modification(s, case_id, cid)
    r = engineering_svc.verify_operating_envelope(PumpConfiguration.model_validate(c.payload), o.system_model(case), mod)
    base = engineering_svc.verify_operating_envelope(PumpConfiguration.model_validate(c.payload), o.system_model(case)) if mod else None
    return {"with_modification": bool(mod), "envelope": r.model_dump(mode="json"),
            "baseline": base.model_dump(mode="json") if base else None}


class ModIn(BaseModel):
    type_id: str = "discharge_spool"
    delta_k: Optional[float] = None
    geometry: Optional[dict] = None


@app.post("/api/cases/{case_id}/candidates/{cid}/modification/simulate")
def mod_sim(case_id: str, cid: str, body: ModIn):
    plan, resp = o.simulate_modification(case_id, cid, body.type_id, body.delta_k, body.geometry)
    return {"plan": plan.model_dump(mode="json"), "evaluation": resp.model_dump(mode="json")}


@app.post("/api/cases/{case_id}/candidates/{cid}/modification/apply")
def mod_apply(case_id: str, cid: str, body: ModIn, x_demo_role: Optional[str] = Header(None),
              x_demo_user: Optional[str] = Header(None)):
    actor, role = _who(x_demo_role, x_demo_user)
    return _dump(o.apply_modification(case_id, cid, actor, role, body.type_id, body.delta_k, body.geometry))


@app.get("/api/modification-types")
def mod_types():
    return engineering_svc.list_modification_types().model_dump(mode="json")


@app.post("/api/cases/{case_id}/candidates/{cid}/clarification")
def clarify(case_id: str, cid: str, x_demo_role: Optional[str] = Header(None), x_demo_user: Optional[str] = Header(None)):
    actor, role = _who(x_demo_role, x_demo_user)
    r = o.request_clarification(case_id, cid, actor, role)
    return {"rfq_id": r.id, "status": r.status, **r.payload}


@app.get("/api/cases/{case_id}/order-handoff")
def order_handoff(case_id: str, candidate_id: Optional[str] = None):
    """L35: the package a buying agent (e.g. Amber) needs to place the order - or why nothing may be ordered yet."""
    from equiva.reports import handoff
    try:
        return handoff.build(case_id, candidate_id)
    except KeyError as e:
        raise HTTPException(404, str(e))


@app.get("/api/demo/swgr1")
def demo_swgr1():
    """The synthetic switchboard case SWGR-1 for the website: A/B/C screened by screen_substitution, each supplier's
    prequalification scorecard and the cited market lead-time prior. Read-only, deterministic, no model."""
    from equiva.workflow import swgr1_demo
    return swgr1_demo.build()


@app.get("/api/cases/{case_id}/stress-test")
def stress_test(case_id: str):
    """What-if slider: each verified pump's worst-day flow as the system's resistance is scaled (80-160 %), and the
    point where it drops below the minimum flow. Read-only; never changes a verdict."""
    from equiva.workflow import stress
    try:
        return stress.resistance_sweep(case_id)
    except KeyError as e:
        raise HTTPException(404, f"case not found: {e}")


@app.post("/api/cases/{case_id}/candidates/{cid}/hold")
def request_hold(case_id: str, cid: str, x_demo_role: Optional[str] = Header(None),
                 x_demo_user: Optional[str] = Header(None)):
    """L29: draft a request for a WRITTEN hold on the quoted configuration (approve & send like any RFQ)."""
    actor, role = _who(x_demo_role, x_demo_user)
    r = o.request_hold(case_id, cid, actor, role)
    return {"rfq_id": r.id, "status": r.status, **r.payload}


# ============================================================================== sourcing

@app.post("/api/cases/{case_id}/rfqs/draft")
def rfq_draft(case_id: str):
    return {"rfq_ids": o.draft_rfqs(case_id)}


@app.get("/api/cases/{case_id}/rfqs")
def rfqs(case_id: str):
    with db.session() as s:
        rows = s.exec(select(db.RFQ).where(db.RFQ.case_id == case_id)).all()
        return [r.model_dump(mode="json") for r in sorted(rows, key=lambda r: r.created_at)]


@app.post("/api/rfqs/{rfq_id}/approve-send")
def rfq_send(rfq_id: str, x_demo_role: Optional[str] = Header(None), x_demo_user: Optional[str] = Header(None)):
    actor, role = _who(x_demo_role, x_demo_user)
    with db.session() as s:
        r = s.get(db.RFQ, rfq_id)
    if not r:
        raise HTTPException(404)
    return o.approve_and_send(r.case_id, rfq_id, actor, role).model_dump(mode="json")


@app.get("/api/cases/{case_id}/messages")
def messages(case_id: str):
    with db.session() as s:
        ids = [r.id for r in s.exec(select(db.RFQ).where(db.RFQ.case_id == case_id)).all()]
        rows = s.exec(select(db.Message).where(db.Message.rfq_id.in_(ids))).all() if ids else []
        return [{"id": m.id, "rfq_id": m.rfq_id, "direction": m.direction, "processed": m.processed, **m.payload}
                for m in sorted(rows, key=lambda m: m.created_at)]


class AdvIn(BaseModel):
    days: int = 1


@app.post("/api/cases/{case_id}/sim/advance")
def sim_advance(case_id: str, body: AdvIn):
    return _dump(o.advance_clock(case_id, body.days))


@app.post("/api/cases/{case_id}/messages/{mid}/process")
def process(case_id: str, mid: str):
    return o.process_message(case_id, mid)


class EventIn(BaseModel):
    rfq_id: str
    trigger: str = "post_approval_change"


@app.post("/api/cases/{case_id}/supplier-event")
def supplier_event(case_id: str, body: EventIn):
    return o.push_supplier_event(case_id, body.rfq_id, body.trigger)


@app.get("/api/vendors/public")
def vendors_public(equipment_class: Optional[str] = None):
    """T4: real manufacturers from cited public pages (data/vendors_public.json), ranked by what each quote says.
    Discovery leads only: no prices, lead times or qualification."""
    from equiva.services.product_svc import public_vendor_candidates
    return public_vendor_candidates(equipment_class)


@app.get("/api/vendors")
def vendors():
    with db.session() as s:
        return [v.payload for v in s.exec(select(db.VendorRow)).all()]


# ============================================================================== commercial & governance

@app.post("/api/cases/{case_id}/commercial")
def commercial(case_id: str):
    return o.run_commercial(case_id)


class ApprovalIn(BaseModel):
    kind: ApprovalKind
    decision: ApprovalDecision
    candidate_id: Optional[str] = None
    comments: str = ""
    check_id: Optional[str] = None
    outstanding_conditions: list[str] = []


@app.post("/api/cases/{case_id}/approvals")
def approve(case_id: str, body: ApprovalIn, x_demo_role: Optional[str] = Header(None),
            x_demo_user: Optional[str] = Header(None)):
    actor, role = _who(x_demo_role, x_demo_user)
    a = o.record_approval(case_id, body.kind, body.decision, actor, role, body.candidate_id, body.comments,
                          body.check_id, body.outstanding_conditions)
    return a.model_dump(mode="json")


class ReceiptIn(BaseModel):
    fields: dict = {}
    document_id: Optional[str] = None


@app.post("/api/cases/{case_id}/delivery/verify")
def delivery_verify(case_id: str, body: ReceiptIn, x_demo_role: Optional[str] = Header(None),
                    x_demo_user: Optional[str] = Header(None)):
    """Goods-receipt check of the delivered unit against the approved configuration (typed fields and/or photo)."""
    actor, role = _who(x_demo_role, x_demo_user)
    return o.verify_delivery(case_id, actor, role, body.fields, body.document_id)


@app.get("/api/cases/{case_id}/release-gate")
def release_gate(case_id: str, candidate_id: Optional[str] = None):
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        snap = o.snapshot(s, case_id, candidate_id or case.selected_candidate_id)
    return governance_svc.check_release(snap).model_dump(mode="json")


@app.post("/api/cases/{case_id}/po/draft")
def po_draft(case_id: str, x_demo_role: Optional[str] = Header(None), x_demo_user: Optional[str] = Header(None)):
    actor, role = _who(x_demo_role, x_demo_user)
    po = o.draft_po(case_id, actor, role)
    return {"id": po.id, "status": po.status, **po.payload}


@app.post("/api/cases/{case_id}/po/release")
def po_release(case_id: str, x_demo_role: Optional[str] = Header(None), x_demo_user: Optional[str] = Header(None)):
    actor, role = _who(x_demo_role, x_demo_user)
    return o.release_po(case_id, actor, role)


# ============================================================================== reports, activity

@app.get("/api/cases/{case_id}/dossier.json")
def dossier_json(case_id: str, candidate_id: Optional[str] = None):
    return dossier.build(case_id, candidate_id)


@app.get("/api/cases/{case_id}/dossier.html", response_class=HTMLResponse)
def dossier_html(case_id: str, candidate_id: Optional[str] = None):
    return dossier.render_html(case_id, candidate_id)


@app.get("/api/cases/{case_id}/memo.html", response_class=HTMLResponse)
def memo_html(case_id: str, candidate_id: Optional[str] = None):
    """One-page manager memo built from stored records (printable)."""
    return memo.render_memo(case_id, candidate_id)


@app.get("/api/cases/{case_id}/deviation-notice.html", response_class=HTMLResponse)
def deviation_notice(case_id: str, candidate_id: Optional[str] = None):
    """Draft written notice of deviations (AIA A201 3.12.8 / EJCDC C-700 7.16.A.3 style), from stored records."""
    try:
        return submittal_docs.render_deviation_notice(case_id, candidate_id)
    except KeyError as e:
        raise HTTPException(404, str(e))


@app.get("/api/cases/{case_id}/substitution-request.html", response_class=HTMLResponse)
def substitution_request(case_id: str, candidate_id: Optional[str] = None):
    """Draft substitution request in the shape of a Section 01 25 00 request, from stored records."""
    try:
        return submittal_docs.render_substitution_request(case_id, candidate_id)
    except KeyError as e:
        raise HTTPException(404, str(e))


@app.get("/api/cases/{case_id}/export.xlsx")
def export_xlsx(case_id: str, candidate_id: Optional[str] = None):
    """Excel workbook: options, compliance matrix, submittal review, bid leveling, approvals, requirements."""
    data = memo.export_xlsx(case_id, candidate_id)
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", case_id)
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="equiva_{safe}.xlsx"'})


@app.get("/api/cases/{case_id}/activity")
def activity(case_id: str):
    with db.session() as s:
        rows = s.exec(select(db.AgentExecutionLog).where((db.AgentExecutionLog.case_id == case_id) |
                                                         (db.AgentExecutionLog.case_id == None))).all()  # noqa: E711
        return [r.model_dump(mode="json") for r in sorted(rows, key=lambda r: r.created_at, reverse=True)][:200]


@app.get("/api/cases/{case_id}/audit")
def audit(case_id: str):
    with db.session() as s:
        rows = s.exec(select(db.AuditEvent).where(db.AuditEvent.case_id == case_id)).all()
        return [r.model_dump(mode="json") for r in sorted(rows, key=lambda r: r.created_at, reverse=True)]


@app.get("/api/notifications")
def notifications(role: Optional[str] = None, case_id: Optional[str] = None):
    with db.session() as s:
        q = select(db.Notification)
        if role:
            q = q.where(db.Notification.role == role.upper())
        if case_id:
            q = q.where(db.Notification.case_id == case_id)
        rows = s.exec(q).all()
        return [r.model_dump(mode="json") for r in sorted(rows, key=lambda r: r.created_at, reverse=True)][:100]


@app.post("/api/notifications/{nid}/read")
def notif_read(nid: str):
    with db.session() as s:
        n = s.get(db.Notification, nid)
        if n:
            n.read = True
            s.add(n)
            s.commit()
    return {"ok": True}


from equiva.api import console  # noqa: E402  (MCP console, board L33)
app.include_router(console.router)

# The judges' front door: a built React app (web/ -> frontend/app/) with the landing page and the MCP console.
# The review dashboard stays at /index.html. Client-side routes under /app/ fall back to the app's index.html.
_SPA = REPO_ROOT / "frontend" / "app"


@app.get("/", include_in_schema=False)
def front_door():
    if (_SPA / "index.html").is_file():
        return RedirectResponse("/app/", status_code=307)
    return FileResponse(REPO_ROOT / "frontend" / "index.html")


@app.get("/app/{path:path}", include_in_schema=False)
def spa(path: str):
    target = (_SPA / path).resolve()
    if path and target.is_file() and target.is_relative_to(_SPA.resolve()):
        return FileResponse(target)
    if (_SPA / "index.html").is_file():
        return FileResponse(_SPA / "index.html", headers={"Cache-Control": "no-cache"})
    raise HTTPException(404, "The web app is not built (cd web && npm run build).")

app.mount("/", StaticFiles(directory=REPO_ROOT / "frontend", html=True), name="frontend")
