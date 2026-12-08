"""Readiness forecast (spec §23.2–3): seeded Monte Carlo through the schedule DAG.

Delivery ~ triangular(min·min_factor, mid·mode_factor, max·max_factor + extra) by availability kind, plus the
lead-time trigger offset, from leadtime_assumptions.json (ENGINEERING_ASSUMPTION, editable — not historical data).
Other activities ~ triangular(duration_min, duration, duration_max) when a range is given, else fixed.
A quoted lead time is a supplier assertion, not a guarantee.
With an equipment category (T6), the market prior from data/leadtime_priors.json (cited public reports) is reported
alongside, a quote shorter than the market P10 is flagged for checking, and when the quote states no lead time the
delivery is drawn from the prior instead (labelled). Without a category nothing changes."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Optional

import networkx as nx
import numpy as np

from equiva.commercial import leadtime_priors as lp
from equiva.commercial.schedule import build_graph
from equiva.schemas import AvailabilityKind, LeadTimeForecast, QuoteRevision, ScheduleActivity

DEMO_DIR = Path(__file__).resolve().parents[2] / "data" / "demo"
GUARANTEE_NOTE = "A quoted lead time is a supplier assertion, not a guarantee of delivery."


class ForecastError(ValueError):
    pass


def load_assumptions(path: Optional[str] = None) -> dict:
    p = Path(path) if path else DEMO_DIR / "leadtime_assumptions.json"
    return json.loads(p.read_text(encoding="utf-8"))


def delivery_distribution(quote: QuoteRevision, assumptions: dict) -> tuple[float, float, float, list[str]]:
    lo, hi = quote.lead_time_days_min, quote.lead_time_days_max
    if lo is None and hi is None:
        raise ForecastError("quote has no lead time; readiness cannot be forecast (unknown, not zero)")
    lo = hi if lo is None else lo
    hi = lo if hi is None else hi
    kind = quote.availability.value if isinstance(quote.availability, AvailabilityKind) else str(quote.availability)
    table = assumptions["by_availability"]
    slip = table.get(kind) or table["UNKNOWN"]
    notes = []
    if kind not in table:
        notes.append(f"No slip model for availability '{kind}'; UNKNOWN (widest) model used")
    offset, tn = trigger_offset(quote, assumptions)
    notes += tn
    mid = (lo + hi) / 2
    a = lo * slip["min_factor"] + offset
    m = mid * slip["mode_factor"] + offset
    b = hi * slip["max_factor"] + slip.get("extra_days_max", 0) + offset
    m = min(max(m, a), b)
    notes.append(f"Delivery ~ triangular({a:.1f}, {m:.1f}, {b:.1f}) d: quoted {lo}-{hi} d, availability {kind} "
                 f"({slip.get('basis', '')}), trigger offset {offset} d — ENGINEERING_ASSUMPTION")
    return a, m, b, notes


def trigger_offset(quote: QuoteRevision, assumptions: dict) -> tuple[float, list[str]]:
    """Days between PO and the start of the quoted lead time, from the trigger (worst listed offset if unknown)."""
    notes: list[str] = []
    trig_key = (quote.lead_time_trigger or "").strip().lower()
    offsets = {k.lower(): v for k, v in assumptions.get("trigger_offsets_days", {}).items()}
    if not trig_key:
        offset = max(offsets.values(), default=0)
        notes.append(f"Lead-time trigger not stated; worst listed offset {offset} d assumed")
    elif trig_key in offsets:
        offset = offsets[trig_key]
    else:
        offset = max(offsets.values(), default=0)
        notes.append(f"Lead-time trigger '{quote.lead_time_trigger}' not in the assumption table; offset {offset} d")
    return offset, notes


def market_prior(category: str, quote: QuoteRevision, priors: Optional[dict] = None,
                 target_day: Optional[float] = None) -> dict:
    """The category's market prior (weeks from order), the quote compared with it, and the chance of delivery
    within the target under the prior alone. ForecastError for an unknown category."""
    try:
        pct = lp.percentiles(category, priors)
    except lp.PriorError as e:
        raise ForecastError(str(e)) from e
    hi = quote.lead_time_days_max if quote.lead_time_days_max is not None else quote.lead_time_days_min
    return {**pct, "summary": lp.describe(pct),
            "quote_check": lp.check_quote(None if hi is None else hi / 7.0, pct),
            "prob_delivery_by_target_under_prior": None if target_day is None or not pct["available"]
            else round(lp.prob_within(target_day / 7.0, pct), 4)}


def _tri(rng: np.random.Generator, a: float, m: float, b: float, n: int) -> np.ndarray:
    if b <= a:
        return np.full(n, a)
    return rng.triangular(a, min(max(m, a), b), b, n)


def forecast(candidate_id: str, activities: list[ScheduleActivity], quote: QuoteRevision,
             target_day: Optional[float] = None, n_samples: int = 5000, seed: int = 42,
             assumptions: Optional[dict] = None, delivery_activity_id: str = "delivery",
             equipment_category: Optional[str] = None, priors: Optional[dict] = None) -> LeadTimeForecast:
    assumptions = assumptions or load_assumptions()
    prior = market_prior(equipment_category, quote, priors, target_day) if equipment_category else None
    g = build_graph(activities)
    if delivery_activity_id not in g:
        raise ForecastError(f"no activity with id {delivery_activity_id!r} to attach the quoted lead time to")
    order = list(nx.topological_sort(g))
    rng = np.random.default_rng(seed)
    notes: list[str] = []
    from_prior = False
    try:
        a, m, b, dn = delivery_distribution(quote, assumptions)
    except ForecastError:
        if not (prior and prior["available"]):
            raise ForecastError("quote has no lead time; readiness cannot be forecast (unknown, not zero)"
                                + (f". {prior['summary']}" if prior else "")) from None
        from_prior = True
        a = m = b = 0.0
        off, dn = trigger_offset(quote, assumptions)
        dn += [f"Quote states no lead time: delivery drawn from the market prior for {prior['label']} "
               f"(lognormal, P10/P50/P90 {prior['p10_weeks']:g}/{prior['p50_weeks']:g}/{prior['p90_weeks']:g} weeks) "
               f"plus trigger offset {off} d. Ask the supplier for a quoted lead time."]
    notes += dn
    dur: dict[str, np.ndarray] = {}
    for n in order:
        act: ScheduleActivity = g.nodes[n]["act"]
        if n == delivery_activity_id:
            dur[n] = (lp.sample_days(prior, rng, n_samples) + off) if from_prior else _tri(rng, a, m, b, n_samples)
        elif act.duration_min is not None and act.duration_max is not None:
            dur[n] = _tri(rng, act.duration_min, act.duration_days, act.duration_max, n_samples)
            notes.append(f"{act.name} ~ triangular({act.duration_min:g}, {act.duration_days:g}, "
                         f"{act.duration_max:g}) d")
        else:
            dur[n] = np.full(n_samples, float(act.duration_days))
    ef: dict[str, np.ndarray] = {}
    driver_pred: dict[str, np.ndarray] = {}
    for n in order:
        act = g.nodes[n]["act"]
        preds = list(g.predecessors(n))
        if preds:
            stack = np.vstack([ef[p] for p in preds])
            es = stack.max(axis=0)
            driver_pred[n] = np.array(preds)[stack.argmax(axis=0)]
        else:
            es = np.zeros(n_samples)
        f = es + dur[n]
        if act.fixed_finish_day is not None:
            f = np.maximum(f, float(act.fixed_finish_day))
        ef[n] = f
    sinks = [n for n in order if g.out_degree(n) == 0]
    ready_stack = np.vstack([ef[s] for s in sinks])
    ready = ready_stack.max(axis=0)
    sink_of = np.array(sinks)[ready_stack.argmax(axis=0)]
    # criticality: walk each sample's driving chain back from its last-finishing sink
    counts: Counter = Counter()
    for i in range(n_samples):
        node = sink_of[i]
        while True:
            counts[node] += 1
            if node not in driver_pred:
                break
            node = driver_pred[node][i]
    crit = {k: v / n_samples for k, v in counts.items()}
    # Driver = the start-of-chain activity (e.g. delivery vs infrastructure) that most often drives readiness.
    competing = {k: v for k, v in crit.items() if g.in_degree(k) == 0}
    driver = max(competing or crit, key=(competing or crit).get)
    p10, p50, p90 = (float(np.percentile(ready, q)) for q in (10, 50, 90))
    prob = None if target_day is None else float(np.mean(ready <= target_day))
    slow = _slow_case_drivers(g, ready >= p90, sink_of, driver_pred, dur)
    point = None
    try:
        from equiva.commercial.schedule import compute_schedule
        point = compute_schedule(activities, durations={delivery_activity_id:
                                                        ((quote.lead_time_days_min or quote.lead_time_days_max)
                                                         + (quote.lead_time_days_max or quote.lead_time_days_min))
                                                        / 2}).ready_day
    except Exception:  # noqa: BLE001 — point estimate is optional context
        pass
    if prior:
        notes.append(prior["summary"])
        if prior.get("applicability"):
            notes.append(prior["applicability"])
        if prior["quote_check"]:
            notes.append(prior["quote_check"])
    notes += [GUARANTEE_NOTE,
              f"Seeded Monte Carlo: {n_samples} samples, seed {seed}; percentiles are of equipment-ready day",
              "Criticality index: " + ", ".join(f"{k} {v:.0%}" for k, v in sorted(crit.items(), key=lambda t: -t[1]))]
    return LeadTimeForecast(candidate_id=candidate_id, p10_ready_day=round(p10, 2), p50_ready_day=round(p50, 2),
                            p90_ready_day=round(p90, 2), point_estimate_ready_day=point, target_day=target_day,
                            prob_ready_by_target=None if prob is None else round(prob, 4),
                            driver_activity=driver, n_samples=n_samples, seed=seed, assumptions=notes,
                            slow_case_drivers=slow,
                            market_prior=None if prior is None else {**prior, "delivery_from_prior": from_prior})


def _slow_case_drivers(g, slow: np.ndarray, sink_of: np.ndarray, driver_pred: dict, dur: dict) -> list[dict]:
    """For the runs at or beyond P90: how often each activity is on the driving chain, and how long it took there
    compared with all runs. Start-of-chain activities (the competing sources of delay) come first."""
    idx = np.flatnonzero(slow)
    if idx.size == 0:
        return []
    counts: Counter = Counter()
    for i in idx:
        node = sink_of[i]
        while True:
            counts[node] += 1
            if node not in driver_pred:
                break
            node = driver_pred[node][i]
    rows = [{"activity": k, "name": g.nodes[k]["act"].name, "share_of_slow_runs": round(v / idx.size, 4),
             "mean_days_slow": round(float(dur[k][idx].mean()), 2), "mean_days_all": round(float(dur[k].mean()), 2),
             "_start": g.in_degree(k) == 0} for k, v in counts.items()]
    rows.sort(key=lambda r: (not r["_start"], -r["share_of_slow_runs"], -(r["mean_days_slow"] - r["mean_days_all"])))
    for r in rows:
        r.pop("_start")
    return rows
