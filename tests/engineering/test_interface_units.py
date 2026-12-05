"""Interface checks on US-style inputs (gaps seen in the blind US-unit run, 5 Dec): ASME flange classes, footprint
limits in inches/feet.
Values here are generic, not taken from the blind package."""
import pytest

from equiva.engineering.interfaces import _flange_class_rule, _pressure_rating


@pytest.mark.parametrize("text, expected", [
    ("PN16", ("PN", 16)), ("EN 1092-1 PN 25", ("PN", 25)), ("Class 125", ("Class", 125)),
    ("ASME B16.1 Class 125 FF", ("Class", 125)), ("150#", ("Class", 150)), ("300 lb RF", ("Class", 300)),
    ("flat face", None),
])
def test_pressure_rating_parsing(text, expected):
    assert _pressure_rating(text) == expected


@pytest.mark.parametrize("required, observed, verdict", [
    ("PN16", "PN16", True), ("PN16", "PN25", True), ("PN16", "PN10", False),     # unchanged EN behaviour
    ("PN16", "not stated clearly", None), ("PN16", "flat face, drilled EN 1092-1", None),   # unreadable -> UNKNOWN (L16)
    ("Class 125", "Class 125", True), ("Class 125", "ASME Class 250", True), ("Class 300", "Class 150", False),
    ("Class 150", "150#", True),
    ("PN16", "Class 150", None), ("Class 150", "PN16", None),                       # no exact equivalence
    ("Class 125", "flat face", None), ("rated for the system", "PN16", None),
])
def test_flange_class_rule(required, observed, verdict):
    assert _flange_class_rule(required, observed) is verdict


# --- footprint limit units (second generic defect seen in the blind US-unit run) -----------------------------
from types import SimpleNamespace  # noqa: E402

from equiva.engineering import interfaces  # noqa: E402
from equiva.schemas import CheckStatus  # noqa: E402


@pytest.mark.parametrize("unit, value, mm_per_unit", [
    ("mm", "1300 x 600", 1.0), (None, "1300 x 600", 1.0), ("in", "60 x 30", 25.4), (None, "60 x 30 in", 25.4),
    (None, '60" x 30"', 25.4), ("ft", "5 x 2.5", 304.8), ("m", "1.3 x 0.6", 1000.0), ("cubits", "3 x 2", None),
])
def test_length_unit_of_a_footprint_limit(unit, value, mm_per_unit):
    assert interfaces._length_to_mm(unit, value) == mm_per_unit


def _footprint(req_value, req_unit, footprint_mm, monkeypatch):
    req = SimpleNamespace(value=req_value, unit=req_unit, mandatory=False, evidence=[], key="max_footprint")
    monkeypatch.setattr(interfaces, "_req", lambda system, key: req)
    captured = {}
    monkeypatch.setattr(interfaces, "_mk", lambda key, cat, r, c, status, required, observed, msg, **kw:
                        captured.update(status=status, required=required, msg=msg) or captured)
    return interfaces._footprint_check(SimpleNamespace(footprint_mm=footprint_mm), None, [])


def test_footprint_in_inches_is_converted_not_read_as_mm(monkeypatch):
    # 60 x 30 in = 1524 x 762 mm; a 1200 x 700 mm baseplate fits (it would "exceed" 60 x 30 mm)
    r = _footprint("60 x 30", "in", (1200.0, 700.0), monkeypatch)
    assert r["status"] == CheckStatus.PASS and "1524 x 762 mm" in r["required"]
    r = _footprint("60 x 30", "in", (1600.0, 700.0), monkeypatch)
    assert r["status"] == CheckStatus.FAIL


def test_footprint_unchanged_for_mm_and_unknown_for_unrecognised_units(monkeypatch):
    assert _footprint("1300 x 600", "mm", (1250.0, 550.0), monkeypatch)["status"] == CheckStatus.PASS
    assert _footprint("1300 x 600", "mm", (1350.0, 550.0), monkeypatch)["status"] == CheckStatus.FAIL
    r = _footprint("3 x 2", "cubits", (1000.0, 500.0), monkeypatch)
    assert r["status"] == CheckStatus.UNKNOWN and "not recognised" in r["msg"]


# ---- found by the real-datasheet dry run (L15) -----------------------------------------------------------------
from equiva.engineering.interfaces import _voltage_rule  # noqa: E402


@pytest.mark.parametrize("required, observed, verdict", [
    ("415", 415, True),          # equal
    ("415", 400, None),          # 400 V motor on 415 V: |15| <= 5 % of 400 -> engineer confirms (IEC 60034-1 zone A)
    ("400", 415, None),          # 415 V motor on 400 V: |15| <= 5 % of 415
    ("415", 380, False),         # |35| > 5 % of 380 = 19
    ("415", 460, False),         # the demo's 60 Hz pump D stays a FAIL
    ("415", None, None),
])
def test_voltage_within_iec_zone_a_is_unknown_not_fail(required, observed, verdict):
    assert _voltage_rule(required, observed) is verdict


def test_shutoff_head_comes_from_a_curve_that_starts_at_zero_flow(cat, system):
    from equiva.engineering.interfaces import check_interfaces
    from equiva.schemas import PerformanceCurve
    a = cat["cfg_A"]   # H = 55 - 0.002 Q^2, so H(0) = 55 m
    head = PerformanceCurve(configuration_id="cfg_A", kind="head", poly_coeffs=[55.0, 0.0, -0.002],
                            q_min_valid=0.0, q_max_valid=140.0)
    cfg = a.model_copy(update={"shutoff_head_m": None, "max_casing_pressure_kpa": 1600,
                               "curves": [head] + [cv for cv in a.curves if cv.kind != "head"]})
    chk = next(c for c in check_interfaces(cfg, system)[0] if c.requirement_key == "static_pressure")
    rho = system.suction.density_kg_m3
    expected = 350 + 55.0 * rho * 9.80665 / 1000          # static 350 kPa + 55 m of water
    assert chk.status.value == "PASS" and chk.observed == f"{expected:.0f} kPa"
    assert "published head at zero flow" in chk.message
    # a curve that does not reach zero flow states no shutoff head: still UNKNOWN, never extrapolated
    cut = cfg.model_copy(update={"curves": [head.model_copy(update={"q_min_valid": 60.0})]
                                 + [cv for cv in a.curves if cv.kind != "head"]})
    chk = next(c for c in check_interfaces(cut, system)[0] if c.requirement_key == "static_pressure")
    assert chk.status.value == "UNKNOWN" and "shutoff head" in chk.message


def test_too_much_flow_is_not_called_only(cat, system):
    from equiva.services import engineering_svc
    from equiva.schemas import PerformanceCurve
    a = cat["cfg_A"]   # a stronger pump: H = 70 - 0.002 Q^2 overshoots the 99-101 m3/h nominal window
    strong = a.model_copy(update={"curves": [PerformanceCurve(configuration_id="cfg_A", kind="head",
                                                              poly_coeffs=[70.0, 0.0, -0.002], q_min_valid=60.0,
                                                              q_max_valid=140.0)]
                                  + [cv for cv in a.curves if cv.kind != "head"]})
    msgs = [f.business_message for f in engineering_svc.verify_candidate(strong, system).findings]
    nominal = next(m for m in msgs if m and "design condition" in m)
    assert "too much flow" in nominal and "above the required" in nominal and " only " not in nominal
