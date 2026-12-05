"""Deterministic readiness schedule (spec §11): DAG of activities, ready day = longest path (critical path).
Equipment readiness only — no whole-project delay claims without full schedule data."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import networkx as nx

from equiva.schemas import ScheduleActivity


class ScheduleError(ValueError):
    pass


@dataclass
class ScheduleResult:
    ready_day: float
    critical_path: list[str]
    early_start: dict[str, float]
    early_finish: dict[str, float]
    float_days: dict[str, float]
    target_day: Optional[float] = None
    slack_to_target: Optional[float] = None
    notes: list[str] = field(default_factory=list)


def build_graph(activities: list[ScheduleActivity]) -> nx.DiGraph:
    g = nx.DiGraph()
    ids = {a.id for a in activities}
    for a in activities:
        g.add_node(a.id, act=a)
    for a in activities:
        for p in a.predecessors:
            if p not in ids:
                raise ScheduleError(f"activity {a.id!r} has unknown predecessor {p!r}")
            g.add_edge(p, a.id)
    if not nx.is_directed_acyclic_graph(g):
        raise ScheduleError("schedule contains a cycle: " + str(nx.find_cycle(g)))
    return g


def finish_of(a: ScheduleActivity, start: float, duration: float) -> float:
    """A fixed_finish_day marks a milestone/constraint known to finish then (e.g. infrastructure ready day 15)."""
    if a.fixed_finish_day is not None:
        return max(float(a.fixed_finish_day), start + duration)
    return start + duration


def compute_schedule(activities: list[ScheduleActivity], target_day: Optional[float] = None,
                     durations: Optional[dict[str, float]] = None) -> ScheduleResult:
    g = build_graph(activities)
    order = list(nx.topological_sort(g))
    dur = {a.id: float((durations or {}).get(a.id, a.duration_days)) for a in activities}
    es, ef = {}, {}
    for n in order:
        a = g.nodes[n]["act"]
        es[n] = max((ef[p] for p in g.predecessors(n)), default=0.0)
        ef[n] = finish_of(a, es[n], dur[n])
    ready = max(ef.values()) if ef else 0.0
    # backward pass
    lf, ls = {}, {}
    for n in reversed(order):
        succ = list(g.successors(n))
        lf[n] = min((ls[s] for s in succ), default=ready)
        ls[n] = lf[n] - (ef[n] - es[n])
    flt = {n: round(ls[n] - es[n], 6) for n in order}
    # critical path: walk back from the activity finishing last via the predecessor that drives its start
    end = max(order, key=lambda n: (ef[n], -order.index(n)))
    path = [end]
    while True:
        preds = list(g.predecessors(path[-1]))
        if not preds:
            break
        node = path[-1]
        a = g.nodes[node]["act"]
        if a.fixed_finish_day is not None and ef[node] == float(a.fixed_finish_day) and \
                es[node] + dur[node] < float(a.fixed_finish_day):
            break  # constraint drives, not its predecessors
        path.append(max(preds, key=lambda p: ef[p]))
    path.reverse()
    notes = ["Ready date = max(equipment delivery, infrastructure readiness) + installation + testing, via the DAG",
             "Equipment readiness only — not a claim about overall project delay"]
    slack = None if target_day is None else target_day - ready
    return ScheduleResult(ready_day=ready, critical_path=path, early_start=es, early_finish=ef, float_days=flt,
                          target_day=target_day, slack_to_target=slack, notes=notes)


def candidate_activities(delivery_days: Optional[float], infra_ready_day: Optional[float],
                         common: list[dict], delivery_min: Optional[float] = None,
                         delivery_max: Optional[float] = None,
                         release_day: Optional[float] = None) -> list[ScheduleActivity]:
    """Standard substitution DAG: [PO release →] delivery ‖ infrastructure → installation → testing & commissioning.
    The delivery activity always has id 'delivery' (forecast_readiness replaces its duration distribution).
    release_day: the day the PO goes out (milestone 'po_release', as the app's orchestrator builds it since board
    L27). None keeps spec §15's convention that the PO is released on day 0."""
    acts: list[ScheduleActivity] = []
    if release_day is not None:
        acts.append(ScheduleActivity(id="po_release", name="PO release", duration_days=0.0,
                                     fixed_finish_day=float(release_day)))
    acts.append(ScheduleActivity(id="delivery", name="Equipment delivery to site", duration_days=delivery_days or 0.0,
                                 duration_min=delivery_min, duration_max=delivery_max,
                                 predecessors=["po_release"] if release_day is not None else []))
    preds = ["delivery"]
    if infra_ready_day is not None:
        acts.append(ScheduleActivity(id="infrastructure", name="Infrastructure / modification ready",
                                     duration_days=0.0, fixed_finish_day=infra_ready_day))
        preds.append("infrastructure")
    prev = preds
    for c in common:
        acts.append(ScheduleActivity(id=c["id"], name=c["name"], duration_days=c["duration_days"],
                                     duration_min=c.get("duration_min"), duration_max=c.get("duration_max"),
                                     predecessors=list(prev)))
        prev = [c["id"]]
    return acts
