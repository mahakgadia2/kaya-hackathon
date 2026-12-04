"""E4 — modification engine (spec §20 cases 11, 12)."""
import math

import pytest

from equiva.engineering.fixtures import demo_spool_plan
from equiva.engineering.hydraulics import spool_delta_k, swamee_jain
from equiva.engineering.modifications import (LIBRARY, ModificationNotImplemented, apply_discharge_spool,
                                              evaluate_spool)
from equiva.schemas import CheckStatus, Classification, ModificationPlan, PerformanceCurve, SpoolGeometry

G = 9.80665


def _c_with_npshr(cat):
    c = cat["cfg_C"]
    return c.model_copy(update={"curves": c.curves + [PerformanceCurve(
        configuration_id="cfg_C", kind="npshr", poly_coeffs=[2.0, 0.0, 0.00022], q_min_valid=80, q_max_valid=120)]})


def test_library_has_five_types_one_implemented():
    assert {m.id for m in LIBRARY} == {"discharge_spool", "adapter_reducer", "mounting", "alt_impeller",
                                       "alt_motor"}
    assert [m.id for m in LIBRARY if m.implemented] == ["discharge_spool"]
    assert all(m.required_approvals and m.affected_parameters for m in LIBRARY)


def test_case_11_feasible_modification_changing_resistance(cat, system):
    before, after, new_failures = apply_discharge_spool(cat["cfg_C"], system, demo_spool_plan())
    qs = {op.scenario: op.q_m3h for op in after.operating_points}
    assert qs["Low resistance"] == pytest.approx(math.sqrt(65 / 0.0056), abs=0.01)   # 107.74
    assert qs["Nominal"] == pytest.approx(math.sqrt(65 / 0.0066), abs=0.01)          # 99.24
    assert qs["High resistance"] == pytest.approx(math.sqrt(65 / 0.0076), abs=0.01)  # 92.48
    assert all(c.status == CheckStatus.PASS for c in after.checks if c.requirement_key == "operating_flow")
    assert new_failures == []
    o = next(c for c in after.checks if c.requirement_key == "discharge_orientation")
    assert o.status == CheckStatus.PASS and "resolved by discharge spool" in o.message and o.requires_human_review
    # nozzle loads / supports for the spool stay UNKNOWN
    assert any(c.category == "unsupported" and "nozzle" in c.message.lower() for c in after.checks)


def test_spool_with_npshr_is_conditional(cat, system):
    e = evaluate_spool(_c_with_npshr(cat), system, demo_spool_plan())
    assert e.after.classification == Classification.CONDITIONAL_EQUIVALENT
    assert e.before.classification == Classification.CONDITIONAL_EQUIVALENT
    assert e.resolved_checks == ["discharge_orientation"]


def test_case_12_modification_causing_new_failure(cat, system):
    plan = demo_spool_plan().model_copy(update={"delta_k": 0.0012})
    _, after, new_failures = apply_discharge_spool(_c_with_npshr(cat), system, plan)
    q_nom = math.sqrt(65 / (0.003 + 0.0035 + 0.0012))
    assert q_nom < 99
    nom = next(c for c in after.checks if c.requirement_key == "operating_flow" and c.scenario == "Nominal")
    assert nom.status == CheckStatus.FAIL
    assert any(f.startswith("operating_flow [Nominal]") for f in new_failures)
    assert after.classification == Classification.INCOMPATIBLE


def test_delta_k_from_darcy_weisbach_geometry():
    g = SpoolGeometry(pipe_id_mm=102.3, length_m=2.0, roughness_mm=0.045, k_minor_sum=0.6)
    dk, d = spool_delta_k(g, "m3/h", q_ref_m3h=100.0)
    a = math.pi * 0.1023 ** 2 / 4
    v = (100 / 3600) / a
    re = v * 0.1023 / 1.43e-6
    f = 0.25 / math.log10(0.045 / 102.3 / 3.7 + 5.74 / re ** 0.9) ** 2
    dh = (f * 2.0 / 0.1023 + 0.6) * v * v / (2 * G)
    assert d["friction_factor"] == pytest.approx(f, rel=1e-9)
    assert dk == pytest.approx(dh / 100 ** 2, rel=1e-9)
    assert swamee_jain(re, 0.045, 102.3) == pytest.approx(f)


def test_geometry_plan_runs_and_states_reference_flow(cat, system):
    plan = ModificationPlan(candidate_id="cfg_C", type_id="discharge_spool",
                            geometry=SpoolGeometry(pipe_id_mm=102.3, length_m=2.0, k_minor_sum=0.6))
    e = evaluate_spool(cat["cfg_C"], system, plan)
    assert e.derivation is not None and e.delta_k > 0
    assert any("Darcy" in a and "Q=100" in a for a in e.assumptions)


def test_spool_velocity_check_is_reported(cat, system):
    e = evaluate_spool(cat["cfg_C"], system, demo_spool_plan())
    vmax = (math.sqrt(65 / 0.0056) / 3600) / (math.pi * 0.1023 ** 2 / 4)
    assert e.after.calculated_values["spool_velocity_max_m_s"] == pytest.approx(vmax, abs=1e-3)
    assert e.velocity_check.mandatory is False


def test_non_implemented_modification_is_refused(cat, system):
    plan = ModificationPlan(candidate_id="cfg_C", type_id="alt_impeller", delta_k=0.0)
    with pytest.raises(ModificationNotImplemented):
        evaluate_spool(cat["cfg_C"], system, plan)
