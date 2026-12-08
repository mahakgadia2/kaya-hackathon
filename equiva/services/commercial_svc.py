"""Commercial & schedule specialist tools (Agent 5). OWNER: engineering teammate (Udityt0989).

Stateless; inputs are full models. Technical status is an INPUT here and is never overridden by price.
All numbers come from equiva/commercial/* (deterministic). No LLM is used (model_used=None).
"""
from __future__ import annotations

from typing import Optional

from equiva.commercial import forecast as fc
from equiva.commercial import leadtime_priors as lp
from equiva.commercial.installed import installed_cost, load_plugs
from equiva.commercial.leveling import condition_flags, level
from equiva.commercial.lifecycle import lifecycle_cost
from equiva.commercial.prequalify import PrequalPolicy, VendorRecord, parse_date, prequalify
from equiva.commercial.ranking import rank
from equiva.commercial.schedule import ScheduleError, compute_schedule
from equiva.engineering import confidence
from equiva.schemas import (Classification, DataProvenance, EvidenceReference, Finding, ModificationPlan,
                            QuoteRevision, ScheduleActivity, ToolResponse, ToolStatus)
from equiva.services._common import timed

READINESS_NOTE = "Equipment readiness only — not a claim about overall project delay."


def _quote_quality(quotes: list[QuoteRevision], unknown: bool) -> confidence.EvidenceQuality:
    prov = quotes[0].provenance if quotes else DataProvenance.SYNTHETIC_DEMO
    return confidence.score({"source_authority": 0.5, "completeness": 0.0 if unknown else 1.0,
                             "extraction_verification": 0.5, "configuration_consistency": 1.0,
                             "model_applicability": 1.0, "known_uncertainty": 1.0}, provenance=prov)


def _error(tool: str, msg: str, candidate_id: Optional[str] = None) -> ToolResponse:
    return ToolResponse(tool_name=tool, candidate_id=candidate_id, status=ToolStatus.NEEDS_HUMAN, errors=[msg],
                        missing_information=[msg], requires_human_review=True, model_used=None)


def level_bids(quotes: list[QuoteRevision], technical_status: dict[str, Classification],
               current_day: int = 0, plugs_path: Optional[str] = None) -> ToolResponse:
    """Bid leveling. result = {"scope_matrix": {item: {candidate_id: ScopeInclusion}},
    "leveled": [{candidate_id, quoted_total, plugs: [...], leveled_total, condition_flags: [...]}],
    "award": {"candidate_id", "reasons": [...], "excluded": [{candidate_id, reason}]}}"""
    t: dict = {}
    with timed(t):
        r = level(quotes, technical_status, current_day, load_plugs(plugs_path))
    findings = []
    for row in r["leveled"]:
        if row["plug_total"]:
            findings.append(Finding(severity="warning",
                                    message=f"{row['candidate_id']}: excluded scope plugged at INR {row['plug_total']:,}",
                                    business_message=f"{row['candidate_id']}'s quote of INR {row['quoted_total']:,} "
                                                     f"leaves out items worth about INR {row['plug_total']:,} "
                                                     f"(freight, unloading, commissioning…), so its real cost is "
                                                     f"INR {row['leveled_total']:,}." if row['leveled_total'] else
                                                     "Quote leaves out required scope."))
        for f in row["condition_flags"]:
            findings.append(Finding(severity="blocking" if f["severity"] == "blocking" else "info",
                                    message=f"{row['candidate_id']}: {f['code']} — {f['message']}"))
    for e in r["award"]["excluded"]:
        findings.append(Finding(severity="warning", message=f"{e['candidate_id']} excluded from award: {e['reason']}",
                                business_message=f"{e['candidate_id']} cannot be awarded: {e['reason']}."))
    unknown = any(row["leveled_total"] is None for row in r["leveled"])
    q = _quote_quality(quotes, unknown)
    return ToolResponse(
        tool_name="level_bids", status=ToolStatus.PARTIAL if unknown else ToolStatus.OK, result=r,
        findings=findings,
        calculated_values={f"leveled_total[{row['candidate_id']}]": row["leveled_total"] for row in r["leveled"]},
        evidence=[e for qq in quotes for e in qq.evidence], confidence_score=q.score,
        assumptions=r["assumptions"] + [r["note"]],
        missing_information=[f"{row['candidate_id']}: leveled total unknown" for row in r["leveled"]
                             if row["leveled_total"] is None],
        requires_human_review=True, execution_time_ms=t["ms"], model_used=None)


def compare_quotations(quotes: list[QuoteRevision], technical_status: dict[str, Classification],
                       current_day: int = 0) -> ToolResponse:
    """Normalised side-by-side (price, freight, tax basis, availability kind, lead range, validity, warranty)."""
    t: dict = {}
    with timed(t):
        rows = []
        for q in quotes:
            cls = technical_status.get(q.candidate_id)
            rows.append({"candidate_id": q.candidate_id, "vendor_id": q.vendor_id, "quote_revision": q.revision,
                         "configuration_code": q.configuration_code,
                         "technical_status": cls.value if cls else None,
                         "unit_price_inr": q.unit_price_inr, "quantity": q.quantity, "currency": q.currency,
                         "tax_basis": q.tax_basis, "freight_inr": q.freight_inr, "incoterm": q.incoterm,
                         "availability": q.availability.value, "lead_time_days": [q.lead_time_days_min,
                                                                                  q.lead_time_days_max],
                         "lead_time_trigger": q.lead_time_trigger, "validity_until_day": q.validity_until_day,
                         "valid_today": None if q.validity_until_day is None else q.validity_until_day >= current_day,
                         "payment_terms": q.payment_terms, "warranty": q.warranty,
                         "missing_fields": q.missing_fields, "condition_flags": condition_flags(q, current_day)})
    missing = [f"{r['candidate_id']}: {m}" for r in rows for m in r["missing_fields"]]
    missing += [f"{r['candidate_id']}: unit price not stated" for r in rows if r["unit_price_inr"] is None]
    missing += [f"{r['candidate_id']}: lead time not stated" for r in rows if r["lead_time_days"] == [None, None]]
    return ToolResponse(tool_name="compare_quotations", status=ToolStatus.PARTIAL if missing else ToolStatus.OK,
                        result={"rows": rows, "current_day": current_day},
                        findings=[Finding(severity="blocking", message=f"{r['candidate_id']}: quote expired",
                                          business_message=f"{r['candidate_id']}'s quote has expired; ask the vendor "
                                                           "to revalidate before ordering.")
                                  for r in rows if r["valid_today"] is False],
                        evidence=[e for q in quotes for e in q.evidence], missing_information=missing,
                        assumptions=["Availability kinds are kept distinct: stock / build-to-order / quoted lead time "
                                     "are supplier assertions, not confirmed deliveries"],
                        requires_human_review=bool(missing), execution_time_ms=t["ms"], model_used=None)


def calculate_installed_cost(quote: QuoteRevision, modification: Optional[ModificationPlan] = None,
                             installation_and_commissioning_inr: Optional[int] = None,
                             annual_energy_kwh: Optional[float] = None,
                             electrical_kw_by_scenario: Optional[dict[str, float]] = None,
                             annual_hours_by_scenario: Optional[dict[str, float]] = None,
                             electricity_inr_per_kwh: Optional[float] = None,
                             discount_rate: Optional[float] = None,
                             evaluation_years: Optional[int] = None,
                             plugs_path: Optional[str] = None) -> ToolResponse:
    """result = CostBreakdown. Unknown components stay unknown (installed_total_inr=None).
    plugs_path: scope plug file for excluded required scope (default: the pump demo's data/demo/scope_plugs.json;
    data/demo/swgr1/swgr1_scope_plugs.json for the switchgear demo).
    Lifecycle energy: pass electrical_kw_by_scenario + annual_hours_by_scenario (from verify_candidate's
    calculated_values / the scenarios), or a precomputed annual_energy_kwh, plus tariff, rate and years."""
    t: dict = {}
    with timed(t):
        cb = installed_cost(quote, modification, installation_and_commissioning_inr,
                            plugs=load_plugs(plugs_path) if plugs_path else None)
        lc_assumptions: list[str] = []
        missing = list(cb.unknown_components)
        if electrical_kw_by_scenario and annual_hours_by_scenario:
            lc = lifecycle_cost(electrical_kw_by_scenario, annual_hours_by_scenario, electricity_inr_per_kwh,
                                discount_rate, evaluation_years)
            cb.annual_energy_kwh = None if lc.annual_energy_kwh is None else round(lc.annual_energy_kwh, 1)
            cb.lifecycle_undiscounted_inr, cb.lifecycle_npv_inr = lc.undiscounted_inr, lc.npv_inr
            lc_assumptions, missing = lc.assumptions, missing + lc.missing
        elif annual_energy_kwh is not None:
            cb.annual_energy_kwh = annual_energy_kwh
            lc = lifecycle_cost({"total": annual_energy_kwh}, {"total": 1.0}, electricity_inr_per_kwh,
                                discount_rate, evaluation_years)
            cb.lifecycle_undiscounted_inr, cb.lifecycle_npv_inr = lc.undiscounted_inr, lc.npv_inr
            lc_assumptions, missing = lc.assumptions, missing + lc.missing
        cb.assumptions += lc_assumptions
    unknown = cb.installed_total_inr is None
    q = _quote_quality([quote], unknown)
    findings = []
    if unknown:
        findings.append(Finding(severity="blocking", message="Installed cost unknown: "
                                + ", ".join(cb.unknown_components),
                                business_message="The full installed cost cannot be stated yet — missing: "
                                                 + ", ".join(cb.unknown_components) + "."))
    else:
        findings.append(Finding(severity="info", message=f"Installed cost INR {cb.installed_total_inr:,}",
                                business_message=f"Total installed cost about INR {cb.installed_total_inr:,} "
                                                 f"(equipment {cb.equipment_inr:,}"
                                                 + (f", modification {cb.modification_inr:,}" if cb.modification_inr
                                                    else "") + ")."))
    return ToolResponse(tool_name="calculate_installed_cost", candidate_id=quote.candidate_id,
                        status=ToolStatus.PARTIAL if unknown else ToolStatus.OK, result=cb.model_dump(),
                        findings=findings, calculated_values={k: v for k, v in cb.model_dump().items()
                                                              if isinstance(v, (int, float)) or v is None},
                        evidence=list(quote.evidence), confidence_score=q.score, assumptions=cb.assumptions,
                        missing_information=missing, requires_human_review=unknown or q.requires_human_review,
                        execution_time_ms=t["ms"], model_used=None)


def calculate_commissioning_readiness(candidate_id: str, activities: list[ScheduleActivity],
                                      target_day: Optional[float] = None) -> ToolResponse:
    """Deterministic DAG: ready = longest path; result = {"ready_day", "critical_path": [...], "float_days"}."""
    t: dict = {}
    try:
        with timed(t):
            s = compute_schedule(activities, target_day)
    except ScheduleError as e:
        return _error("calculate_commissioning_readiness", str(e), candidate_id)
    msg = f"Ready for service on day {s.ready_day:g} (critical path: {' -> '.join(s.critical_path)})"
    biz = f"Equipment could be ready for service on day {s.ready_day:g}"
    if target_day is not None:
        biz += (f", {s.slack_to_target:g} days before the day-{target_day:g} target" if s.slack_to_target >= 0
                else f", {-s.slack_to_target:g} days AFTER the day-{target_day:g} target")
    return ToolResponse(tool_name="calculate_commissioning_readiness", candidate_id=candidate_id,
                        result={"ready_day": s.ready_day, "critical_path": s.critical_path,
                                "float_days": s.float_days, "early_start": s.early_start,
                                "early_finish": s.early_finish, "target_day": target_day,
                                "slack_to_target": s.slack_to_target},
                        findings=[Finding(severity="info" if (s.slack_to_target or 0) >= 0 else "warning",
                                          message=msg, business_message=biz + ". " + READINESS_NOTE)],
                        calculated_values={"ready_day": s.ready_day, "slack_to_target": s.slack_to_target},
                        assumptions=s.notes + ["Point estimate uses mid-point lead time; see forecast_readiness "
                                               "for the range"],
                        requires_human_review=False, execution_time_ms=t["ms"], model_used=None)


def forecast_readiness(candidate_id: str, activities: list[ScheduleActivity], quote: QuoteRevision,
                       target_day: Optional[float] = None, n_samples: int = 5000, seed: int = 42,
                       equipment_category: Optional[str] = None) -> ToolResponse:
    """Monte Carlo over the DAG with lead-time ranges from the quote + leadtime_assumptions.json.
    The activity with id 'delivery' receives the quoted lead-time distribution. result = LeadTimeForecast.
    Optional equipment_category (e.g. 'lv_switchgear', 'power_transformer'; see leadtime_prior): adds the cited
    market prior, flags a quote shorter than the market P10, and uses the prior when the quote gives no lead time."""
    t: dict = {}
    try:
        with timed(t):
            f = fc.forecast(candidate_id, activities, quote, target_day, n_samples, seed,
                            equipment_category=equipment_category)
    except (fc.ForecastError, ScheduleError) as e:
        return _error("forecast_readiness", str(e), candidate_id)
    biz = (f"Likely ready between day {f.p10_ready_day:.0f} and day {f.p90_ready_day:.0f} "
           f"(middle estimate day {f.p50_ready_day:.0f})")
    if f.prob_ready_by_target is not None:
        biz += f"; about {f.prob_ready_by_target:.0%} chance of being ready by day {target_day:g}"
    biz += f". Main driver: {f.driver_activity}."
    top = next((d for d in f.slow_case_drivers), None)
    if top:
        biz += (f" In the slowest 10% of runs, {top['name']} sets the ready day {top['share_of_slow_runs']:.0%} of "
                f"the time (it averages {top['mean_days_slow']:.1f} d there vs {top['mean_days_all']:.1f} d overall).")
    findings = [Finding(severity="info", message=f"P10/P50/P90 ready day {f.p10_ready_day}/"
                        f"{f.p50_ready_day}/{f.p90_ready_day}", business_message=biz)]
    evidence = list(quote.evidence)
    mp = f.market_prior or {}
    if mp.get("quote_check"):
        findings.append(Finding(severity="warning", message=mp["quote_check"], business_message=mp["quote_check"]))
    if mp.get("delivery_from_prior"):
        findings.append(Finding(severity="warning", message="No quoted lead time: delivery drawn from the market prior",
                                business_message="The supplier gave no lead time, so this range uses market data "
                                "for the category. Ask the supplier for a quoted lead time."))
    if mp.get("source"):
        evidence.append(_prior_evidence(mp))
    return ToolResponse(tool_name="forecast_readiness", candidate_id=candidate_id, result=f.model_dump(),
                        findings=findings,
                        calculated_values={"p10_ready_day": f.p10_ready_day, "p50_ready_day": f.p50_ready_day,
                                           "p90_ready_day": f.p90_ready_day,
                                           "prob_ready_by_target": f.prob_ready_by_target,
                                           "point_estimate_ready_day": f.point_estimate_ready_day},
                        evidence=evidence, confidence_score=0.35 if mp.get("delivery_from_prior") else 0.5,
                        assumptions=f.assumptions + [READINESS_NOTE],
                        requires_human_review=((f.prob_ready_by_target is not None and f.prob_ready_by_target < 0.8)
                                               or bool(mp.get("quote_check")) or bool(mp.get("delivery_from_prior"))),
                        execution_time_ms=t["ms"], model_used=None)


def rank_substitutions(candidates: list[dict]) -> ToolResponse:
    """candidates: [{candidate_id, classification, installed_total_inr, lifecycle_inr, p50_ready_day,
    prob_ready_by_target, open_risks, modification_complexity, evidence_score}].
    Hard constraints first (INCOMPATIBLE / INSUFFICIENT_EVIDENCE never ranked above viable), then Pareto.
    result = {"ranked": [...], "pareto_front": [...], "excluded": [...]}"""
    t: dict = {}
    with timed(t):
        r = rank(candidates)
    findings = []
    if r["ranked"]:
        top = r["ranked"][0]
        findings.append(Finding(severity="info", message=f"Top-ranked: {top['candidate_id']} — "
                                + "; ".join(top["reasons"]),
                                business_message=f"Recommended for review: {top['candidate_id']} ("
                                                 + "; ".join(top["reasons"]) + ")."))
    for e in r["excluded"]:
        findings.append(Finding(severity="warning", message=f"{e['candidate_id']} excluded: {e['reason']}"))
    return ToolResponse(tool_name="rank_substitutions", result=r, findings=findings,
                        status=ToolStatus.OK if r["ranked"] else ToolStatus.NEEDS_HUMAN,
                        assumptions=[r["tie_break"], READINESS_NOTE,
                                     "Ranking is decision support; it does not approve or release anything"],
                        requires_human_review=True, execution_time_ms=t["ms"], model_used=None)


def prequalify_vendor(vendor_name: str, records: Optional[list[VendorRecord]] = None,
                      records_path: Optional[str] = None, as_of: Optional[str] = None,
                      policy: Optional[PrequalPolicy] = None) -> ToolResponse:
    """Vendor prequalification scorecard: licence, safety, financial health, legal history, sanctions, each
    pass / flag / fail / not_run, built only from the supplied records. Each record carries a quote from a supplied
    document (verified on its page) or a cited public URL; a value not in its quote, or a record about another
    company, is rejected. A check with no usable evidence is not_run. Disagreeing sources are shown, not resolved.
    records: VendorRecord list. records_path: JSON file with {"records": [...]} (e.g. data/demo/prequal/*.json).
    as_of: YYYY-MM-DD (default today). policy: the buyer's thresholds (defaults stated in the response).
    result = Scorecard {vendor_name, as_of, overall: pass|review|fail|not_run, checks: [...], rejected_records}"""
    import json as _json
    from equiva.agents import docs
    t: dict = {}
    try:
        recs = list(records or [])
        if records_path:
            raw = _json.loads(docs.resolve(records_path).read_text(encoding="utf-8-sig"))
            items = raw.get("records", []) if isinstance(raw, dict) else raw
            if not isinstance(items, list):
                raise ValueError("records file must hold a list of records")
            recs += [VendorRecord.model_validate(r) for r in items]
        day = parse_date(as_of)
    except (docs.DocumentAccessDenied, FileNotFoundError) as e:
        return _error("prequalify_vendor", f"records_path: {e}")
    except ValueError as e:     # bad JSON, bad record, bad date
        return _error("prequalify_vendor", f"invalid input: {e}")
    with timed(t):
        sc = prequalify(vendor_name, recs, day, policy)
    findings = []
    for c in sc.checks:
        if c.status == "fail":
            findings.append(Finding(severity="blocking", message=f"{c.check}: " + "; ".join(c.reasons),
                                    business_message=f"{vendor_name} fails the {c.check} check: "
                                                     + "; ".join(c.reasons) + "."))
        elif c.status in ("flag", "not_run"):
            findings.append(Finding(severity="warning", message=f"{c.check}: {c.status} - " + "; ".join(c.reasons),
                                    business_message=f"{c.check.capitalize()} needs review: "
                                                     + "; ".join(c.reasons) + "."))
    for r in sc.rejected_records:
        findings.append(Finding(severity="warning", message=f"rejected {r['check']} record: {r['reason']}"))
    findings.insert(0, Finding(severity="info" if sc.overall == "pass" else "warning",
                               message=f"Prequalification: {sc.overall}",
                               business_message=f"{vendor_name}: prequalification {sc.overall} ("
                               + ", ".join(f"{c.check} {c.status}" for c in sc.checks) + ")."))
    n_ok = sum(1 for c in sc.checks if c.status != "not_run")
    verified = [e for c in sc.checks for e in c.evidence if e["verification"].startswith("quote verified")]
    total = sum(len(c.evidence) for c in sc.checks)
    q = confidence.score({"source_authority": 0.7, "completeness": n_ok / len(sc.checks),
                          "extraction_verification": len(verified) / total if total else 0.0,
                          "configuration_consistency": 0.0 if any(c.conflicts for c in sc.checks) else 1.0,
                          "model_applicability": 1.0, "known_uncertainty": 0.5},
                         mandatory=False)
    p = sc.policy
    return ToolResponse(
        tool_name="prequalify_vendor", status=ToolStatus.OK if sc.overall == "pass" else ToolStatus.NEEDS_HUMAN,
        result=sc.model_dump(mode="json"), findings=findings, confidence_score=q.score,
        assumptions=[f"Buyer policy (defaults unless supplied): EMR pass <= {p.emr_pass_max:g}, fail > "
                     f"{p.emr_fail_above:g}; current ratio flag < {p.current_ratio_flag_below:g}; licence expiry "
                     f"warning {p.licence_expiry_warning_days} days; sanctions screening older than "
                     f"{p.sanctions_max_age_days} days is stale",
                     "Built only from the supplied records; Equiva searched nothing and fetched no URL",
                     "Cited public URLs are recorded as cited; their quotes were not checked against the live page",
                     "Decision support only: a human decides whether to qualify this vendor"] + q.reasons,
        missing_information=[f"{c.check}: evidence (none usable supplied)" for c in sc.checks
                             if c.status == "not_run"]
        + [f"{c.check}: which source is current ({', '.join(x['field'] for x in c.conflicts)})"
           for c in sc.checks if c.conflicts],
        requires_human_review=True, execution_time_ms=t["ms"], model_used=None)


def _prior_evidence(pct: dict) -> EvidenceReference:
    src = pct["source"]
    return EvidenceReference(source_type="url", document_title=f"{src['publisher']}: {src['title']}",
                             file_or_url=src["url"], excerpt=pct.get("quote"), section=src.get("published"),
                             provenance=DataProvenance.REAL_SOURCE)


def leadtime_prior(category: str, target_weeks: Optional[float] = None) -> ToolResponse:
    """Market lead-time prior for an equipment category, from cited public reports (data/leadtime_priors.json):
    P10/P50/P90 weeks from order and, given target_weeks, the chance of delivery within it. Categories: switchgear
    (also 'lv_switchgear'), power_transformer, gsu_transformer, distribution_transformer, ups, centrifugal_pump.
    The one sourced figure is REAL_SOURCE; the spread is an ENGINEERING_ASSUMPTION. A category with no cited source
    returns NEEDS_HUMAN and no numbers. Market context only: never a supplier's lead time."""
    t: dict = {}
    try:
        with timed(t):
            pct = lp.percentiles(category)
    except lp.PriorError as e:
        return _error("leadtime_prior", str(e))
    if not pct["available"]:
        r = _error("leadtime_prior", pct["fallback"])
        r.result = pct
        return r
    prob = None if target_weeks is None else round(lp.prob_within(target_weeks, pct), 4)
    biz = (f"Market lead time for {pct['label']}: typically {pct['p50_weeks']:g} weeks (range "
           f"{pct['p10_weeks']:g}–{pct['p90_weeks']:g}).")
    if prob is not None:
        biz += f" About {prob:.0%} of orders would arrive within {target_weeks:g} weeks on this market data."
    sourced = [k for k, v in pct["provenance"].items() if v == lp.REAL]
    return ToolResponse(tool_name="leadtime_prior", result={**pct, "target_weeks": target_weeks,
                                                            "prob_within_target": prob},
                        findings=[Finding(severity="info", message=lp.describe(pct), business_message=biz)],
                        calculated_values={"p10_weeks": pct["p10_weeks"], "p50_weeks": pct["p50_weeks"],
                                           "p90_weeks": pct["p90_weeks"], "prob_within_target": prob},
                        evidence=[_prior_evidence(pct)], confidence_score=0.4,
                        assumptions=[pct["spread"]["basis"]] + ([pct["applicability"]] if pct.get("applicability")
                                                                else [])
                        + [f"Sourced: {', '.join(x.upper() for x in sourced)}; the other percentiles are assumed.",
                           "Market-wide figure, not a promise for any supplier or project."],
                        requires_human_review=False, execution_time_ms=t["ms"], model_used=None)
