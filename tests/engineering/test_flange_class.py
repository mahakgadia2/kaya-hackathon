"""Flange pressure class: EN 1092 PN and ASME Class ratings (gap found by the blind US-unit package, 5 Dec).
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
    ("PN16", "not stated clearly", False),
    ("Class 125", "Class 125", True), ("Class 125", "ASME Class 250", True), ("Class 300", "Class 150", False),
    ("Class 150", "150#", True),
    ("PN16", "Class 150", None), ("Class 150", "PN16", None),                       # no exact equivalence
    ("Class 125", "flat face", None), ("rated for the system", "PN16", None),
])
def test_flange_class_rule(required, observed, verdict):
    assert _flange_class_rule(required, observed) is verdict
