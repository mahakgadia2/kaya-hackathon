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
