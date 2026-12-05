"""Substitution ranking (spec §11): hard constraints and evidence first, then a transparent Pareto front over
(installed cost, lifecycle cost, P50 ready day, open risks). No weighted score overrides a technical failure."""
from __future__ import annotations

from typing import Optional

from equiva.schemas import Classification

VIABLE = {Classification.DIRECT_EQUIVALENT.value, Classification.CONDITIONAL_EQUIVALENT.value}
OBJECTIVES = ("installed_total_inr", "lifecycle_inr", "p50_ready_day", "open_risks")


def _cls(c: dict) -> str:
    v = c.get("classification")
    return v.value if isinstance(v, Classification) else str(v)


def _dominates(a: dict, b: dict) -> bool:
    better = False
    for k in OBJECTIVES:
        x, y = a.get(k), b.get(k)
        if x is None or y is None:
            return False  # unknowns are never assumed better or worse
        if x > y:
            return False
        if x < y:
            better = True
    return better


def _meets_target(c: dict) -> Optional[bool]:
    p = c.get("prob_ready_by_target")
    if p is not None:
        return p >= 0.5
    t, d = c.get("target_day"), c.get("p50_ready_day")
    return None if t is None or d is None else d <= t


def rank(candidates: list[dict]) -> dict:
    excluded = [{"candidate_id": c["candidate_id"], "classification": _cls(c),
                 "reason": f"{_cls(c)} — not ranked (hard constraint or missing critical evidence)"}
                for c in candidates if _cls(c) not in VIABLE]
    viable = [c for c in candidates if _cls(c) in VIABLE]
    front = [c for c in viable if not any(_dominates(o, c) for o in viable if o is not c)]
    front_ids = {c["candidate_id"] for c in front}

    inf = float("inf")

    def key(c: dict):
        m = _meets_target(c)
        cost = c.get("installed_total_inr") if c.get("installed_total_inr") is not None else inf
        p50 = c.get("p50_ready_day") if c.get("p50_ready_day") is not None else inf
        if m is False:
            # Nobody here is likely to make the target: the better chance of making it, then the earlier P50, comes
            # before cost. A binary 50 % cut would otherwise let a small saving outrank weeks of schedule (board L32:
            # from the day-3 release, A 0 % / P50 51 vs C 20 % / P50 23).
            p = c.get("prob_ready_by_target")
            sched = (-p if p is not None else 0.0, p50, cost)
        else:
            sched = (cost, p50, 0.0)
        return (0 if c["candidate_id"] in front_ids else 1,
                0 if m else (1 if m is None else 2),
                *sched,
                0 if _cls(c) == Classification.DIRECT_EQUIVALENT.value else 1)

    ordered = sorted(viable, key=key)
    ranked = []
    for i, c in enumerate(ordered, 1):
        why = []
        why.append("on the Pareto front" if c["candidate_id"] in front_ids else
                   "dominated by " + ", ".join(o["candidate_id"] for o in viable if _dominates(o, c)))
        m = _meets_target(c)
        if m is True:
            why.append("likely ready by the target day" + (f" (P={c['prob_ready_by_target']:.0%})"
                                                           if c.get("prob_ready_by_target") is not None else ""))
        elif m is False:
            why.append("unlikely to be ready by the target day")
        else:
            why.append("readiness vs target unknown")
        if _cls(c) == Classification.CONDITIONAL_EQUIVALENT.value:
            why.append("CONDITIONAL: modifications/evidence/approvals outstanding")
        unknown = [k for k in OBJECTIVES if c.get(k) is None]
        if unknown:
            why.append("unknown: " + ", ".join(unknown))
        ranked.append({**{k: (v.value if isinstance(v, Classification) else v) for k, v in c.items()},
                       "rank": i, "reasons": why})
    for i in range(len(ranked) - 1):
        a, b = ranked[i], ranked[i + 1]
        if a.get("installed_total_inr") is not None and b.get("installed_total_inr") is not None and \
                a.get("p50_ready_day") is not None and b.get("p50_ready_day") is not None:
            dc = a["installed_total_inr"] - b["installed_total_inr"]
            dd = b["p50_ready_day"] - a["p50_ready_day"]
            if dc > 0 and dd > 0:
                a["reasons"].append(f"vs {b['candidate_id']}: ~{dd:.0f} days earlier (P50) for INR {dc:,} more — "
                                    "equipment readiness only")
    return {"ranked": ranked, "pareto_front": sorted(front_ids), "excluded": excluded,
            "tie_break": "Pareto front first, then likely-by-target (P >= 50 %). Among those likely by the target: "
                         "installed cost, then P50 ready day. Among those unlikely: higher chance of the target, "
                         "then earlier P50, then installed cost. Then DIRECT before CONDITIONAL"}
