"""One-page substitution memo (manager-facing) and Excel export. OWNER: Mahak.

Both are built only from persisted records via dossier.build(); nothing is computed here except formatting and
simple look-ups. Every number shown traces back to a deterministic specialist output stored in the database.
"""
from __future__ import annotations

import io
from typing import Any, Optional

from jinja2 import Environment, FileSystemLoader, select_autoescape

from equiva.config import REPO_ROOT
from equiva.reports import dossier

PLAIN = {
    "DIRECT_EQUIVALENT": "Works in the real system in every scenario checked",
    "CONDITIONAL_EQUIVALENT": "Can work, only with the listed modification, evidence and approvals",
    "INCOMPATIBLE": "Will not work in the real system",
    "INSUFFICIENT_EVIDENCE": "Cannot be judged yet: critical data missing",
}

# Text from documents and supplier e-mail is untrusted: anything that Excel could treat as a formula or DDE call
# is stored as plain text (the characters are kept exactly).
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

_env = Environment(loader=FileSystemLoader(str(REPO_ROOT / "equiva" / "reports" / "templates")),
                   autoescape=select_autoescape(["html"]))


def _cls(v: Optional[str]) -> Optional[str]:
    return v.replace("Classification.", "") if isinstance(v, str) else v


def _res(tool: Optional[dict]) -> dict:
    if not tool or tool.get("status") == "STUB" or not isinstance(tool.get("result"), dict):
        return {}
    return tool["result"]


def _options(d: dict) -> list[dict]:
    """One row per quoted (or originally specified) candidate."""
    out = []
    for c in d["candidates"]:
        if not c["quote"] and "originally" not in (c["label"] or ""):
            continue
        cm = c.get("commercial") or {}
        ic, rd, fc = _res(cm.get("installed_cost")), _res(cm.get("readiness")), _res(cm.get("forecast"))
        cls = _cls(c["classification"])
        ops = {op["scenario"]: op for op in (c["engineering"] or {}).get("operating_points", [])}
        out.append({
            "id": c["id"], "label": c["label"], "model": c["configuration"]["model"],
            "manufacturer": c["configuration"]["manufacturer"],
            "configuration_code": c["configuration"]["configuration_code"], "revision": c["configuration_revision"],
            "classification": cls, "plain": PLAIN.get(cls, ""),
            "viable": cls in ("DIRECT_EQUIVALENT", "CONDITIONAL_EQUIVALENT"),
            "price": (c["quote"] or {}).get("unit_price_inr"),
            "lead": (c["quote"] or {}) and f"{c['quote'].get('lead_time_days_min')}–{c['quote'].get('lead_time_days_max')} d "
                                            f"{c['quote'].get('lead_time_trigger') or ''}".strip(),
            "reservation": _reservation((c["quote"] or {}).get("reservation"), d["project"]["sim_day"]),
            "installed": ic.get("installed_total_inr"), "unknown_costs": ic.get("unknown_components") or [],
            "lifecycle": ic.get("lifecycle_undiscounted_inr"),
            "ready_day": rd.get("ready_day"), "p10": fc.get("p10_ready_day"), "p50": fc.get("p50_ready_day"),
            "p90": fc.get("p90_ready_day"), "prob_by_target": fc.get("prob_ready_by_target"),
            "slow_driver": _slow_driver(fc),
            "ops": ops, "modification": c["modification"],
        })
    return out


def _reservation(r: Optional[dict], today: int) -> str:
    """L29: say plainly whether the unit is actually held. Reported stock is not a reservation."""
    r = r or {}
    st = r.get("status") or "NONE"
    if st == "NONE":
        return ""
    if st == "HOLD_CONFIRMED":
        until = r.get("hold_until_day")
        return (f"written hold to day {until}" + (f" ({r['reference']})" if r.get("reference") else "")
                + (" - EXPIRED" if until is not None and until < today else ""))
    return r.get("note") or st.replace("_", " ").lower()


def _slow_driver(fc: dict) -> Optional[dict]:
    """The stage that most lengthens the slowest 10 % of simulated runs (forecast_readiness.slow_case_drivers)."""
    rows = [r for r in fc.get("slow_case_drivers") or []
            if r.get("share_of_slow_runs", 0) >= 0.5 and r.get("mean_days_slow", 0) > r.get("mean_days_all", 0)]
    return max(rows, key=lambda r: r["mean_days_slow"] - r["mean_days_all"]) if rows else None


def _findings(c: dict) -> list[str]:
    tool = (c.get("engineering_tool") or {})
    msgs = [f.get("business_message") or f.get("message") for f in tool.get("findings", [])
            if f.get("severity") in ("blocking", "warning")]
    return [m for m in dict.fromkeys(msgs) if m][:8]


def memo_context(case_id: str, candidate_id: Optional[str] = None) -> dict:
    d = dossier.build(case_id, candidate_id)
    sel_id = d["selected_candidate_id"]
    opts = _options(d)
    sel = next((o for o in opts if o["id"] == sel_id), None)
    if sel is None:   # no recommendation yet: show the top-ranked viable option, labelled as such
        ranked = ((d.get("ranking") or {}).get("result") or {}).get("ranked") or []
        top = ranked[0]["candidate_id"] if ranked else None
        sel = next((o for o in opts if o["id"] == top), None)
    cand = next((c for c in d["candidates"] if sel and c["id"] == sel["id"]), None)
    target = d["case"]["target_ready_day"]
    baseline = next((o for o in opts if "originally" in (o["label"] or "")), None)
    approvals = [a for a in d["approvals"] if a["decision"] != "VOIDED"]
    gate = ((d.get("release_gate") or {}).get("result") or {})
    lv = ((d.get("leveling") or {}).get("result") or {})
    return {
        "d": d, "options": opts, "sel": sel, "cand": cand, "baseline": baseline, "target": target,
        "recommended": bool(d["selected_candidate_id"]), "findings": _findings(cand) if cand else [],
        "required_approvals": (sel or {}).get("modification", {}) and sel["modification"].get("required_approvals") or [],
        "approvals": approvals, "gate": gate, "award": lv.get("award"),
        "excluded": (lv.get("award") or {}).get("excluded", []),
        "banner": dossier.BANNER, "handoff": _handoff(case_id, sel),
    }


def _handoff(case_id: str, sel: Optional[dict]) -> Optional[dict]:
    """Decision timing and order status for the memo, from the same package the buying agent receives (L35)."""
    if not sel:
        return None
    from equiva.reports import handoff
    h = handoff.build(case_id, sel["id"])
    d = h.get("deadlines") or {}
    return {"status": h["status"], "decide_by_day": d.get("decide_by_day"), "basis": d.get("decide_by_basis"),
            "warnings": d.get("warnings") or [], "today": h["today"],
            "blocking": len(h.get("blocking_reasons") or []), "po_id": h.get("po_id")}


def render_memo(case_id: str, candidate_id: Optional[str] = None) -> str:
    return _env.get_template("memo.html").render(**memo_context(case_id, candidate_id))


# ------------------------------------------------------------------------------------------------ Excel

def export_xlsx(case_id: str, candidate_id: Optional[str] = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    ctx = memo_context(case_id, candidate_id)
    d = ctx["d"]
    wb = Workbook()
    head = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="14212D")
    fills = {"PASS": "E7F5EE", "COMPLIES": "E7F5EE", "INCLUDED": "E7F5EE", "FAIL": "FDECEA", "DEVIATES": "FDECEA",
             "EXCLUDED": "FDECEA", "UNKNOWN": "FFF5DB", "MISSING": "FFF5DB", "QUALIFIED": "FFF5DB",
             "NOT_MENTIONED": "FFF5DB"}

    def sheet(ws, title: str, headers: list[str], rows: list[list[Any]], status_col: Optional[int] = None,
              note: Optional[str] = None):
        ws.title = title[:31]
        r0 = 1
        if note:
            ws.cell(row=1, column=1, value=note).font = Font(italic=True, color="7A5A00")
            r0 = 3
        for j, h in enumerate(headers, 1):
            c = ws.cell(row=r0, column=j, value=h)
            c.font, c.fill = head, head_fill
        for i, row in enumerate(rows, r0 + 1):
            for j, v in enumerate(row, 1):
                c = ws.cell(row=i, column=j, value=v)
                if isinstance(v, str) and v[:1] in FORMULA_PREFIXES:
                    c.data_type = "s"   # supplier text is never a live formula (CSV/formula injection)
                c.alignment = Alignment(wrap_text=True, vertical="top")
                if status_col is not None and j == status_col and isinstance(v, str) and v in fills:
                    c.fill = PatternFill("solid", fgColor=fills[v])
        for j, h in enumerate(headers, 1):
            width = max([len(str(h))] + [min(len(str(r[j - 1] or "")), 60) for r in rows if len(r) >= j]) + 2
            ws.column_dimensions[get_column_letter(j)].width = min(max(width, 10), 62)
        ws.freeze_panes = ws.cell(row=r0 + 1, column=1)

    def ev(evs: list[dict]) -> str:
        return "; ".join(f"{e.get('document_title') or e.get('source_type')}"
                         + (f" p.{e['page']}" if e.get("page") else "") for e in evs or [])

    # 1 options
    rows = [[o["label"], o["manufacturer"], o["model"], o["configuration_code"], o["revision"], o["classification"],
             o["plain"], o["price"], o["installed"] if o["viable"] else None, ", ".join(o["unknown_costs"]),
             o["lead"], o["reservation"], o["ready_day"] if o["viable"] else None, o["p10"], o["p50"], o["p90"],
             o["prob_by_target"], o["lifecycle"] if o["viable"] else None]
            + [round(o["ops"][s["name"]]["q_m3h"], 2) if s["name"] in o["ops"] and o["ops"][s["name"]]["q_m3h"] is not None
               else None for s in d["scenarios"]] for o in ctx["options"]]
    sheet(wb.active, "Options", ["Option", "Manufacturer", "Model", "Configuration code", "Config rev", "Classification",
                                 "In plain words", "Quoted price (INR)", "Installed cost (INR)", "Unknown cost items",
                                 "Quoted lead time", "Reservation", "Ready day (point)", "Ready P10", "Ready P50", "Ready P90",
                                 f"P(ready by day {ctx['target']})", "Lifecycle 10 y undiscounted (INR)"]
          + [f"Flow {s['name']} ({s['q_min']}-{s['q_max']}) m3/h" for s in d["scenarios"]], rows, status_col=None,
          note=ctx["banner"])

    # 2 compliance matrix (selected / top option)
    cand = ctx["cand"]
    checks = ((cand or {}).get("engineering") or {}).get("checks", [])
    rows = [[k["requirement_key"], k["category"], k.get("scenario") or "", "yes" if k["mandatory"] else "no",
             k.get("required") or "", k.get("observed") or "", k.get("margin"),
             str(k["status"]).replace("CheckStatus.", ""), k["message"], ev(k.get("spec_evidence")),
             ev(k.get("submittal_evidence")), "; ".join(e.get("excerpt") or "" for e in k.get("calc_evidence") or [])]
            for k in checks]
    ws = wb.create_sheet()
    sheet(ws, f"Compliance {cand['label'] if cand else ''}".strip(),
          ["Check", "Category", "Scenario", "Mandatory", "Required", "Observed", "Margin", "Status", "Finding",
           "Spec source", "Submittal source", "Calculation"], rows, status_col=8)

    # 3 submittal review, every candidate
    rows = []
    for c in d["candidates"]:
        for l in ((c.get("submittal") or {}).get("lines") or []):
            dec = l.get("deviation_declared_by_vendor")
            rows.append([c["label"], l["requirement_key"], l.get("required"), l.get("observed") or "",
                         l.get("compliance"), "" if dec is None else ("yes" if dec else "NO"),
                         ev(l.get("spec_evidence")), ev(l.get("submittal_evidence"))])
    sheet(wb.create_sheet(), "Submittal review", ["Option", "Item", "Specification", "Submittal", "Status",
                                                  "Declared by vendor", "Spec source", "Submittal source"],
          rows, status_col=5)

    # 4 bid leveling
    lv = ((d.get("leveling") or {}).get("result") or {})
    labels = {c["id"]: c["label"] for c in d["candidates"]}
    ids = list(next(iter(lv.get("scope_matrix", {}).values()), {}).keys())
    rows = [[item] + [row.get(i) for i in ids] for item, row in (lv.get("scope_matrix") or {}).items()]
    ws = wb.create_sheet()
    sheet(ws, "Bid leveling - scope", ["Scope item"] + [labels.get(i, i) for i in ids], rows, status_col=None)
    for r in ws.iter_rows(min_row=2):
        for c in r[1:]:
            if isinstance(c.value, str) and c.value in fills:
                c.fill = PatternFill("solid", fgColor=fills[c.value])
    rows = [[labels.get(l["candidate_id"], l["candidate_id"]), l.get("technical_status"), l.get("quoted_total"),
             l.get("priced_extras"), l.get("plug_total"),
             "; ".join(f"{p['item']} {p['inclusion'].lower()}: INR {p['plug_inr']:,} ({p.get('basis', '')})"
                       for p in l.get("plugs", []) if p.get("plug_inr") is not None),
             l.get("leveled_total"), "; ".join(f"[{f['severity']}] {f['message']}" for f in l.get("condition_flags", []))]
            for l in lv.get("leveled", [])]
    award = lv.get("award") or {}
    rows.append([])
    rows.append(["Award", labels.get(award.get("candidate_id"), award.get("candidate_id")), None, None, None,
                 "; ".join(award.get("reasons", [])), None,
                 "; ".join(f"{labels.get(x['candidate_id'], x['candidate_id'])}: {x['reason']}" for x in award.get("excluded", []))])
    sheet(wb.create_sheet(), "Bid leveling - totals",
          ["Bid", "Technical status", "Quoted total (INR)", "Priced extras (INR)", "Plugs (INR)",
           "Plug lines (ENGINEERING_ASSUMPTION)", "Leveled total (INR)", "Conditions flagged"], rows)

    # 5 approvals
    rows = [[a["kind"], a["decision"], a["actor"], a["role"], labels.get(a.get("candidate_id"), a.get("candidate_id")),
             a.get("configuration_revision"), a.get("quote_revision"), a.get("requirements_revision"),
             a.get("modification_revision"), a.get("check_id") or "", a.get("comments") or "",
             a.get("voided_reason") or "", a.get("created_at")] for a in d["approvals"]]
    sheet(wb.create_sheet(), "Approvals", ["Kind", "Decision", "By", "Role", "Option", "Config rev", "Quote rev",
                                           "Requirements rev", "Modification rev", "Check", "Comments",
                                           "Voided because", "When (UTC)"], rows, status_col=2)

    # 6 requirements with sources
    rows = [[r["label"], r["key"], r.get("value"), r.get("unit") or "", "mandatory" if r["mandatory"] else "preferred",
             ev(r.get("evidence")), r.get("ambiguity") or "", r.get("conflict") or ""] for r in d["requirements"]]
    sheet(wb.create_sheet(), "Requirements", ["Requirement", "Key", "Value", "Unit", "Type", "Source", "Ambiguity",
                                              "Revision conflict"], rows)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
