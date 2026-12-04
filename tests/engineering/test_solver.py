"""E1 — curves & operating-point solver. Expected values: closed form Q = sqrt(H0/(a+K)), never the solver."""
import math

import pytest

from equiva.engineering.curves import CurveModel, OutOfDomainError, get_curve
from equiva.engineering.solver import solve_operating_point
from equiva.engineering.units import gpm_interpretations, k_to_m3h
from equiva.schemas import CheckStatus, OperatingScenario, PerformanceCurve

PUMPS = {"A": (55.0, 0.002), "B": (45.0, 0.001), "C": (65.0, 0.003)}
SCEN = {"Low": 0.0025, "Nominal": 0.0035, "High": 0.0045}
# Hand-checked table from CLAUDE.md / spec §15 (rounded to 2 dp).
TABLE = {("A", "Low"): 110.55, ("B", "Low"): 113.39, ("C", "Low"): 108.71,
         ("A", "Nominal"): 100.00, ("B", "Nominal"): 100.00, ("C", "Nominal"): 100.00,
         ("A", "High"): 91.99, ("B", "High"): 90.45, ("C", "High"): 93.09}


def curve(h0, a, lo=80, hi=120, cid="x"):
    return PerformanceCurve(configuration_id=cid, kind="head", poly_coeffs=[h0, 0.0, -a],
                            q_min_valid=lo, q_max_valid=hi)


def scen(k, name="s", unit="m3/h"):
    return OperatingScenario(name=name, k_system=k, k_flow_unit=unit, q_min=0, q_max=1000)


@pytest.mark.parametrize("pump,sc", list(TABLE))
def test_demo_table_closed_form(pump, sc):
    h0, a = PUMPS[pump]
    k = SCEN[sc]
    expected = math.sqrt(h0 / (a + k))
    op = solve_operating_point(CurveModel(curve(h0, a)), scen(k, sc))
    assert op.status == CheckStatus.PASS and op.n_intersections == 1
    assert op.q_m3h == pytest.approx(expected, abs=0.01)
    assert round(expected, 2) == pytest.approx(TABLE[(pump, sc)], abs=0.005)  # table itself is right


@pytest.mark.parametrize("k,expected", [(0.0026, 107.74), (0.0036, 99.24), (0.0046, 92.48)])
def test_c_with_spool_delta_k(k, expected):
    op = solve_operating_point(CurveModel(curve(65.0, 0.003)), scen(k))
    assert op.q_m3h == pytest.approx(math.sqrt(65.0 / (0.003 + k)), abs=0.01)
    assert op.q_m3h == pytest.approx(expected, abs=0.01)


def test_out_of_domain_evaluation_refused():
    m = CurveModel(curve(55, 0.002))
    with pytest.raises(OutOfDomainError):
        m.evaluate(79.9)
    with pytest.raises(OutOfDomainError):
        m.evaluate(120.5)
    assert m.try_evaluate(130) is None


def test_tabulated_curve_matches_analytic():
    qs = [80, 88, 96, 104, 112, 120]
    tab = PerformanceCurve(configuration_id="x", kind="head", q_points=qs, y_points=[55 - 0.002 * q * q for q in qs],
                           q_min_valid=80, q_max_valid=120)
    op = solve_operating_point(CurveModel(tab), scen(0.0045))
    assert op.q_m3h == pytest.approx(math.sqrt(55 / 0.0065), abs=0.3)


def test_tabulated_domain_never_wider_than_points():
    tab = PerformanceCurve(configuration_id="x", kind="head", q_points=[90, 100, 110], y_points=[40, 35, 30],
                           q_min_valid=60, q_max_valid=150)
    m = CurveModel(tab)
    assert (m.q_min, m.q_max) == (90, 110)
    with pytest.raises(OutOfDomainError):
        m.evaluate(85)


def test_case_09_out_of_range_interpolation_gives_unknown():
    # K so small that the true intersection (sqrt(55/0.0025)=148) lies beyond the verified 120 m3/h.
    op = solve_operating_point(CurveModel(curve(55, 0.002)), scen(0.0005))
    assert op.status == CheckStatus.UNKNOWN and op.q_m3h is None
    assert "no intersection within verified curve range" in op.note.lower()
    # And an intersection below the domain:
    op2 = solve_operating_point(CurveModel(curve(55, 0.002)), scen(0.02))
    assert op2.status == CheckStatus.UNKNOWN and "below 80" in op2.note


def test_multiple_intersections_flagged():
    # Rising-then-falling pump curve crossed twice by the system curve.
    c = PerformanceCurve(configuration_id="x", kind="head", poly_coeffs=[-20, 1.2, -0.006], q_min_valid=40,
                         q_max_valid=140)
    s = OperatingScenario(name="s", k_system=0.0, h_static_m=35.0, q_min=0, q_max=1000)
    op = solve_operating_point(CurveModel(c), s)
    assert op.status == CheckStatus.UNKNOWN and op.n_intersections == 2
    assert "stability analysis" in op.note


def test_k_bound_to_its_flow_unit():
    # K given per (m3/s)^2: H = K_s * Q_s^2 ; same physical system as K=0.0035 per (m3/h)^2.
    k_s = 0.0035 * 3600 ** 2
    assert k_to_m3h(k_s, "m3/s") == pytest.approx(0.0035, rel=1e-9)
    op = solve_operating_point(CurveModel(curve(55, 0.002)), scen(k_s, unit="m3/s"))
    assert op.q_m3h == pytest.approx(100.0, abs=0.01)
    k_ls = 0.0035 * 3.6 ** 2
    assert solve_operating_point(CurveModel(curve(55, 0.002)), scen(k_ls, unit="L/s")).q_m3h == pytest.approx(100, abs=0.01)


def test_case_08_ambiguous_gpm_both_readings():
    r = gpm_interpretations(440)
    assert r["US gpm"] == pytest.approx(440 * 3.785411784 * 60 / 1000, rel=1e-6)   # 99.93
    assert r["Imperial gpm"] == pytest.approx(440 * 4.54609 * 60 / 1000, rel=1e-6)  # 120.01


def test_curve_locking_rejects_other_configuration(cat):
    a = cat["cfg_A"]
    bad = a.model_copy(update={"curves": [a.curves[0].model_copy(update={"configuration_id": "cfg_B"})]})
    m, issue = get_curve(bad, "head")
    assert m is None and "belongs to configuration cfg_B" in issue
    wrong_speed = a.model_copy(update={"curves": [a.curves[0].model_copy(update={"speed_rpm": 2900})]})
    m, issue = get_curve(wrong_speed, "head")
    assert m is None and "speed" in issue
