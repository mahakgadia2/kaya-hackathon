"""Reader v2 (after the T2 real-document run, docs/REAL_T2.md): options, alternatives, several values on one line and
metering lines are not taken as the requirement. Synthetic text written for these tests (values unrelated to the
real documents or the blind set)."""
from __future__ import annotations

from pathlib import Path

import pymupdf

from equiva.engineering.equipment.switchgear_reader import looks_like_switchgear, read_datasheet, read_spec

ROOT = Path(__file__).resolve().parents[2]


def _tmp(body: str, name: str) -> str:
    doc = pymupdf.open()
    doc.new_page().insert_textbox(pymupdf.Rect(40, 40, 555, 800), body, fontsize=10)
    target = ROOT / "data" / "demo" / "swgr1" / f"_tmp_v2_{name}.pdf"
    doc.save(target)
    return str(target.relative_to(ROOT))


def _spec(body: str, name: str):
    p = _tmp(body, name)
    try:
        return read_spec(p)
    finally:
        (ROOT / p).unlink()


def test_bracketed_editor_options_are_not_requirements():
    v, _, w = _spec("SECTION 26 24 13 SWITCHBOARDS [SYNTHETIC]\nSystem voltage: [600Y/347 V] [415Y/240 V].\n"
                    "Enclosure: [NEMA 3R].\n", "brackets")
    assert "nominal_voltage_v" not in v and "enclosure_required" not in v
    assert any("option" in x or "different values" in x for x in w)


def test_or_alternatives_across_lines_are_not_requirements():
    v, _, w = _spec("SWITCHBOARDS [SYNTHETIC]\nThe board shall operate on a 600Y/347 or\n415Y/240 volt, 50 Hz system.\n"
                    "Enclosures: Type 3R or Type 12.\n", "or")
    assert "nominal_voltage_v" not in v and "enclosure_required" not in v
    assert v["frequency_hz"] == 50                                    # a single stated value is still read
    assert any("option" in x for x in w)


def test_two_values_on_one_line_are_a_conflict():
    cfg, w = read_datasheet_tmp("Make: DEMO-V2 [SYNTHETIC]\nEnclosure rating IP42 - IP55\n")
    assert cfg.enclosure is None and any("enclosure" in x for x in w)


def read_datasheet_tmp(body: str):
    p = _tmp(body, "ds")
    try:
        return read_datasheet(p)
    finally:
        (ROOT / p).unlink()


def test_metering_and_instrument_lines_do_not_set_the_system():
    v, _, _ = _spec("SWITCHBOARDS [SYNTHETIC]\nMeter: current per phase and 3-phase total.\n"
                    "Potential transformers: 120 V, 50 Hz secondary.\nShunt trip coils: 125 V dc.\n"
                    "Single-phase protection relay.\n", "meter")
    assert not {"phases", "frequency_hz", "nominal_voltage_v"} & set(v)


def test_a_plain_requirement_is_still_read():
    v, _, w = _spec("SWITCHBOARDS [SYNTHETIC]\nService: 600Y/347 V, 3-phase, 4-wire, 50 Hz.\n"
                    "Main bus: 1200 A.\nEnclosure: NEMA 12.\n", "plain")
    assert (v["nominal_voltage_v"], v["voltage_to_ground_v"], v["phases"], v["wires"], v["frequency_hz"]) == \
        (600, 347, 3, 4, 50)
    assert v["required_bus_a"] == 1200 and v["enclosure_required"] == "NEMA 12" and w == []


def test_a_switchboard_heading_is_recognised_without_a_bus_rating():
    p = _tmp("SECTION 26 24 13\nSWITCHBOARDS [SYNTHETIC]\nPART 1 - GENERAL\nRatings as shown on the drawings.\n",
             "title")
    q = _tmp("SECTION 26 24 13 SWITCHBOARDS [SYNTHETIC]\nProvide a pump control panel.\n", "pump")
    try:
        assert looks_like_switchgear(p)
        assert not looks_like_switchgear(q)                           # any pump mention keeps the pump path
    finally:
        (ROOT / p).unlink()
        (ROOT / q).unlink()
