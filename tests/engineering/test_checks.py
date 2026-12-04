"""E2/E3 — scenarios, suction, motor, interfaces, classification (spec §20 cases 1–7)."""
import math

import pytest

from equiva.engineering.classify import classify
from equiva.engineering.verify import verify
from equiva.schemas import Check, CheckStatus, Classification, PerformanceCurve

G = 9.80665
RHO = 999.9


def by(result, key, scenario=None):
    return [c for c in result.checks if c.requirement_key == key and (scenario is None or c.scenario == scenario)]


def test_case_01_all_candidates_match_nominal_duty(cat, system):
    for cid in ("cfg_A", "cfg_B", "cfg_C"):
        r = verify(cat[cid], system).result
        (chk,) = by(r, "operating_flow", "Nominal")
        assert chk.status == CheckStatus.PASS
        op = next(o for o in r.operating_points if o.scenario == "Nominal")
        assert op.q_m3h == pytest.approx(100.0, abs=0.01) and op.h_m == pytest.approx(35.0, abs=0.01)


def test_case_02_b_fails_high_resistance_and_is_incompatible(cat, system):
    r = verify(cat["cfg_B"], system).result
    (hi,) = by(r, "operating_flow", "High resistance")
    assert hi.status == CheckStatus.FAIL
    assert hi.observed == "90.45 m3/h"
    assert hi.margin == pytest.approx(math.sqrt(45 / 0.0055) - 91, abs=1e-3) and hi.margin < 0
    assert r.classification == Classification.INCOMPATIBLE


def test_case_03_a_is_direct_equivalent(cat, system):
    r = verify(cat["cfg_A"], system).result
    assert r.classification == Classification.DIRECT_EQUIVALENT
    assert all(c.status == CheckStatus.PASS for c in r.checks if c.mandatory and c.category != "unsupported")


def test_nominal_pass_but_off_design_fail_is_never_direct():
    checks = [Check(requirement_key="operating_flow", category="hydraulic", scenario="Nominal",
                    status=CheckStatus.PASS),
              Check(requirement_key="operating_flow", category="hydraulic", scenario="High",
                    status=CheckStatus.FAIL)]
    assert classify(checks) == Classification.INCOMPATIBLE
    # Even a fail an implemented modification could address is at best CONDITIONAL, never DIRECT.
    checks[1].resolvable_by_modification = "discharge_spool"
    assert classify(checks) == Classification.CONDITIONAL_EQUIVALENT
    # A fail only a non-implemented modification could address stays INCOMPATIBLE.
    checks[1].resolvable_by_modification = "alt_impeller"
    assert classify(checks) == Classification.INCOMPATIBLE


def test_unsupported_analyses_always_reported_as_unknown(cat, system):
    r = verify(cat["cfg_A"], system).result
    uns = [c for c in r.checks if c.category == "unsupported"]
    assert {c.requirement_key for c in uns} >= {"nozzle_loads", "pipe_stress", "foundation_structural",
                                                "hydraulic_transients", "protection_coordination"}
    assert all(c.status == CheckStatus.UNKNOWN and c.requires_human_review for c in uns)


def test_npsh_and_power_hand_calculation_pump_a_nominal(cat, system):
    r = verify(cat["cfg_A"], system).result
    v = (100 / 3600) / (math.pi * 0.125 ** 2 / 4)
    npsha = (401.3 - 1.0) * 1000 / (RHO * G) + v * v / (2 * G)
    assert r.calculated_values["npsha_m[Nominal]"] == pytest.approx(npsha, abs=1e-3)
    assert r.calculated_values["npshr_m[Nominal]"] == pytest.approx(1.8 + 0.0002 * 100 ** 2, abs=1e-6)
    p_hyd = RHO * G * (100 / 3600) * 35 / 1000
    assert p_hyd == pytest.approx(9.54, abs=0.01)
    eta = -0.02 + 0.016 * 100 - 0.00008 * 100 ** 2
    assert eta == pytest.approx(0.78)
    assert r.calculated_values["hydraulic_kw[Nominal]"] == pytest.approx(p_hyd, abs=1e-3)
    assert r.calculated_values["shaft_kw[Nominal]"] == pytest.approx(p_hyd / eta, abs=1e-3)
    assert p_hyd / eta == pytest.approx(12.2, abs=0.05)


def test_case_04_inadequate_suction_margin(cat, system):
    s = system.model_copy(update={"suction": system.suction.model_copy(update={"p_suction_abs_kpa": 40.0})})
    r = verify(cat["cfg_A"], s).result
    low = by(r, "npsh_margin", "Low resistance")[0]
    q = math.sqrt(55 / 0.0045)
    v = (q / 3600) / (math.pi * 0.125 ** 2 / 4)
    margin = (40.0 - 1.0) * 1000 / (RHO * G) + v * v / (2 * G) - (1.8 + 0.0002 * q * q)
    assert margin < 1.5
    assert low.status == CheckStatus.FAIL
    assert r.classification == Classification.INCOMPATIBLE


def test_npsh_unknown_without_project_criterion(cat, system):
    s = system.model_copy(update={"suction": system.suction.model_copy(update={"required_npsh_margin_m": None})})
    r = verify(cat["cfg_A"], s).result
    assert all(c.status == CheckStatus.UNKNOWN for c in by(r, "npsh_margin"))
    assert r.classification == Classification.INSUFFICIENT_EVIDENCE


def test_missing_npshr_curve_is_unknown_not_pass(cat, system):
    r = verify(cat["cfg_C"], system).result
    assert all(c.status == CheckStatus.UNKNOWN for c in by(r, "npsh_margin"))
    assert r.classification == Classification.INSUFFICIENT_EVIDENCE


def test_case_05_excessive_motor_load(cat, system):
    small = cat["cfg_A"].model_copy(update={"motor_kw": 11.0})
    r = verify(small, system).result
    nominal = by(r, "motor_loading", "Nominal")[0]
    assert RHO * G * (100 / 3600) * 35 / 1000 / 0.78 > 11.0
    assert nominal.status == CheckStatus.FAIL
    assert r.classification == Classification.INCOMPATIBLE


def test_case_06_voltage_frequency_mismatch(cat, system):
    r = verify(cat["cfg_D"], system).result
    assert by(r, "voltage")[0].status == CheckStatus.FAIL
    assert by(r, "frequency")[0].status == CheckStatus.FAIL
    assert r.classification == Classification.INCOMPATIBLE


def test_case_07_missing_performance_curve(cat, system):
    a = cat["cfg_A"]
    no_head = a.model_copy(update={"curves": [c for c in a.curves if c.kind != "head"]})
    r = verify(no_head, system).result
    assert all(c.status == CheckStatus.UNKNOWN for c in by(r, "operating_flow"))
    assert r.classification == Classification.INSUFFICIENT_EVIDENCE


def test_missing_voltage_requirement_blocks(cat, system):
    s = system.model_copy(update={"requirements": [r for r in system.requirements if r.key != "voltage"]})
    r = verify(cat["cfg_A"], s).result
    assert by(r, "voltage")[0].status == CheckStatus.UNKNOWN
    assert r.classification == Classification.INSUFFICIENT_EVIDENCE


def test_interface_checks_cite_spec_and_submittal(cat, system):
    r = verify(cat["cfg_C"], system).result
    o = by(r, "discharge_orientation")[0]
    assert o.status == CheckStatus.FAIL and o.resolvable_by_modification == "discharge_spool"
    assert o.spec_evidence and o.spec_evidence[0].page == 2
    assert o.submittal_evidence and o.submittal_evidence[0].source_type == "catalogue"


def test_casing_pressure_hand_calc(cat, system):
    r = verify(cat["cfg_C"], system).result
    c = by(r, "static_pressure")[0]
    p = 350 + 65 * RHO * G / 1000
    assert c.status == CheckStatus.PASS
    assert c.margin == pytest.approx(1600 - p, abs=0.1)
    assert c.requires_human_review  # Rev A vs Rev B conflict must stay visible


def test_npshr_supplied_makes_c_conditional_only_via_modification(cat, system):
    c = cat["cfg_C"]
    npshr = PerformanceCurve(configuration_id="cfg_C", kind="npshr", poly_coeffs=[2.0, 0.0, 0.00022],
                             q_min_valid=80, q_max_valid=120)
    c2 = c.model_copy(update={"curves": c.curves + [npshr]})
    r = verify(c2, system).result
    # Orientation fail is resolvable by the implemented spool -> CONDITIONAL, never DIRECT.
    assert r.classification == Classification.CONDITIONAL_EQUIVALENT
