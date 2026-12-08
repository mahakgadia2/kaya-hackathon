"""T6: market lead-time priors. Expected values are worked by hand from the cited figures and the stated spread
(P90/P50 = P50/P10 = 1.4), never taken from the module under test."""
import numpy as np
import pytest

from equiva.commercial import leadtime_priors as lp

WOODMAC = "https://www.woodmac.com/news/opinion/mind-the-gap-tackling-supply-chain-challenges-in-the-electric-td-sector/"


def test_switchgear_prior_is_the_cited_average_with_an_assumed_spread():
    p = lp.percentiles("switchgear")
    assert p["available"] and p["p50_weeks"] == 44                   # "an average of 44 weeks"
    assert p["p10_weeks"] == pytest.approx(31.4, abs=0.05)            # 44 / 1.4 = 31.43
    assert p["p90_weeks"] == pytest.approx(61.6, abs=0.05)            # 44 x 1.4 = 61.6
    assert p["provenance"] == {"p50": "REAL_SOURCE", "p10": "ENGINEERING_ASSUMPTION",
                               "p90": "ENGINEERING_ASSUMPTION"}
    assert p["source"]["url"] == WOODMAC
    assert p["quote"] == "while switchgear edged down to an average of 44 weeks."
    assert "proxy" in p["applicability"]


def test_lv_switchgear_class_maps_to_the_switchgear_prior():
    assert lp.percentiles("lv_switchgear")["category"] == "switchgear"


def test_transformer_figures_are_the_quoted_ones():
    assert lp.percentiles("power_transformer")["p50_weeks"] == 128
    assert lp.percentiles("gsu_transformer")["p50_weeks"] == 143
    d = lp.percentiles("distribution_transformer")
    assert d["p90_weeks"] == 104                                      # "up to 2 years" = 104 weeks, read as P90
    assert d["provenance"]["p90"] == "REAL_SOURCE" and d["provenance"]["p50"] == "ENGINEERING_ASSUMPTION"
    assert d["p50_weeks"] == pytest.approx(74.3, abs=0.05)            # 104 / 1.4 = 74.29
    assert d["p10_weeks"] == pytest.approx(53.1, abs=0.05)            # 104 / 1.96 = 53.06
    assert d["source"]["url"] == "https://www.osti.gov/biblio/2309697"
    assert "up to 2 years" in d["quote"]


@pytest.mark.parametrize("cat", ["ups", "centrifugal_pump"])
def test_categories_without_a_cited_source_have_no_numbers(cat):
    p = lp.percentiles(cat)
    assert not p["available"] and p["p50_weeks"] is None and p["source"] is None
    assert "No cited public lead-time survey" in p["fallback"]
    assert lp.prob_within(20, p) is None
    assert lp.check_quote(1, p) is None
    with pytest.raises(lp.PriorError):
        lp.sample_days(p, np.random.default_rng(0), 10)


def test_unknown_category_is_refused():
    with pytest.raises(lp.PriorError):
        lp.percentiles("chiller")


def test_chance_within_target_matches_the_lognormal_percentiles():
    p = lp.percentiles("switchgear")
    assert lp.prob_within(44, p) == pytest.approx(0.5, abs=1e-9)
    assert lp.prob_within(44 * 1.4, p) == pytest.approx(0.9, abs=1e-6)
    assert lp.prob_within(44 / 1.4, p) == pytest.approx(0.1, abs=1e-6)
    assert lp.prob_within(0, p) == 0.0
    d = lp.percentiles("distribution_transformer")
    assert lp.prob_within(104, d) == pytest.approx(0.9, abs=1e-6)


def test_seeded_samples_reproduce_the_percentiles():
    p = lp.percentiles("switchgear")
    w = lp.sample_days(p, np.random.default_rng(11), 200_000) / 7
    assert np.percentile(w, [10, 50, 90]) == pytest.approx([44 / 1.4, 44, 61.6], rel=0.01)


def test_a_quote_below_the_market_p10_is_flagged_never_changed():
    p = lp.percentiles("switchgear")
    assert "shorter than the market P10" in lp.check_quote(10, p)     # 10 < 31.4
    assert lp.check_quote(40, p) is None
    assert lp.check_quote(None, p) is None


def test_describe_names_the_source_and_what_is_assumed():
    line = lp.describe(lp.percentiles("switchgear"))
    assert "Wood Mackenzie" in line and "P50 from" in line and "ENGINEERING_ASSUMPTION" in line
    assert "No market lead-time prior" in lp.describe(lp.percentiles("ups"))


# --- forecast integration (T6). The demo forecasts pass no category, so their numbers are unchanged. ---------------
from equiva.commercial.forecast import ForecastError, forecast  # noqa: E402
from equiva.engineering.fixtures import demo_activities, demo_quotes  # noqa: E402
from equiva.schemas import ScheduleActivity  # noqa: E402
from equiva.services import commercial_svc as svc  # noqa: E402

DELIVERY_ONLY = [ScheduleActivity(id="delivery", name="Supply & delivery", duration_days=0)]
FROM_PO = {"by_availability": {"UNKNOWN": {"min_factor": 1, "mode_factor": 1, "max_factor": 1, "extra_days_max": 0}},
           "trigger_offsets_days": {"from PO": 0}}


def _quote(lo, hi):
    q = demo_quotes()["cfg_C"]
    return q.model_copy(update={"lead_time_days_min": lo, "lead_time_days_max": hi, "lead_time_trigger": "from PO"})


def test_category_adds_the_prior_without_changing_the_quoted_forecast():
    q = demo_quotes()["cfg_C"]
    acts = demo_activities("cfg_C", q)
    base = forecast("cfg_C", acts, q, 21, seed=7)
    with_prior = forecast("cfg_C", acts, q, 21, seed=7, equipment_category="lv_switchgear")
    assert base.market_prior is None
    assert (with_prior.p10_ready_day, with_prior.p50_ready_day, with_prior.p90_ready_day,
            with_prior.prob_ready_by_target) == (base.p10_ready_day, base.p50_ready_day, base.p90_ready_day,
                                                 base.prob_ready_by_target)
    mp = with_prior.market_prior
    assert mp["category"] == "switchgear" and not mp["delivery_from_prior"]
    assert mp["quote_check"] and "shorter than the market P10" in mp["quote_check"]   # 14 d = 2 wk < 31.4 wk
    assert mp["prob_delivery_by_target_under_prior"] == pytest.approx(0.0, abs=1e-6)  # 3 weeks vs median 44


def test_a_quote_inside_the_market_range_is_not_flagged():
    f = forecast("x", DELIVERY_ONLY, _quote(280, 320), None, n_samples=500, seed=1, assumptions=FROM_PO,
                 equipment_category="switchgear")
    assert f.market_prior["quote_check"] is None                                       # 320 d = 45.7 wk > 31.4


def test_no_quoted_lead_time_uses_the_prior_and_says_so():
    f = forecast("x", DELIVERY_ONLY, _quote(None, None), 44 * 7, n_samples=20000, seed=3, assumptions=FROM_PO,
                 equipment_category="switchgear")
    assert f.market_prior["delivery_from_prior"] is True
    assert f.p50_ready_day == pytest.approx(44 * 7, rel=0.02)                          # median 308 d, offset 0
    assert f.p90_ready_day == pytest.approx(44 * 7 * 1.4, rel=0.02)
    assert f.prob_ready_by_target == pytest.approx(0.5, abs=0.02)
    assert any("Quote states no lead time" in a for a in f.assumptions)
    assert any("Wood Mackenzie" in a for a in f.assumptions)


def test_no_lead_time_and_no_prior_stays_unknown():
    with pytest.raises(ForecastError, match="No market lead-time prior"):
        forecast("x", DELIVERY_ONLY, _quote(None, None), None, n_samples=100, assumptions=FROM_PO,
                 equipment_category="ups")
    with pytest.raises(ForecastError, match="no lead-time prior category"):
        forecast("x", DELIVERY_ONLY, _quote(70, 70), None, n_samples=100, assumptions=FROM_PO,
                 equipment_category="chiller")


def test_service_flags_the_short_quote_and_cites_the_source():
    q = demo_quotes()["cfg_C"]
    r = svc.forecast_readiness("cfg_C", demo_activities("cfg_C", q), q, 21, equipment_category="lv_switchgear")
    assert r.requires_human_review
    assert any(f.severity == "warning" and "market P10" in f.message for f in r.findings)
    ev = [e for e in r.evidence if e.file_or_url == WOODMAC]
    assert ev and ev[0].provenance.value == "REAL_SOURCE" and "44 weeks" in ev[0].excerpt
    plain = svc.forecast_readiness("cfg_C", demo_activities("cfg_C", q), q, 21)
    assert plain.result["market_prior"] is None and not any(e.file_or_url == WOODMAC for e in plain.evidence)


def test_leadtime_prior_tool():
    r = svc.leadtime_prior("lv_switchgear", 44)
    assert r.status.value == "OK" and r.calculated_values["p50_weeks"] == 44
    assert r.calculated_values["prob_within_target"] == pytest.approx(0.5, abs=1e-4)
    assert r.evidence[0].file_or_url == WOODMAC and r.model_used is None
    u = svc.leadtime_prior("ups")
    assert u.status.value == "NEEDS_HUMAN" and u.calculated_values == {} and u.result["available"] is False
    assert svc.leadtime_prior("chiller").status.value == "NEEDS_HUMAN"


def test_leadtime_prior_is_an_mcp_tool():
    from equiva.mcp_server import TOOLS
    assert "leadtime_prior" in {t.__name__ for t in TOOLS}
