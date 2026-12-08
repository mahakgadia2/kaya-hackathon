"""SWGR-1 on the website: the synthetic low-voltage switchboard case, screened the way JUDGES.md runs it.

Read-only and deterministic (no model, no database): for each candidate A/B/C it calls Udit's
`screen_substitution` on the synthetic spec, datasheet and project data in data/demo/swgr1/, the vendor
prequalification for the supplier assigned in the hand-off inputs (as of 2026-12-08, for stable output) and the
cited market lead-time prior. Every value shown on the page comes from those tool outputs or from the labelled
synthetic quote file; nothing is computed here except display grouping.
"""
from __future__ import annotations

import json
from functools import lru_cache

from equiva.config import REPO_ROOT

D = REPO_ROOT / "data" / "demo" / "swgr1"
FILES = {"A": "SWGR1_A_DEMO-MFR-ALPHA.pdf", "B": "SWGR1_B_DEMO-MFR-BRAVO.pdf", "C": "SWGR1_C_DEMO-MFR-CHARLIE.pdf"}
AS_OF = "2026-12-08"
HANDOFF_DOC = "https://github.com/mahakgadia2/kaya-hackathon/blob/main/docs/SWGR1_HANDOFF.md"


def _check(c: dict) -> dict:
    return {k: c.get(k) for k in ("requirement_key", "category", "scenario", "status", "required", "observed", "message",
                                  "mandatory", "resolvable_by_modification")}


@lru_cache(maxsize=1)
def build() -> dict:
    from equiva.services.commercial_svc import leadtime_prior, prequalify_vendor
    from equiva.services.screening_svc import screen_substitution

    inputs = json.loads((D / "swgr1_handoff_inputs.json").read_text(encoding="utf-8"))
    spec = str(D / "SWGR1_spec_section_26_24_13.pdf")
    project = str(D / "swgr1_project_data.json")
    out, system = [], None
    for key, fname in FILES.items():
        r = screen_substitution(spec, datasheet_path=str(D / fname), project_data_path=project)
        res = r.result or {}
        system = system or res.get("system_model")
        cfg = res.get("configuration") or {}
        checks = [_check(c) for c in (res.get("engineering_result") or {}).get("checks", [])]
        blocking = list(dict.fromkeys(f.business_message for f in r.findings if f.severity == "blocking"))
        sup = inputs["suppliers"].get(key) or {}
        pq = None
        if sup:
            p = prequalify_vendor(sup["vendor_name"], records_path=str(REPO_ROOT / sup["records_path"]), as_of=AS_OF)
            pr = p.result or {}
            pq = {"vendor_name": sup["vendor_name"], "overall": pr.get("overall"),
                  "checks": [{"check": c.get("check"), "status": c.get("status"), "reasons": c.get("reasons", [])[:2]}
                             for c in pr.get("checks", [])]}
        out.append({
            "key": key, "verdict": res.get("verdict"), "plain_summary": res.get("plain_summary"),
            "configuration": {k: cfg.get(k) for k in ("manufacturer", "model", "bus_rating_a", "main_breaker_a",
                                                       "main_breaker_100pct_rated", "short_circuit_rating_ka",
                                                       "rated_voltage_v", "enclosure", "cable_entry")},
            "blocking": blocking, "checks": checks, "repair": res.get("repair"),
            "quote": inputs["quotes"].get(key), "supplier": pq,
            "ms": round(r.execution_time_ms or 0, 1),
        })
    lt = leadtime_prior("lv_switchgear")
    prior = {"status": lt.status.value if hasattr(lt.status, "value") else str(lt.status),
             "message": lt.findings[0].business_message if lt.findings else None,
             "source": lt.evidence[0].file_or_url if lt.evidence else None,
             "result": lt.result}
    sm = system or {}
    return {
        "label": "SYNTHETIC demo case SWGR-1: every company, price and lead time here is invented and labelled; no real "
                 "supplier was contacted. Engineering verdicts come from deterministic checks, not from a model.",
        "requirements": {k: sm.get(k) for k in ("tag", "nominal_voltage_v", "required_bus_a", "required_sccr_ka",
                                                 "enclosure_required", "cable_entry_required", "phases", "frequency_hz")},
        "target_day": inputs.get("target_day"),
        "candidates": out,
        "leadtime_prior": prior,
        "handoff_doc": HANDOFF_DOC,
        "revision_2": inputs.get("revision_2"),
    }
