"""U1 — affinity-law speed / impeller screening. Expected values are closed form, never from the function under test.

Quadratic pump H = H0 - a·Q² scaled by s:  H_s(Q) = s²·H0 - a·Q²,  so in a system H = hs + K·Q²
    Q_op(s) = sqrt((s²·H0 - hs) / (a + K))     and the s that puts Q_op exactly on a flow limit q is
    s(q) = sqrt((q²·(a + K) + hs) / H0).
"""
import math
import sys
from pathlib import Path

import pytest

from equiva.engineering import affinity
from equiva.engineering.curves import get_curve
from equiva.engineering.fixtures import load_catalogue, load_system
from equiva.engineering.verify import verify
from equiva.schemas import CheckStatus
from equiva.services import engineering_svc as svc

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from gen_cases import build, generate  # noqa: E402

EPS = 2e-5   # bisection tolerance 1e-5 in s, plus rounding


def s_at(q, h0, a, k, hs=0.0):
    return math.sqrt((q * q * (a + k) + hs) / h0)


def _poly(coeffs, q):
    return sum(c * q ** i for i, c in enumerate(coeffs))


def test_scaled_curves_follow_the_affinity_laws(cat):
    b = cat["cfg_B"]
    s = 1.03
    sb = affinity.scale_configuration(b, s, "speed")
    for kind, n in (("head", 2), ("efficiency", 0), ("npshr", 2)):
        orig = next(c for c in b.curves if c.kind == kind)
        new = next(c for c in sb.curves if c.kind == kind)
        for q in (85.0, 100.0, 115.0):
            assert _poly(new.poly_coeffs, s * q) == pytest.approx(s ** n * _poly(orig.poly_coeffs, q), rel=1e-12)
        assert new.q_min_valid == pytest.approx(s * orig.q_min_valid)
        assert new.q_max_valid == pytest.approx(s * orig.q_max_valid)
    assert sb.speed_rpm == pytest.approx(1450 * s) and sb.impeller_mm == b.impeller_mm
    assert affinity.scale_configuration(b, s, "impeller").impeller_mm == pytest.approx(230 * s)
    if b.shutoff_head_m is not None:
        assert sb.shutoff_head_m == pytest.approx(b.shutoff_head_m * s * s)
    # curves stay locked to the same configuration
    head, err = get_curve(sb, "head")
    assert head is not None and err is None


def test_tabulated_curves_scale_too():
    case = next(c for c in generate(12, seed=7) if c.head_form == "tabulated")
    s = 0.95
    sc = affinity.scale_configuration(case.config, s, "speed")
    o = next(c for c in case.config.curves if c.kind == "head")
    n = next(c for c in sc.curves if c.kind == "head")
    assert n.q_points == pytest.approx([s * q for q in o.q_points])
    assert n.y_points == pytest.approx([s * s * y for y in o.y_points])


def test_case_B_window_matches_closed_form(cat, system):
    """B (45 - 0.001Q²) fails only at high resistance (90.45 < 91). Raise s until High reaches 91 m3/h; Nominal
    (99-101) caps it at 101 first; Low (100-115) would allow up to 115/113.39."""
    r = affinity.screen(cat["cfg_B"], system)
    lo = s_at(91, 45, 0.001, 0.0045)            # 1.006043
    hi = min(s_at(101, 45, 0.001, 0.0035), s_at(115, 45, 0.001, 0.0025))   # 1.01 (Nominal binds)
    assert not r.already_feasible and len(r.windows) == 1
    w = r.windows[0]
    assert w.s_min == pytest.approx(lo, abs=EPS) and w.s_max == pytest.approx(hi, abs=EPS)
    assert w.binding_low == ["operating_flow [High resistance]"]
    assert w.binding_high == ["operating_flow [Nominal]"]
    assert r.options["speed"]["windows"][0] == pytest.approx([1450 * lo, 1450 * hi], abs=0.05)
    assert r.options["speed"]["drive_frequency_hz"][0] == pytest.approx([50 * lo, 50 * hi], abs=0.01)
    assert r.options["impeller"]["windows"][0] == pytest.approx([230 * lo, 230 * hi], abs=0.01)
    assert "casing" in r.options["impeller"]["note"]          # enlarging needs a casing that accepts it
    # independent check: at the window's middle the real verifier passes every affected check
    mid = affinity.scale_configuration(cat["cfg_B"], (w.s_min + w.s_max) / 2, "speed")
    assert all(c.status == CheckStatus.PASS for c in verify(mid, system).result.checks if affinity.affected(c))


def test_case_A_already_works_and_its_window_is_the_nominal_tolerance(cat, system):
    r = affinity.screen(cat["cfg_A"], system)        # A gives exactly 100 at Nominal (99-101)
    assert r.already_feasible and r.nearest_s == 1.0
    assert r.windows[0].s_min == pytest.approx(0.99, abs=EPS) and r.windows[0].s_max == pytest.approx(1.01, abs=EPS)


def test_missing_npshr_cannot_be_scaled_away(cat, system):
    out = svc.screen_speed_or_impeller_change(cat["cfg_C"], system)
    assert out.result["windows_s"] == [] and out.result["nearest_s"] is None
    assert out.result["classification_unchanged"] == "INSUFFICIENT_EVIDENCE"
    assert "npsh" in out.findings[0].business_message.lower() and "missing" in out.findings[0].business_message
    assert "discharge_orientation" in out.result["not_addressed"]


def test_tool_is_an_estimate_never_evidence(cat, system):
    out = svc.screen_speed_or_impeller_change(cat["cfg_B"], system)
    assert out.result["classification_unchanged"] == "INCOMPATIBLE"     # B is not upgraded
    assert out.status.value == "NEEDS_HUMAN" and out.requires_human_review and out.model_used is None
    assert out.confidence_score <= 0.5
    q = out.result["clarification_questions"][0]
    assert "certified" in q and "rpm" in q and "mm" in q
    assert any("not evidence" in a for a in out.assumptions)


def _closed_form_interval(case):
    """s-interval where every scenario's operating flow is inside its allowed range AND inside the scaled verified
    curve domain s·[q_min_valid, q_max_valid] (Q_op(s)/s = sqrt((H0 - hs/s²)/(a+K)))."""
    p = case.params
    head = next(c for c in case.config.curves if c.kind == "head")
    lo, hi = affinity.SEARCH
    for sc in case.system.scenarios:
        k, hs = sc.k_system, sc.h_static_m
        lo = max(lo, s_at(sc.q_min, p["H0"], p["a"], k, hs))
        hi = min(hi, s_at(sc.q_max, p["H0"], p["a"], k, hs))
        for qv, is_lower in ((head.q_min_valid, True), (head.q_max_valid, False)):
            room = p["H0"] - qv * qv * (p["a"] + k)
            if is_lower:      # Q_op/s >= qv_min
                if room <= 0:
                    return None
                lo = max(lo, math.sqrt(hs / room)) if hs > 0 else lo
            elif room > 0:    # Q_op/s <= qv_max
                if hs <= 0:
                    return None
                hi = min(hi, math.sqrt(hs / room))
    return (lo, hi) if lo <= hi else None


UNSEEN = [c for c in generate(140, seed=424242) if c.head_form == "polynomial"][::4]   # ~24 cases, ~30 s
_checked = {"edges": 0, "windows": 0}


@pytest.mark.parametrize("case", UNSEEN, ids=lambda c: c.id)
def test_unseen_cases_match_closed_form(case):
    """Equiva's window must sit inside the closed-form flow/domain interval; edges bound by a flow limit must equal
    the closed-form s for that limit; a closed-form interval Equiva rejects must be rejected by a non-flow check."""
    p = case.params
    r = affinity.screen(case.config, case.system)
    cf = _closed_form_interval(case)
    scen = {s.name: s for s in case.system.scenarios}
    for w in r.windows:
        _checked["windows"] += 1
        assert cf is not None and cf[0] - EPS <= w.s_min and w.s_max <= cf[1] + EPS, (cf, w)
        for edge, binding, side in ((w.s_min, w.binding_low, "low"), (w.s_max, w.binding_high, "high")):
            flows = [b for b in binding if b.startswith("operating_flow [")]
            if not flows:
                continue
            sc = scen[flows[0][len("operating_flow ["):-1]]
            q = sc.q_min if side == "low" else sc.q_max
            assert edge == pytest.approx(s_at(q, p["H0"], p["a"], sc.k_system, sc.h_static_m), abs=EPS)
            _checked["edges"] += 1
    if cf is not None and cf[1] - cf[0] > 2 * affinity.GRID_STEP and not r.windows:
        mid = (cf[0] + cf[1]) / 2
        blocking = [c.requirement_key for c in verify(affinity.scale_configuration(case.config, mid, "speed"),
                                                      case.system).result.checks
                    if affinity.affected(c) and c.status != CheckStatus.PASS]
        assert blocking and "operating_flow" not in blocking, blocking


def test_unseen_comparison_was_not_vacuous():
    if _checked["windows"] == 0:     # run on its own: do the work here
        for c in UNSEEN:
            test_unseen_cases_match_closed_form(c)
    assert _checked["windows"] >= 5 and _checked["edges"] >= 8, _checked
