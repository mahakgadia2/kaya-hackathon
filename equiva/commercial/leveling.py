"""Bid leveling (spec §23): common scope matrix, plugs for excluded scope, rule-based condition flags,
leveled totals and an award recommendation restricted to technically viable candidates."""
from __future__ import annotations

import re
from typing import Optional

from equiva.commercial.installed import load_plugs, scope_costs, scope_status
from equiva.schemas import Classification, QuoteRevision

VIABLE = {Classification.DIRECT_EQUIVALENT, Classification.CONDITIONAL_EQUIVALENT}
SHORT_VALIDITY_DAYS = 7
MAX_ADVANCE_PCT = 50


def condition_flags(q: QuoteRevision, current_day: int = 0) -> list[dict]:
    flags: list[dict] = []

    def add(code: str, msg: str, severity: str = "warning"):
        flags.append({"code": code, "severity": severity, "message": msg})

    if q.validity_until_day is None:
        add("VALIDITY_UNKNOWN", "Quote validity not stated")
    elif q.validity_until_day < current_day:
        add("EXPIRED", f"Quote expired on day {q.validity_until_day} (today is day {current_day})", "blocking")
    elif q.validity_until_day - current_day < SHORT_VALIDITY_DAYS:
        add("SHORT_VALIDITY", f"Quote valid only until day {q.validity_until_day} "
                              f"({q.validity_until_day - current_day} days left)")
    texts = [s.condition_text for s in q.scope if s.condition_text] + list(q.technical_exceptions) + \
        [q.lead_time_trigger or "", q.payment_terms or ""]
    if any("subject to" in t.lower() for t in texts):
        add("SUBJECT_TO", "Offer contains 'subject to' conditions: "
                          + "; ".join(t for t in texts if "subject to" in t.lower()))
    if any(re.search(r"escalat|price variation|pvc", t, re.I) for t in texts):
        add("ESCALATION", "Price escalation / variation clause present")
    if q.payment_terms:
        m = re.search(r"(\d{1,3})\s*%\s*advance", q.payment_terms, re.I)
        if m and int(m.group(1)) > MAX_ADVANCE_PCT:
            add("HIGH_ADVANCE", f"{m.group(1)}% advance payment requested (> {MAX_ADVANCE_PCT}%)")
    else:
        add("PAYMENT_TERMS_MISSING", "Payment terms not stated")
    trig = (q.lead_time_trigger or "").strip().lower()
    if not trig:
        add("TRIGGER_UNKNOWN", "Lead-time trigger not stated (from PO? from drawing approval?)")
    elif trig != "from po":
        add("LEAD_TIME_TRIGGER", f"Lead time counts {q.lead_time_trigger}, not from PO — adds approval time")
    if not q.tax_basis:
        add("TAX_BASIS_MISSING", "Tax basis (GST inclusive/exclusive) not stated")
    if q.currency.upper() != "INR":
        add("CURRENCY", f"Quoted in {q.currency}; FX rate and source needed")
    if q.unit_price_inr is None:
        add("PRICE_MISSING", "Unit price not stated — cannot be leveled", "blocking")
    if q.lead_time_days_min is None and q.lead_time_days_max is None:
        add("LEAD_TIME_MISSING", "Lead time not stated — readiness unknown", "blocking")
    if q.contradictions:
        add("CONTRADICTIONS", "Contradictory terms: " + "; ".join(q.contradictions))
    return flags


def level(quotes: list[QuoteRevision], technical_status: dict[str, Classification], current_day: int = 0,
          plugs: Optional[dict] = None) -> dict:
    plugs = plugs if plugs is not None else load_plugs()
    required = plugs.get("required_scope", [])
    matrix = {item: {q.candidate_id: scope_status(q, item)[0].value for q in quotes} for item in required}
    leveled, assumptions = [], []
    for q in quotes:
        qty = q.quantity or 1
        quoted = None if q.unit_price_inr is None else q.unit_price_inr * qty
        priced, plug_total, plug_lines, a = scope_costs(q, plugs)
        assumptions += [f"{q.candidate_id}: {x}" for x in a]
        flags = condition_flags(q, current_day)
        total = None if quoted is None or q.currency.upper() != "INR" else quoted + priced + plug_total
        leveled.append({"candidate_id": q.candidate_id, "vendor_id": q.vendor_id, "quote_id": q.quote_id,
                        "quote_revision": q.revision, "quoted_total": quoted, "priced_extras": priced,
                        "plugs": plug_lines, "plug_total": plug_total, "leveled_total": total,
                        "hidden_cost_inr": plug_total, "condition_flags": flags,
                        "technical_status": (technical_status.get(q.candidate_id).value
                                             if technical_status.get(q.candidate_id) else None)})
    cheapest_quoted = min((r for r in leveled if r["quoted_total"] is not None), key=lambda r: r["quoted_total"],
                          default=None)
    excluded, eligible = [], []
    for r in leveled:
        cls = technical_status.get(r["candidate_id"])
        blocking = [f["message"] for f in r["condition_flags"] if f["severity"] == "blocking"]
        if cls is None:
            excluded.append({"candidate_id": r["candidate_id"], "reason": "No technical verification result"})
        elif cls not in VIABLE:
            reason = f"Technically {cls.value}"
            if cheapest_quoted is r:
                reason += " — cheapest quoted but not viable"
            excluded.append({"candidate_id": r["candidate_id"], "reason": reason})
        elif blocking or r["leveled_total"] is None:
            excluded.append({"candidate_id": r["candidate_id"],
                             "reason": "; ".join(blocking) or "leveled total unknown"})
        else:
            eligible.append(r)
    award = None
    if eligible:
        best = min(eligible, key=lambda r: r["leveled_total"])
        reasons = [f"Lowest leveled total among technically viable bids: INR {best['leveled_total']:,}"]
        if best["plug_total"]:
            reasons.append(f"Includes INR {best['plug_total']:,} of plugs for excluded scope")
        if best["technical_status"] == Classification.CONDITIONAL_EQUIVALENT.value:
            reasons.append("Technically CONDITIONAL: award only after the listed conditions/approvals are met")
        for other in eligible:
            if other is not best:
                reasons.append(f"{other['candidate_id']} leveled at INR {other['leveled_total']:,} "
                               f"(+{other['leveled_total'] - best['leveled_total']:,})")
        warn = [f["message"] for f in best["condition_flags"]]
        if warn:
            reasons.append("Open commercial conditions: " + "; ".join(warn))
        award = {"candidate_id": best["candidate_id"], "reasons": reasons}
    for r in leveled:
        if r["plug_total"] and r["quoted_total"] is not None:
            assumptions.append(f"{r['candidate_id']}: quoted INR {r['quoted_total']:,} hides INR "
                               f"{r['plug_total']:,} of excluded scope")
    return {"scope_matrix": matrix, "leveled": leveled,
            "award": {**(award or {"candidate_id": None, "reasons": ["No technically viable, valid bid"]}),
                      "excluded": excluded},
            "assumptions": assumptions,
            "note": "Award considers price only after engineering viability; readiness is ranked separately "
                    "(rank_substitutions)."}
