"""Order handoff for the buying agent (board L35). OWNER: Mahak.

Equiva proves *what* may be bought; a procurement agent such as Kaya's Amber places the order. This module builds
the package that crosses that boundary, from stored records only:

- READY             every release gate passes -> the exact item, supplier, quote, price, delivery basis, the clauses
                    to write into the PO, the decide-by day, the approvals it rests on and the goods-receipt checklist.
- BLOCKED           a gate fails -> no order lines at all, only the reasons and who has to act. An agent cannot
                    order from a BLOCKED package because it carries nothing to order.
- ALREADY_ORDERED   a PO was released for exactly this configuration -> the package as ordered (for tracking and the
                    delivery check) and an explicit "do not order again".
- CHANGED_AFTER_ORDER  the supplier changed the configuration or quote after the PO -> what changed, and that the
                    order must be amended through engineering, not re-placed.

Deterministic: no language model, no numbers invented here (they come from the quote, the engineering record and the
commercial specialists). Equiva never sends the order.
"""
from __future__ import annotations

from typing import Any, Optional

from sqlmodel import select

from equiva import db
from equiva.agents.receipt import SNAPSHOT_FIELDS
from equiva.schemas import ApprovalKind, PumpConfiguration
from equiva.workflow import orchestrator as o

LABEL = ("SIMULATED DEMONSTRATION - synthetic supplier, prices and e-mails. Equiva prepares the order; it never "
         "places it. The buyer (or its procurement agent, under the buyer's own approvals) places the order.")

# Configuration fields the supplier must not change without the buyer's written approval.
LOCKED = ["manufacturer", "model", "configuration_code", "speed_rpm", "impeller_mm", "motor_kw", "voltage_v",
          "frequency_hz", "phases", "discharge_orientation", "suction_size_dn", "discharge_size_dn",
          "flange_standard", "flange_pressure_class", "casing_material", "impeller_material"]
RELEASED = ("RELEASED_SIMULATED", "RECEIVED_SIMULATED", "RECEIVED_NONCONFORMING")   # POs that reached the supplier


def _owner(reason: str) -> str:
    r = reason.lower()
    if "commercial (manager)" in r:
        return "MANAGER"
    if any(k in r for k in ("purchase order not drafted", "procurement authorisation", "quote", "duplicate release",
                            "second order")):
        return "PROCUREMENT"
    return "ENGINEER"


def _next_steps(reasons: list[str]) -> list[dict]:
    out: dict[str, list[str]] = {}
    for x in reasons:
        out.setdefault(_owner(x), []).append(x)
    order = ["ENGINEER", "MANAGER", "PROCUREMENT"]
    return [{"role": r, "must_resolve": out[r]} for r in order if r in out]


def _spec_line(cfg: dict) -> str:
    parts = [f"{cfg.get('manufacturer')} {cfg.get('model')}"]
    if cfg.get("impeller_mm"):
        parts.append(f"impeller {cfg['impeller_mm']:g} mm")
    if cfg.get("speed_rpm"):
        parts.append(f"{cfg['speed_rpm']:g} rpm")
    if cfg.get("motor_kw"):
        elec = " ".join(x for x in [f"{cfg['voltage_v']:g} V" if cfg.get("voltage_v") else "",
                                    f"{cfg['frequency_hz']:g} Hz" if cfg.get("frequency_hz") else "",
                                    f"{cfg['phases']}-phase" if cfg.get("phases") else ""] if x)
        parts.append(f"motor {cfg['motor_kw']:g} kW" + (f" {elec}" if elec else ""))
    if cfg.get("discharge_orientation"):
        parts.append(f"discharge {str(cfg['discharge_orientation']).lower().replace('_', ' ')}")
    if cfg.get("flange_standard") or cfg.get("flange_pressure_class"):
        parts.append("flanges " + " ".join(str(x) for x in (cfg.get("flange_standard"), cfg.get("flange_pressure_class")) if x))
    return ", ".join(parts)


def _deadlines(today: int, quote: Optional[dict], fc: dict) -> dict:
    cands = []
    if quote and quote.get("validity_until_day") is not None:
        cands.append((quote["validity_until_day"], "quote validity ends"))
    res = (quote or {}).get("reservation") or {}
    if res.get("status") == "HOLD_CONFIRMED" and res.get("hold_until_day") is not None:
        cands.append((res["hold_until_day"], f"supplier's written hold {res.get('reference') or ''} ends".replace("  ", " ")))
    latest = fc.get("latest_feasible_release_day")          # from the readiness forecast, when it provides one
    if latest is not None:
        cands.append((latest, "latest release day that still meets the target with the required confidence"))
    by = min(cands, key=lambda t: t[0]) if cands else None
    warnings = []
    if res.get("status") in (None, "NONE", "STOCK_REPORTED", "HOLD_REQUESTED", "HOLD_DECLINED", "RELEASED"):
        warnings.append("No written hold from the supplier: the unit can go to another buyer before this order is placed."
                        if res.get("status") != "HOLD_DECLINED" else "The supplier declined to hold the unit.")
    elif res.get("hold_until_day") is not None and res["hold_until_day"] < today:
        warnings.append(f"The supplier's written hold expired on day {res['hold_until_day']}.")
    if latest is None:
        warnings.append("Latest feasible release day not computed; the decide-by day uses the quote and hold dates only.")
    if by and by[0] < today:
        warnings.append(f"Decide-by day {by[0]} has passed ({by[1]}).")
    return {"today": today, "decide_by_day": by[0] if by else None, "decide_by_basis": by[1] if by else None,
            "all": [{"day": d, "what": w} for d, w in sorted(cands)], "warnings": warnings}


def _readiness(entry: dict, target: Optional[int], release_day: Any) -> dict:
    rd = ((entry.get("readiness") or {}).get("result") or {})
    fc = ((entry.get("forecast") or {}).get("result") or {})
    return {"target_ready_day": target, "counted_from_release_day": release_day,
            "ready_day_point": rd.get("ready_day"), "p10": fc.get("p10_ready_day"), "p50": fc.get("p50_ready_day"),
            "p90": fc.get("p90_ready_day"), "probability_ready_by_target": fc.get("prob_ready_by_target"),
            "note": "Equipment readiness only; a quoted lead time is a supplier assertion, not a guarantee. "
                    "Every day the order waits moves these dates."}


def build(case_id: str, candidate_id: Optional[str] = None) -> dict:
    with db.session() as s:
        case = s.get(db.ProcurementCase, case_id)
        if case is None:
            raise KeyError(f"unknown case {case_id}")
        today = s.get(db.Project, case.project_id).sim_day
        cid = candidate_id or case.selected_candidate_id
        base = {"label": LABEL, "case_id": case_id, "equipment_tag": case.equipment_tag, "case_state": case.state,
                "candidate_id": cid, "today": today}
        if not cid:
            reasons = ["no candidate selected: engineering has not recommended a substitute yet"]
            return {**base, "status": "BLOCKED", "ready_to_order": False, "blocking_reasons": reasons,
                    "next_steps": _next_steps(reasons), "order": None}
        cand = s.get(db.Candidate, cid)
        if cand is None or cand.case_id != case_id:
            raise KeyError(f"candidate {cid} is not part of case {case_id}")
        cfg = PumpConfiguration.model_validate(cand.payload).model_dump(mode="json")
        q = o.current_quote(s, case_id, cid)
        qd = q.model_dump(mode="json") if q else None
        vendor = s.get(db.VendorRow, q.vendor_id) if q else None
        mod = o.applied_modification(s, case_id, cid)
        apprs = [a for a in o.approvals(s, case_id) if a.candidate_id in (cid, None)]
        pos = s.exec(select(db.PurchaseOrder).where(db.PurchaseOrder.case_id == case_id,
                                                    db.PurchaseOrder.candidate_id == cid)).all()
        po = next((p for p in sorted(pos, key=lambda p: p.created_at, reverse=True) if p.status in RELEASED), None)
        snap = o.snapshot(s, case_id, cid)
        cm = (case.extras.get("commercial") or {})
        entry = (cm.get("candidates") or {}).get(cid) or {}
        target = case.target_ready_day
    from equiva.services import governance_svc
    gate = governance_svc.check_release(snap)
    g = gate.result if isinstance(gate.result, dict) else {"allowed": False,
                                                           "blocking_reasons": ["release gates unavailable"]}
    fc = ((entry.get("forecast") or {}).get("result") or {})
    base.update({"candidate_label": cand.label, "configuration_code": cfg.get("configuration_code"),
                 "configuration_revision": cand.configuration_revision})

    # ---- an order already exists for this candidate
    if po is not None:
        ordered = po.payload.get("approved_configuration") or {}
        changed = {k: {"ordered": ordered.get(k), "now_offered": cfg.get(k)} for k in ordered
                   if ordered.get(k) != cfg.get(k)}
        quote_changed = q is not None and po.payload.get("quote_revision") not in (None, q.revision)
        if changed or quote_changed:
            reasons = [f"supplier changed {k} after the order: {v['ordered']} -> {v['now_offered']}"
                       for k, v in changed.items()]
            if quote_changed:
                reasons.append(f"quote revised after the order (rev {po.payload.get('quote_revision')} -> {q.revision})")
            # the order exists: it is amended, never re-drafted or released a second time
            reasons += [r for r in g.get("blocking_reasons", [])
                        if "duplicate release" not in r and "purchase order not drafted" not in r]
            reasons.append(f"Do not place a second order: amend {po.id} only after engineering re-verifies the changed "
                           "unit and the approvals are recorded again; until then do not accept the changed unit.")
            return {**base, "status": "CHANGED_AFTER_ORDER", "ready_to_order": False, "po_id": po.id,
                    "changes_since_order": changed, "blocking_reasons": reasons,
                    "next_steps": _next_steps(reasons), "order": None}
        pkg = _package(base, cfg, qd, vendor, mod, apprs, entry, cm, target, today, fc, ordered_cfg=ordered)
        return {**pkg, "status": "ALREADY_ORDERED", "ready_to_order": False, "po_id": po.id,
                "po_status": po.status, "released_day": po.payload.get("released_day"),
                "note": f"Order {po.id} was already released (simulated) for this configuration - do not order again. "
                        "Use this package to track it and to check the delivery."}

    if not g.get("allowed"):
        reasons = list(g.get("blocking_reasons", []))
        return {**base, "status": "BLOCKED", "ready_to_order": False, "blocking_reasons": reasons,
                "next_steps": _next_steps(reasons), "order": None,
                # timing only (no order lines): how long the open items have before the quote or hold runs out
                "deadlines": _deadlines(today, qd, fc) if q else None,
                "under_consideration": {"supplier": vendor.name if vendor else None,
                                        "quote_id": q.quote_id if q else None,
                                        "quote_revision": q.revision if q else None}}
    pkg = _package(base, cfg, qd, vendor, mod, apprs, entry, cm, target, today, fc)
    return {**pkg, "status": "READY", "ready_to_order": True, "blocking_reasons": []}


def _package(base: dict, cfg: dict, qd: Optional[dict], vendor, mod, apprs, entry: dict, cm: dict,
             target: Optional[int], today: int, fc: dict, ordered_cfg: Optional[dict] = None) -> dict:
    qd = qd or {}
    v = (vendor.payload if vendor else {}) or {}
    res = qd.get("reservation") or {}
    clauses = [f"Supply {qd.get('quantity') or 1} no. configuration {cfg.get('configuration_code')} exactly as quoted "
               f"in {qd.get('quote_id')} rev {qd.get('revision')}: {_spec_line(cfg)}.",
               "Any change to model, impeller, speed, motor rating, voltage, frequency, phases, discharge orientation, "
               "flanges or materials needs the buyer's written approval before manufacture or dispatch; an unapproved "
               "change is grounds to refuse the delivery.",
               "The delivered unit's nameplate must match the configuration above; it will be checked at goods receipt."]
    if res.get("status") == "HOLD_CONFIRMED":
        clauses.append(f"This order is for the unit held under {res.get('reference') or 'the supplier written hold'}"
                       f" (written hold to project day {res.get('hold_until_day')}).")
    if qd.get("lead_time_days_min") is not None:
        clauses.append(f"Delivery {qd['lead_time_days_min']}-{qd.get('lead_time_days_max')} days "
                       f"{qd.get('lead_time_trigger') or 'from PO'}"
                       + (f", to {qd['delivery_destination']}." if qd.get("delivery_destination") else "."))
    open_points = [f"{s['item']}: {s.get('condition_text') or 'qualified'}" for s in qd.get("scope", [])
                   if s.get("inclusion") == "QUALIFIED"]
    open_points += [f"{s['item']}: excluded by the supplier - arrange separately" for s in qd.get("scope", [])
                    if s.get("inclusion") == "EXCLUDED"]
    internal = []
    if mod is not None:
        bits = ([f"Rs {mod.cost_inr:,}"] if mod.cost_inr is not None else []) + \
               ([f"+{mod.extra_days} d"] if mod.extra_days else [])
        internal.append(f"Site modification {mod.type_id} rev {mod.revision}" + (f" ({', '.join(bits)})" if bits else "")
                        + " is part of this substitution; it must be installed before commissioning.")
    for a in apprs:
        if a.kind == ApprovalKind.ENGINEERING_CLEARANCE:
            internal.append(f"Accepted on engineering clearance by {a.actor}: {a.check_id}"
                            + (f" - {a.comments}" if a.comments else ""))
        internal += [f"{a.kind.value.title()} approval condition: {c}" for c in a.outstanding_conditions]
    approved = ordered_cfg or {k: cfg.get(k) for k in SNAPSHOT_FIELDS}
    return {
        **base,
        "order": {
            "supplier": {"vendor_id": qd.get("vendor_id"), "name": vendor.name if vendor else None,
                         "role": v.get("role"), "contact_email": v.get("contact_email"),
                         "provenance": v.get("provenance")},
            "quote": {"quote_id": qd.get("quote_id"), "revision": qd.get("revision"), "rfq_id": qd.get("rfq_id"),
                      "valid_until_day": qd.get("validity_until_day"), "source_message_id": qd.get("source_message_id")},
            "item": {"equipment_tag": base["equipment_tag"], "description": _spec_line(cfg),
                     "configuration_code": cfg.get("configuration_code"),
                     "configuration_revision": base["configuration_revision"], "quantity": qd.get("quantity") or 1,
                     "locked_fields": {k: cfg.get(k) for k in LOCKED if cfg.get(k) is not None}},
            "price": {"unit_price_inr": qd.get("unit_price_inr"), "currency": qd.get("currency"),
                      "tax_basis": qd.get("tax_basis"), "freight_inr": qd.get("freight_inr"),
                      "incoterm": qd.get("incoterm"), "payment_terms": qd.get("payment_terms"),
                      "warranty": qd.get("warranty")},
            "delivery": {"lead_time_days_min": qd.get("lead_time_days_min"),
                         "lead_time_days_max": qd.get("lead_time_days_max"),
                         "trigger": qd.get("lead_time_trigger"), "destination": qd.get("delivery_destination")},
            "reservation": {k: res.get(k) for k in ("status", "hold_until_day", "reference", "note")},
            "scope": [{k: s_.get(k) for k in ("item", "inclusion", "amount_inr", "condition_text")}
                      for s_ in qd.get("scope", [])],
        },
        "po_clauses": clauses,
        "open_points_before_signing": open_points,
        "internal_conditions": internal,
        "deadlines": _deadlines(today, qd, fc),
        "readiness_if_ordered_now": _readiness(entry, target, cm.get("release_day_assumed")),
        "approvals": [{"kind": a.kind.value, "decision": a.decision.value, "actor": a.actor, "role": a.role.value,
                       "configuration_revision": a.configuration_revision, "quote_revision": a.quote_revision,
                       "requirements_revision": a.requirements_revision,
                       "modification_revision": a.modification_revision, "check_id": a.check_id,
                       "comments": a.comments, "at": a.created_at.isoformat()} for a in apprs],
        "goods_receipt": {"approved_configuration": approved,
                          "how": "Read the delivered unit's nameplate (read_nameplate) and call "
                                 "check_delivered_equipment(approved_configuration, nameplate_fields)."},
        "after_order": ["Send any supplier message about this order to process_supplier_reply: Equiva re-verifies a "
                        "changed unit and voids approvals when the change is material.",
                        "Do not accept a delivery whose nameplate does not match approved_configuration."],
        "evidence": (qd.get("evidence") or [])[:5] + (res.get("evidence") or [])[:2],
    }


def render_text(h: dict) -> str:
    """Plain-text view of a handoff (for people and for agents that prefer prose)."""
    lines = [h["label"], "", f"Order handoff - {h['equipment_tag']} - {h['status']}"]
    if h.get("order"):
        o_ = h["order"]
        lines += [f"Supplier: {o_['supplier']['name']} <{o_['supplier']['contact_email']}>",
                  f"Quote: {o_['quote']['quote_id']} rev {o_['quote']['revision']} (valid to day {o_['quote']['valid_until_day']})",
                  f"Item: {o_['item']['description']}", "", "PO clauses:"] + [f"- {c}" for c in h["po_clauses"]]
        d = h["deadlines"]
        lines += ["", f"Decide by day {d['decide_by_day']} ({d['decide_by_basis']}); today day {d['today']}."]
        lines += [f"! {w}" for w in d["warnings"]]
    for r in h.get("blocking_reasons", []):
        lines.append(f"BLOCKED: {r}")
    if h.get("note"):
        lines.append(h["note"])
    return "\n".join(lines)
