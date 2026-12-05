"""Formal submittal documents generated from stored records (board L8, L9). OWNER: Mahak.

- Deviation Notice (L9): AIA A201 §3.12.8 and EJCDC C-700 ¶7.16.A.3 call for deviations to be shown in the submittal
  and in a separate written notice (source checked by Udit's scout, docs/SCOUT.md #3). Built from the submittal
  review and the mandatory engineering failures, each with its specification and submittal citations.
- Substitution Request (L8): the content a standard Section 01 25 00 substitution procedure asks for (docs/SCOUT.md
  #1): why the specified item cannot be provided, a comparison of significant qualities, deviations, changes needed
  to other parts of the work, schedule effect and cost difference.

Both are DRAFTS for a person to review, complete and sign; Equiva never signs or submits them. Nothing is computed
here except look-ups and differences between stored values.
"""
from __future__ import annotations

from typing import Any, Optional

from jinja2 import Environment, FileSystemLoader, select_autoescape

from equiva.config import REPO_ROOT
from equiva.reports import dossier

_env = Environment(loader=FileSystemLoader(str(REPO_ROOT / "equiva" / "reports" / "templates")),
                   autoescape=select_autoescape(["html"]))

CITATION_NOTE = ("Deviations are listed in this separate written notice, as AIA A201 §3.12.8 and EJCDC C-700 ¶7.16.A.3 "
                 "require in addition to the submittal itself (see docs/SCOUT.md).")


def _st(v: Any) -> str:
    return str(v or "").replace("CheckStatus.", "").replace("Classification.", "")


def _cand(d: dict, candidate_id: Optional[str]) -> dict:
    cid = candidate_id or d.get("selected_candidate_id")
    c = next((c for c in d["candidates"] if c["id"] == cid), None)
    if c is None:
        raise KeyError("candidate not found (pass candidate_id, or record a technical recommendation first)")
    return c


def _cite(evs: list[dict]) -> str:
    return "; ".join(f"{e.get('document_title') or e.get('source_type')}" + (f", p.{e['page']}" if e.get("page") else "")
                     for e in evs or []) or "—"


def deviations(c: dict) -> dict:
    """Deviations from the submittal review (DEVIATES), items the submittal does not show (MISSING) and mandatory
    engineering failures (performance does not meet a specified requirement)."""
    sub = (c.get("submittal") or {}).get("lines", [])
    dev = [{"item": l["requirement_key"], "specified": l.get("required"), "submitted": l.get("observed"),
            "declared": l.get("deviation_declared_by_vendor"), "spec_source": _cite(l.get("spec_evidence")),
            "submittal_source": _cite(l.get("submittal_evidence")),
            "fixable_by": l.get("resolvable_by_modification")} for l in sub if l.get("compliance") == "DEVIATES"]
    missing = [{"item": l["requirement_key"], "specified": l.get("required"), "spec_source": _cite(l.get("spec_evidence"))}
               for l in sub if l.get("compliance") == "MISSING"]
    eng = (c.get("engineering") or {}).get("checks", [])
    perf = [{"item": k["requirement_key"], "scenario": k.get("scenario"), "specified": k.get("required"),
             "calculated": k.get("observed"), "message": k.get("message"), "spec_source": _cite(k.get("spec_evidence")),
             "calc": "; ".join(e.get("excerpt") or "" for e in k.get("calc_evidence") or [])}
            for k in eng if _st(k["status"]) == "FAIL" and k.get("mandatory")
            and k["requirement_key"] not in {x["item"] for x in dev}]
    return {"deviations": dev, "missing": missing, "performance": perf,
            "undeclared": [x for x in dev if x["declared"] is False]}


def render_deviation_notice(case_id: str, candidate_id: Optional[str] = None) -> str:
    d = dossier.build(case_id, candidate_id)
    c = _cand(d, candidate_id)
    q = c.get("quote") or {}
    return _env.get_template("deviation_notice.html").render(
        d=d, c=c, quote=q, dv=deviations(c), banner=dossier.BANNER, citation_note=CITATION_NOTE)


# ------------------------------------------------------------------------------------------------ L8

QUALITIES = [  # (label, configuration field, unit)
    ("Manufacturer", "manufacturer", ""), ("Model", "model", ""), ("Configuration", "configuration_code", ""),
    ("Speed", "speed_rpm", "rpm"), ("Impeller", "impeller_mm", "mm"), ("Motor rating", "motor_kw", "kW"),
    ("Supply", None, ""), ("Full-load current", "full_load_current_a", "A"),
    ("Suction / discharge", None, ""), ("Discharge orientation", "discharge_orientation", ""),
    ("Flanges", None, ""), ("Max casing pressure", "max_casing_pressure_kpa", "kPa"),
    ("Shut-off head", "shutoff_head_m", "m"), ("Casing / impeller material", None, ""),
    ("Footprint", "footprint_mm", "mm"), ("Weight", "weight_kg", "kg"),
]


def _q(cfg: dict, label: str, field: Optional[str], unit: str) -> str:
    if label == "Supply":
        return f"{cfg.get('voltage_v') or '—'} V, {cfg.get('frequency_hz') or '—'} Hz, {cfg.get('phases') or '—'} ph"
    if label == "Suction / discharge":
        return f"DN{cfg.get('suction_size_dn') or '—'} / DN{cfg.get('discharge_size_dn') or '—'}"
    if label == "Flanges":
        return f"{cfg.get('flange_standard') or '—'} {cfg.get('flange_pressure_class') or ''}".strip()
    if label == "Casing / impeller material":
        return f"{cfg.get('casing_material') or '—'} / {cfg.get('impeller_material') or '—'}"
    v = cfg.get(field)
    if v is None:
        return "not stated"
    if isinstance(v, (list, tuple)):
        return " x ".join(f"{x:g}" for x in v) + (f" {unit}" if unit else "")
    return f"{v:g} {unit}".strip() if isinstance(v, (int, float)) else str(v)


def _ops(c: dict) -> dict:
    return {op["scenario"]: op for op in (c.get("engineering") or {}).get("operating_points", [])}


TRADE_OF = {"motor_kw": "Electrical", "full_load_current_a": "Electrical", "voltage_v": "Electrical",
            "frequency_hz": "Electrical", "phases": "Electrical", "footprint_mm": "Civil / structural",
            "weight_kg": "Civil / structural", "discharge_orientation": "Mechanical (piping)",
            "discharge_size_dn": "Mechanical (piping)", "suction_size_dn": "Mechanical (piping)",
            "flange_standard": "Mechanical (piping)", "flange_pressure_class": "Mechanical (piping)"}


def coordination(orig: dict, sub: dict, mod: Optional[dict], engineering: Optional[dict] = None) -> list[dict]:
    """Changes or confirmations other trades need, from two angles (board L17):
    - vs the specification: the engineering result's own list (`coordination_impact`, board L10), traced to checks;
    - vs the originally specified product: differences in stated values that other trades designed around (e.g. a
      bigger motor changes cabling even when both meet the spec), for items not already listed above.
    A value not stated on either side is 'to be confirmed', never assumed equal."""
    rows = [dict(r, basis="vs specification") for r in
            (((engineering or {}).get("calculated_values") or {}).get("coordination_impact") or [])]
    covered = {r.get("item") for r in rows}
    for field, trade in TRADE_OF.items():
        if field in covered:
            continue
        a, b = orig.get(field), sub.get(field)
        if a is None and b is None:
            continue
        if a is None or b is None:
            rows.append({"trade": trade, "item": field, "original": a, "substitute": b, "basis": "vs specified product",
                         "action": "to be confirmed: value not stated for "
                                   + ("the specified product" if a is None else "the substitute")})
        elif a != b:
            rows.append({"trade": trade, "item": field, "original": a, "substitute": b, "basis": "vs specified product",
                         "action": "review the work designed around the specified product (value differs)"})
    if mod and mod.get("type_id") not in covered:
        rows.append({"trade": "Mechanical (piping)", "item": mod.get("type_id"), "original": None, "substitute": None,
                     "basis": "modification", "action": "fabricate/install per approved modification; approvals: "
                                                        + "; ".join(mod.get("required_approvals") or [])})
    return rows


def substitution_request(case_id: str, candidate_id: Optional[str] = None) -> dict:
    d = dossier.build(case_id, candidate_id)
    sub = _cand(d, candidate_id)
    orig = next((c for c in d["candidates"] if "originally" in (c.get("label") or "")), None)
    cm_s = sub.get("commercial") or {}
    cm_o = (orig or {}).get("commercial") or {}

    def res(x, k):
        r = (x.get(k) or {})
        return r.get("result") if isinstance(r.get("result"), dict) and r.get("status") != "STUB" else {}
    scen = [s["name"] for s in d["scenarios"]]
    perf = []
    for s in d["scenarios"]:
        oo, so = _ops(orig or {}).get(s["name"]), _ops(sub).get(s["name"])
        perf.append({"scenario": s["name"], "allowed": f"{s['q_min']}–{s['q_max']} m³/h",
                     "original": None if not oo or oo.get("q_m3h") is None else round(oo["q_m3h"], 2),
                     "original_status": _st((oo or {}).get("status")),
                     "substitute": None if not so or so.get("q_m3h") is None else round(so["q_m3h"], 2),
                     "substitute_status": _st((so or {}).get("status"))})
    ic_s, ic_o = res(cm_s, "installed_cost"), res(cm_o, "installed_cost")
    rd_s, rd_o = res(cm_s, "readiness"), res(cm_o, "readiness")
    fc_s = res(cm_s, "forecast")
    oq = (orig or {}).get("quote") or {}
    return {
        "d": d, "orig": orig, "sub": sub, "scenarios": scen, "performance": perf,
        "qualities": [{"label": lab, "original": _q((orig or {}).get("configuration") or {}, lab, f, u),
                       "substitute": _q(sub["configuration"], lab, f, u)} for lab, f, u in QUALITIES],
        "warranty": {"original": oq.get("warranty"), "substitute": (sub.get("quote") or {}).get("warranty")},
        "lead": {"original": oq and f"{oq.get('lead_time_days_min')}–{oq.get('lead_time_days_max')} d {oq.get('lead_time_trigger') or ''}",
                 "substitute": sub.get("quote") and f"{sub['quote'].get('lead_time_days_min')}–{sub['quote'].get('lead_time_days_max')} d {sub['quote'].get('lead_time_trigger') or ''}"},
        "dv": deviations(sub),
        "coordination": coordination((orig or {}).get("configuration") or {}, sub["configuration"], sub.get("modification"),
                                     sub.get("engineering")),
        "schedule": {"target": d["case"]["target_ready_day"], "original": rd_o.get("ready_day"),
                     "substitute": rd_s.get("ready_day"), "p10": fc_s.get("p10_ready_day"),
                     "p50": fc_s.get("p50_ready_day"), "p90": fc_s.get("p90_ready_day"),
                     "prob": fc_s.get("prob_ready_by_target")},
        "cost": {"original": ic_o.get("installed_total_inr"), "substitute": ic_s.get("installed_total_inr"),
                 "modification": (sub.get("modification") or {}).get("cost_inr"),
                 "unknown": ic_s.get("unknown_components") or []},
        "banner": dossier.BANNER,
    }


def render_substitution_request(case_id: str, candidate_id: Optional[str] = None) -> str:
    return _env.get_template("substitution_request.html").render(**substitution_request(case_id, candidate_id))
