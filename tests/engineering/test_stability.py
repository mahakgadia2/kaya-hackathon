"""U3 — rubric 'known uncertainty': a verdict that changes within ±3 % head is fragile (factor 0, human review).
Expected values are closed form: Q = sqrt(f·H0 / (f·a + K)) for a head curve scaled by f."""
import math

import pytest

from equiva.engineering import stability
from equiva.engineering.fixtures import demo_clarified_config, demo_spool_plan, load_catalogue, load_system
from equiva.engineering.modifications import evaluate_spool
from equiva.services import engineering_svc as svc


def q(f, h0, a, k):
    return math.sqrt(f * h0 / (f * a + k))


def test_scale_head_is_vertical_scaling(cat):
    b = stability.scale_head(cat["cfg_B"], 0.97)
    head = next(c for c in b.curves if c.kind == "head")
    assert head.poly_coeffs == pytest.approx([45 * 0.97, 0.0, -0.001 * 0.97])
    other = {c.kind: c for c in cat["cfg_B"].curves}
    assert all(c.model_dump() == other[c.kind].model_dump() for c in b.curves if c.kind != "head")


def test_C_with_spool_is_fragile_at_minus_3pct_head():
    system = load_system()
    cfg, plan = demo_clarified_config("cfg_C"), demo_spool_plan("cfg_C")
    e = evaluate_spool(stability.scale_head(cfg, 0.97), system, plan)
    nominal = next(op for op in e.after.operating_points if op.scenario == "Nominal")
    assert nominal.q_m3h == pytest.approx(q(0.97, 65, 0.003, 0.0035 + 0.0001), abs=0.01)   # 98.41 < 99
    r = svc.evaluate_modification(cfg, system, plan)
    assert r.result["after"]["classification"] == "CONDITIONAL_EQUIVALENT"
    assert r.calculated_values["verdict_stable_head_pm3pct"] is False
    assert any("spans a threshold" in a for a in r.assumptions)
    assert r.confidence_score == pytest.approx(0.65)          # known-uncertainty factor 0 (weight 0.10)


def test_B_incompatible_is_robust_even_though_the_failing_check_moves(cat, system):
    # -3 %: High 89.8 < 91; 0 %: High 90.45 < 91; +3 %: Nominal 101.15 > 101 -> INCOMPATIBLE throughout
    assert q(0.97, 45, 0.001, 0.0045) < 91 and q(1.03, 45, 0.001, 0.0035) > 101
    r = svc.verify_candidate(cat["cfg_B"], system)
    assert r.calculated_values["verdict_stable_head_pm3pct"] is True


def test_fragile_verdict_scores_lower_than_the_same_verdict_when_stable(cat, system):
    """Same pump and evidence; only the sensitivity result differs -> exactly the 0.10 weight x (0.5 or 1.0)."""
    cfg = cat["cfg_A"]
    from equiva.engineering.verify import verify
    v = verify(cfg, system).result
    base = svc._quality(cfg, system, v.operating_points, v.checks, [])
    stable = svc._quality(cfg, system, v.operating_points, v.checks, [],
                          stability.Stability(True, v.classification))
    fragile = svc._quality(cfg, system, v.operating_points, v.checks, [],
                           stability.Stability(False, v.classification, {"-3%": "INCOMPATIBLE"}))
    assert stable.score == base.score
    assert fragile.score < stable.score and fragile.requires_human_review
    assert fragile.factors["known_uncertainty"] == 0.0
