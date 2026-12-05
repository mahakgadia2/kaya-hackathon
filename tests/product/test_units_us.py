"""Generic US-unit support (added before the blind package was frozen). Expected values from exact definitions:
1 US gal = 3.785411784 L, 1 ft = 0.3048 m, 1 psi = 6.894757293 kPa, 1 hp = 745.699872 W, 1 lb = 0.45359237 kg."""
import pytest

from equiva.agents import spec_intel, submittal_review as sr
from equiva.agents.units_norm import flow_factor_to_m3h, head_factor_to_m, normalise
from equiva.schemas import DataProvenance, ExtractionMethod

GPM = 3.785411784e-3 * 60   # m3/h per US gpm


def test_pressure_units_including_psia():
    assert normalise("suction_abs_pressure", 30, "psia")["value"] == pytest.approx(206.843, abs=1e-3)
    assert normalise("static_pressure", 10, "psig")["value"] == pytest.approx(68.948, abs=1e-3)
    assert normalise("static_pressure", 2, "bar")["value"] == pytest.approx(200.0)


def test_flow_and_head_factors():
    assert flow_factor_to_m3h("US gpm")[0] == pytest.approx(GPM)
    assert flow_factor_to_m3h("L/s")[0] == pytest.approx(3.6)
    f, why = flow_factor_to_m3h("gpm")
    assert f is None and "US or Imperial" in why          # never guessed
    assert head_factor_to_m("ft")[0] == 0.3048


def test_scenario_in_us_units_is_converted_exactly():
    # H[ft] = 0.0012 * Q[US gpm]^2, allowed 250-300 US gpm
    x = spec_intel.SpecExtraction(scenarios=[spec_intel.XScenario(
        name="Design", k_system=0.0012, k_flow_unit_as_written="US gpm", q_min=250, q_max=300,
        flow_unit_as_written="US gpm", head_unit_as_written="ft", page=1, excerpt="not on page")])
    scen, warn = spec_intel.build_scenarios(x, [(1, "")], "t", "t.pdf", ExtractionMethod.LLM, DataProvenance.USER_PROVIDED)
    s = scen[0]
    assert s.q_min == pytest.approx(250 * GPM) and s.q_max == pytest.approx(300 * GPM)
    # same physical point: Q = 280 gpm -> H = 0.0012*280^2 ft = 94.08 ft = 28.6756 m
    q_m3h = 280 * GPM
    assert s.k_system * q_m3h ** 2 == pytest.approx(0.0012 * 280 ** 2 * 0.3048, rel=1e-12)


def test_scenario_with_bare_gpm_is_refused():
    x = spec_intel.SpecExtraction(scenarios=[spec_intel.XScenario(
        name="Design", k_system=0.001, q_min=100, q_max=120, flow_unit_as_written="GPM", head_unit_as_written="ft",
        page=1, excerpt="x")])
    scen, warn = spec_intel.build_scenarios(x, [(1, "")], "t", "t.pdf", ExtractionMethod.LLM, DataProvenance.USER_PROVIDED)
    assert scen == [] and "US or Imperial" in warn[0]


@pytest.mark.parametrize("field,num,txt,unit,expected", [
    ("max_casing_pressure_kpa", 150, None, "psi", 150 * 6.894757293168),
    ("max_casing_pressure_kpa", 10, None, "bar", 1000),
    ("max_casing_pressure_kpa", 99, None, "furlongs", None),          # unknown unit: not guessed
    ("shutoff_head_m", 100, None, "ft", 30.48),
    ("max_fluid_temp_c", 212, None, "°F", 100.0),
    ("motor_kw", 10, None, "hp", 7.45699872),
    ("weight_kg", 100, None, "lb", 45.359237),
    ("impeller_mm", 8, None, "in", 203.2),
    ("footprint_mm", None, "40 x 20 in", None, (1016.0, 508.0)),
    ("footprint_mm", None, "1200 x 500", "mm", (1200.0, 500.0)),
])
def test_datasheet_values_converted_to_si(field, num, txt, unit, expected):
    v = sr.XValue(field=field, value_number=num, value_text=txt, unit_as_written=unit, page=1, excerpt="x")
    got = sr._to_config_value(v)
    if isinstance(expected, tuple):
        assert got == pytest.approx(expected)
    elif expected is None:
        assert got is None
    else:
        assert got == pytest.approx(expected)


@pytest.mark.parametrize("val,unit,expected", [
    ("48 x 20 in", "in", "1219.2 x 508"),     # inches -> mm
    ("48 x 20", "inches", "1219.2 x 508"),
    ("1500 x 700 mm", "mm", "1500 x 700"),
    ("1500 x 700", None, "1500 x 700"),       # no unit written: SI spec, kept as mm
])
def test_spec_footprint_normalised_to_mm(val, unit, expected):
    n = spec_intel._footprint_to_mm(val, unit)
    assert n["value"] == expected and n["unit"] == "mm"


def test_footprint_in_inches_compares_correctly_with_datasheet_in_inches():
    """Spec limit 48 x 20 in vs datasheet 45 x 18 in: complies (both end up in mm)."""
    from equiva.schemas import Requirement
    req = Requirement(key="max_footprint", label="Footprint", **{k: v for k, v in spec_intel._footprint_to_mm("48 x 20", "in").items() if k in ("value", "unit")})
    got = sr._to_config_value(sr.XValue(field="footprint_mm", value_text="45 x 18 in", page=1, excerpt="x"))
    assert sr._compare("footprint", req.value, got) is True
