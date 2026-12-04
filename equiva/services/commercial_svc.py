"""Commercial & schedule specialist tools (Agent 5). OWNER: engineering teammate (Udityt0989).

Stateless; inputs are full models. Technical status is an INPUT here and is never overridden by price.
"""
from __future__ import annotations

from typing import Optional

from equiva.schemas import (Classification, ModificationPlan, QuoteRevision, ScheduleActivity,
                            ToolResponse)
from equiva.services._common import stub


def level_bids(quotes: list[QuoteRevision], technical_status: dict[str, Classification],
               current_day: int = 0, plugs_path: Optional[str] = None) -> ToolResponse:
    """Bid leveling. result = {"scope_matrix": {item: {candidate_id: ScopeInclusion}},
    "leveled": [{candidate_id, quoted_total, plugs: [...], leveled_total, condition_flags: [...]}],
    "award": {"candidate_id", "reasons": [...], "excluded": [{candidate_id, reason}]}}"""
    return stub("level_bids")


def compare_quotations(quotes: list[QuoteRevision], technical_status: dict[str, Classification],
                       current_day: int = 0) -> ToolResponse:
    """Normalised side-by-side (price, freight, tax basis, availability kind, lead range, validity, warranty)."""
    return stub("compare_quotations")


def calculate_installed_cost(quote: QuoteRevision, modification: Optional[ModificationPlan] = None,
                             installation_and_commissioning_inr: Optional[int] = None,
                             annual_energy_kwh: Optional[float] = None) -> ToolResponse:
    """result = CostBreakdown. Unknown components stay unknown (installed_total_inr=None)."""
    return stub("calculate_installed_cost", candidate_id=quote.candidate_id)


def calculate_commissioning_readiness(candidate_id: str, activities: list[ScheduleActivity],
                                      target_day: Optional[float] = None) -> ToolResponse:
    """Deterministic DAG: ready = longest path; result = {"ready_day", "critical_path": [...], "float_days"}."""
    return stub("calculate_commissioning_readiness", candidate_id=candidate_id)


def forecast_readiness(candidate_id: str, activities: list[ScheduleActivity], quote: QuoteRevision,
                       target_day: Optional[float] = None, n_samples: int = 5000, seed: int = 42) -> ToolResponse:
    """Monte Carlo over the DAG with lead-time ranges from the quote + leadtime_assumptions.json.
    result = LeadTimeForecast."""
    return stub("forecast_readiness", candidate_id=candidate_id)


def rank_substitutions(candidates: list[dict]) -> ToolResponse:
    """candidates: [{candidate_id, classification, installed_total_inr, lifecycle_inr, p50_ready_day,
    prob_ready_by_target, open_risks, modification_complexity, evidence_score}].
    Hard constraints first (INCOMPATIBLE / INSUFFICIENT_EVIDENCE never ranked above viable), then Pareto.
    result = {"ranked": [...], "pareto_front": [...], "excluded": [...]}"""
    return stub("rank_substitutions")
