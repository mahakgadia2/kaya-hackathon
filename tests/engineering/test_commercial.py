"""E5 — installed cost, lifecycle, schedule, leveling, forecast, ranking. Expected values by hand."""
import pytest

from equiva.commercial.forecast import GUARANTEE_NOTE, forecast, load_assumptions
from equiva.commercial.installed import installed_cost
from equiva.commercial.leveling import level
from equiva.commercial.lifecycle import lifecycle_cost
from equiva.commercial.ranking import rank
from equiva.commercial.schedule import ScheduleError, compute_schedule
from equiva.engineering.fixtures import DEMO_RELEASE_DAY, demo_activities, demo_quotes, demo_spool_plan
from equiva.schemas import Classification, ScheduleActivity, ToolStatus
from equiva.services import commercial_svc as svc

C = Classification
INSTALL = 20000  # project_alpha.json commercial_inputs.installation_and_commissioning_inr
TECH = {"cfg_A": C.DIRECT_EQUIVALENT, "cfg_B": C.INCOMPATIBLE, "cfg_C": C.CONDITIONAL_EQUIVALENT}


@pytest.fixture
def quotes():
    return demo_quotes()


def test_installed_cost_demo(quotes):
    a = installed_cost(quotes["cfg_A"], None, INSTALL)
    c = installed_cost(quotes["cfg_C"], demo_spool_plan(), INSTALL)
    assert a.installed_total_inr == 260000 + 20000 == 280000
    assert c.installed_total_inr == 230000 + 20000 + 40000 == 290000
    assert c.modification_inr == 40000 and c.plugs_inr == 0 and c.taxes_inr == 0
    assert any("GST" in x for x in a.assumptions)


def test_case_13_missing_price_or_lead_time_is_unknown_not_zero(quotes):
    q = quotes["cfg_A"].model_copy(update={"unit_price_inr": None})
    cb = installed_cost(q, None, INSTALL)
    assert cb.installed_total_inr is None and "equipment price" in cb.unknown_components
    lv = level([q], {"cfg_A": C.DIRECT_EQUIVALENT})
    assert lv["leveled"][0]["leveled_total"] is None and lv["award"]["candidate_id"] is None
    q2 = quotes["cfg_A"].model_copy(update={"lead_time_days_min": None, "lead_time_days_max": None})
    r = svc.forecast_readiness("cfg_A", demo_activities("cfg_A", quotes["cfg_A"]), q2, 21)
    assert r.status == ToolStatus.NEEDS_HUMAN and "unknown, not zero" in r.errors[0]
    assert svc.calculate_installed_cost(q, None, INSTALL).result["installed_total_inr"] is None


def test_missing_tax_basis_keeps_installed_unknown(quotes):
    cb = installed_cost(quotes["cfg_B"], None, INSTALL)
    assert cb.installed_total_inr is None and any("tax basis" in u for u in cb.unknown_components)


def test_case_14_expired_quote_flagged_and_not_awarded(quotes):
    expired = quotes["cfg_C"].model_copy(update={"validity_until_day": 10})
    lv = level([quotes["cfg_A"], expired], TECH, current_day=20)
    flags = {f["code"] for f in lv["leveled"][1]["condition_flags"]}
    assert "EXPIRED" in flags
    assert lv["award"]["candidate_id"] == "cfg_A"
    assert any(e["candidate_id"] == "cfg_C" and "expired" in e["reason"] for e in lv["award"]["excluded"])
    cmp = svc.compare_quotations([expired], TECH, current_day=20)
    assert cmp.result["rows"][0]["valid_today"] is False and cmp.findings[0].severity == "blocking"


def test_leveling_catches_hidden_exclusions_in_cheapest_bid(quotes):
    lv = level(list(quotes.values()), TECH, current_day=3)
    b = next(r for r in lv["leveled"] if r["candidate_id"] == "cfg_B")
    # freight 12000 + unloading 3000 + coupling_guard (not mentioned) 4000 + commissioning 8000 + test cert 5000
    assert b["plug_total"] == 12000 + 3000 + 4000 + 8000 + 5000
    assert b["leveled_total"] == 180000 + 32000
    assert {p["item"] for p in b["plugs"]} == {"freight", "unloading", "coupling_guard", "commissioning",
                                               "test_certificate"}
    codes = {f["code"] for f in b["condition_flags"]}
    assert {"HIGH_ADVANCE", "LEAD_TIME_TRIGGER", "TAX_BASIS_MISSING"} <= codes
    assert lv["scope_matrix"]["coupling_guard"]["cfg_B"] == "NOT_MENTIONED"
    ex = next(e for e in lv["award"]["excluded"] if e["candidate_id"] == "cfg_B")
    assert "INCOMPATIBLE" in ex["reason"] and "cheapest quoted but not viable" in ex["reason"]
    assert lv["award"]["candidate_id"] == "cfg_C"


def test_schedule_ready_days(quotes):
    a = compute_schedule(demo_activities("cfg_A", quotes["cfg_A"]), 21)
    c = compute_schedule(demo_activities("cfg_C", quotes["cfg_C"]), 21)
    assert a.ready_day == max(35, 5) + 2 + 1 == 38 and a.slack_to_target == -17
    assert c.ready_day == max(14, 15) + 2 + 1 == 18
    assert c.critical_path == ["infrastructure", "install", "test"]
    assert c.float_days["delivery"] == pytest.approx(1.0)



def test_schedule_counts_from_the_po_release_day(quotes):
    """Board L32: the stand-in's fixtures count from the day-3 decision, as the app does since L27.
    A: 3 + 35 (quoted 33-37) + 2 install + 1 test = 41. C: max(3 + 14, spool ready day 15) + 3 = 20."""
    a = compute_schedule(demo_activities("cfg_A", quotes["cfg_A"], release_day=3), 21)
    c = compute_schedule(demo_activities("cfg_C", quotes["cfg_C"], release_day=3), 21)
    assert a.ready_day == 3 + 35 + 2 + 1 == 41
    assert c.ready_day == max(3 + 14, 15) + 2 + 1 == 20
    assert c.critical_path == ["po_release", "delivery", "install", "test"]   # delivery (17) now beats the spool (15)
    acts = {x.id: x for x in demo_activities("cfg_C", quotes["cfg_C"], release_day=DEMO_RELEASE_DAY)}
    assert acts["po_release"].fixed_finish_day == 3 and acts["delivery"].predecessors == ["po_release"]
    assert "po_release" not in {x.id for x in demo_activities("cfg_C", quotes["cfg_C"])}   # spec §15: day 0


def test_forecast_shifts_with_the_release_day(quotes):
    """A's delivery (33-37 d) always ends after its infrastructure day (5), so releasing on day 3 moves every
    sample, and so every percentile, by exactly 3 days for the same seed. C's spool day 15 absorbs part of the
    shift, so its chance of day 21 can only fall."""
    q = quotes["cfg_A"]
    f0 = forecast("cfg_A", demo_activities("cfg_A", q), q, target_day=21, seed=7)
    f3 = forecast("cfg_A", demo_activities("cfg_A", q, release_day=3), q, target_day=21, seed=7)
    for k in ("p10_ready_day", "p50_ready_day", "p90_ready_day"):
        assert getattr(f3, k) == pytest.approx(getattr(f0, k) + 3, abs=1e-9)
    qc = quotes["cfg_C"]
    c0 = forecast("cfg_C", demo_activities("cfg_C", qc), qc, target_day=21, seed=7)
    c3 = forecast("cfg_C", demo_activities("cfg_C", qc, release_day=3), qc, target_day=21, seed=7)
    assert c3.prob_ready_by_target < c0.prob_ready_by_target
    assert c0.p50_ready_day < c3.p50_ready_day <= c0.p50_ready_day + 3

def test_schedule_rejects_cycles():
    acts = [ScheduleActivity(id="x", name="x", duration_days=1, predecessors=["y"]),
            ScheduleActivity(id="y", name="y", duration_days=1, predecessors=["x"])]
    with pytest.raises(ScheduleError):
        compute_schedule(acts)


def test_forecast_collapses_to_deterministic_with_zero_spread(quotes):
    q = quotes["cfg_C"].model_copy(update={"lead_time_days_min": 14, "lead_time_days_max": 14})
    flat = {"by_availability": {"SUPPLIER_REPORTED_STOCK": {"min_factor": 1, "mode_factor": 1, "max_factor": 1,
                                                            "extra_days_max": 0}, "UNKNOWN": {"min_factor": 1,
                                                            "mode_factor": 1, "max_factor": 1, "extra_days_max": 0}},
            "trigger_offsets_days": {"from PO": 0}}
    acts = [a.model_copy(update={"duration_min": None, "duration_max": None}) for a in demo_activities("cfg_C", q)]
    f = forecast("cfg_C", acts, q, 21, n_samples=200, seed=1, assumptions=flat)
    assert f.p10_ready_day == f.p50_ready_day == f.p90_ready_day == 15 + 2 + 1
    assert f.prob_ready_by_target == 1.0


def test_forecast_stable_seed_and_monotone_in_target(quotes):
    acts = demo_activities("cfg_C", quotes["cfg_C"])
    f1 = forecast("cfg_C", acts, quotes["cfg_C"], 21, seed=7)
    f2 = forecast("cfg_C", acts, quotes["cfg_C"], 21, seed=7)
    assert (f1.p10_ready_day, f1.p50_ready_day, f1.p90_ready_day) == (f2.p10_ready_day, f2.p50_ready_day,
                                                                       f2.p90_ready_day)
    assert f1.p10_ready_day <= f1.p50_ready_day <= f1.p90_ready_day
    assert f1.p10_ready_day >= 18 - 1e-9  # never earlier than infra(15)+install min 2+test min 1
    probs = [forecast("cfg_C", acts, quotes["cfg_C"], t, seed=7).prob_ready_by_target for t in (25, 21, 19)]
    assert probs[0] > probs[1] > probs[2]
    assert GUARANTEE_NOTE in f1.assumptions and f1.driver_activity in {"delivery", "infrastructure"}


def test_forecast_trigger_offset_applied(quotes):
    a = load_assumptions()
    f = forecast("cfg_B", demo_activities("cfg_B", quotes["cfg_B"]), quotes["cfg_B"], seed=3)
    # stock 10 d from drawing approval: min = 10*1.0 + 5 offset, + install 2 + test 1 at least
    assert f.p10_ready_day >= 10 * a["by_availability"]["SUPPLIER_REPORTED_STOCK"]["min_factor"] + 5 + 3 - 1e-9


def test_lifecycle_hand_calc():
    kw = {"Low": 13.0, "Nominal": 13.5, "High": 13.6}
    hrs = {"Low": 1500, "Nominal": 5000, "High": 1500}
    kwh = 13.0 * 1500 + 13.5 * 5000 + 13.6 * 1500
    lc = lifecycle_cost(kw, hrs, 9.0, 0.10, 10)
    assert lc.annual_energy_kwh == pytest.approx(kwh)
    assert lc.undiscounted_inr == round(kwh * 9.0 * 10)
    annuity = (1 - 1.1 ** -10) / 0.10
    assert lc.npv_inr == pytest.approx(kwh * 9.0 * annuity, abs=1)
    missing = lifecycle_cost({"Low": None}, {"Low": 1500}, 9.0, 0.1, 10)
    assert missing.annual_energy_kwh is None and missing.missing



def test_ranking_when_no_one_is_likely_by_target_prefers_the_better_chance():
    """Board L32 numbers (release on day 3): A is cheaper but P50 day 51 and 0 % by day 21; C costs 10,000 more,
    P50 day 23, 20 % by day 21. Both are on the Pareto front (cost vs time) and neither is likely by the target, so
    the better chance (then the earlier P50) ranks first, not the saving. When both are likely, cost still wins."""
    a = {"candidate_id": "cfg_A", "classification": "DIRECT_EQUIVALENT", "installed_total_inr": 280000,
         "lifecycle_inr": 900000, "p50_ready_day": 51.21, "open_risks": 1, "prob_ready_by_target": 0.0}
    c = {"candidate_id": "cfg_C", "classification": "CONDITIONAL_EQUIVALENT", "installed_total_inr": 290000,
         "lifecycle_inr": 900000, "p50_ready_day": 23.26, "open_risks": 2, "prob_ready_by_target": 0.202}
    r = rank([a, c])
    assert set(r["pareto_front"]) == {"cfg_A", "cfg_C"}
    assert [x["candidate_id"] for x in r["ranked"]] == ["cfg_C", "cfg_A"]
    both_likely = rank([{**a, "prob_ready_by_target": 0.9}, {**c, "prob_ready_by_target": 0.95}])
    assert [x["candidate_id"] for x in both_likely["ranked"]] == ["cfg_A", "cfg_C"]   # both likely: cheaper first
    same_chance = rank([{**a, "prob_ready_by_target": 0.1}, {**c, "prob_ready_by_target": 0.1}])
    assert [x["candidate_id"] for x in same_chance["ranked"]] == ["cfg_C", "cfg_A"]   # then the earlier P50

def test_ranking_constraints_first_then_pareto():
    cands = [
        {"candidate_id": "cfg_A", "classification": "DIRECT_EQUIVALENT", "installed_total_inr": 280000,
         "lifecycle_inr": 900000, "p50_ready_day": 38, "open_risks": 1, "target_day": 21},
        {"candidate_id": "cfg_B", "classification": "INCOMPATIBLE", "installed_total_inr": 212000,
         "lifecycle_inr": 800000, "p50_ready_day": 13, "open_risks": 3, "target_day": 21},
        {"candidate_id": "cfg_C", "classification": "CONDITIONAL_EQUIVALENT", "installed_total_inr": 290000,
         "lifecycle_inr": 900000, "p50_ready_day": 18, "open_risks": 2, "target_day": 21},
        {"candidate_id": "cfg_X", "classification": "CONDITIONAL_EQUIVALENT", "installed_total_inr": 300000,
         "lifecycle_inr": 950000, "p50_ready_day": 40, "open_risks": 2, "target_day": 21},
    ]
    r = rank(cands)
    assert [c["candidate_id"] for c in r["ranked"]] == ["cfg_C", "cfg_A", "cfg_X"]
    assert set(r["pareto_front"]) == {"cfg_A", "cfg_C"}
    assert r["excluded"][0]["candidate_id"] == "cfg_B"  # cheapest and earliest, still excluded
    assert any("20 days earlier" in s and "10,000 more" in s for s in r["ranked"][0]["reasons"])
    assert "dominated by" in r["ranked"][2]["reasons"][0]


def test_services_envelopes(quotes):
    lv = svc.level_bids(list(quotes.values()), TECH, current_day=3)
    assert lv.result["award"]["candidate_id"] == "cfg_C" and lv.model_used is None
    assert any("212,000" in (f.business_message or "") for f in lv.findings)
    rd = svc.calculate_commissioning_readiness("cfg_A", demo_activities("cfg_A", quotes["cfg_A"]), 21)
    assert rd.result["ready_day"] == 38 and "AFTER" in rd.findings[0].business_message
    ic = svc.calculate_installed_cost(quotes["cfg_A"], None, INSTALL,
                                      electrical_kw_by_scenario={"Nominal": 13.43},
                                      annual_hours_by_scenario={"Nominal": 5000}, electricity_inr_per_kwh=9.0,
                                      discount_rate=0.1, evaluation_years=10)
    assert ic.result["installed_total_inr"] == 280000
    assert ic.result["annual_energy_kwh"] == pytest.approx(13.43 * 5000)
    fr = svc.forecast_readiness("cfg_C", demo_activities("cfg_C", quotes["cfg_C"]), quotes["cfg_C"], 21)
    assert 0 < fr.calculated_values["prob_ready_by_target"] < 1
    rk = svc.rank_substitutions([{"candidate_id": "cfg_B", "classification": "INCOMPATIBLE"}])
    assert rk.status == ToolStatus.NEEDS_HUMAN


# ---- L11: what makes the late case late ---------------------------------------------------------------------

FLAT = {"by_availability": {k: {"min_factor": 1, "mode_factor": 1, "max_factor": 1, "extra_days_max": 0}
                            for k in ("SUPPLIER_REPORTED_STOCK", "BUILD_TO_ORDER", "UNKNOWN")},
        "trigger_offsets_days": {"from PO": 0}}


def test_slow_case_names_the_long_tailed_site_work_not_delivery(quotes):
    # Delivery fixed at 14 d; site works triangular(5, 8, 40) d in parallel, then install 2 d.
    # Site works exceeds 14 d with probability (40-14)^2 / ((40-5)(40-8)) = 676/1120 = 0.60 > 0.10,
    # so every run at or beyond P90 is driven by site works, and its mean there must exceed its overall
    # mean (5+8+40)/3 = 17.67 d.
    q = quotes["cfg_C"].model_copy(update={"lead_time_days_min": 14, "lead_time_days_max": 14})
    acts = [ScheduleActivity(id="delivery", name="Supply & delivery", duration_days=14),
            ScheduleActivity(id="site", name="Site works", duration_days=8, duration_min=5, duration_max=40),
            ScheduleActivity(id="install", name="Installation", duration_days=2, predecessors=["delivery", "site"])]
    f = forecast("cfg_C", acts, q, 21, n_samples=4000, seed=5, assumptions=FLAT)
    top = f.slow_case_drivers[0]
    assert top["activity"] == "site" and top["share_of_slow_runs"] == 1.0
    assert top["mean_days_all"] == pytest.approx(53 / 3, abs=0.3) and top["mean_days_slow"] > top["mean_days_all"]
    assert all(d["activity"] != "delivery" for d in f.slow_case_drivers)
    assert f.driver_activity == "site"


def test_slow_case_is_reported_in_the_business_message(quotes):
    fr = svc.forecast_readiness("cfg_C", demo_activities("cfg_C", quotes["cfg_C"]), quotes["cfg_C"], 21)
    drivers = fr.result["slow_case_drivers"]
    assert drivers and 0 < drivers[0]["share_of_slow_runs"] <= 1
    assert "slowest 10% of runs" in fr.findings[0].business_message
