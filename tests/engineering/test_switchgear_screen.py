"""SWGR-1 through the documents path: rule-based reader -> verify_switchgear -> screen_substitution, and the MCP tool.
Expected values are the hand calculations in test_switchgear.py's docstring."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pymupdf
import pytest

from equiva.engineering.equipment.switchgear_reader import (build_system, looks_like_switchgear, read_datasheet,
                                                            read_spec)
from equiva.schemas import ToolStatus
from equiva.services import engineering_svc, screening_svc

ROOT = Path(__file__).resolve().parents[2]
D = "data/demo/swgr1/"
SPEC = D + "SWGR1_spec_section_26_24_13.pdf"
PROJECT = D + "swgr1_project_data.json"
A, B, C = (D + "SWGR1_A_DEMO-MFR-ALPHA.pdf", D + "SWGR1_B_DEMO-MFR-BRAVO.pdf", D + "SWGR1_C_DEMO-MFR-CHARLIE.pdf")


def test_spec_reader_cites_every_value():
    values, reqs, warnings = read_spec(SPEC)
    assert values == {"nominal_voltage_v": 480, "voltage_to_ground_v": 277, "phases": 3, "wires": 4,
                      "frequency_hz": 60, "required_bus_a": 2000, "required_sccr_ka": 65,
                      "enclosure_required": "NEMA 1", "cable_entry_required": "top"}
    assert warnings == []
    pages = dict((i + 1, p.get_text()) for i, p in enumerate(pymupdf.open(ROOT / SPEC)))
    for r in reqs:
        for ev in r.evidence:
            assert ev.page == 1 and ev.excerpt in pages[1]


def test_datasheet_reader_b_is_80pct_rated():
    cfg, warnings = read_datasheet(B)
    assert warnings == []
    assert cfg.manufacturer == "DEMO-MFR-BRAVO [SYNTHETIC]"
    assert cfg.main_breaker_a == 2000 and cfg.main_breaker_100pct_rated is False
    assert cfg.field_evidence["main_breaker_100pct_rated"].excerpt == "Main breaker: 2000 A, 80 % rated (standard)"
    assert cfg.provenance.value == "SYNTHETIC_DEMO"


def test_datasheet_reader_c_pull_section():
    cfg, _ = read_datasheet(C)
    assert cfg.cable_entry == ["bottom"]
    assert (cfg.pull_section_width_mm, cfg.pull_section_weight_kg) == (600, 280)


def test_conflicting_datasheet_value_is_left_unknown():
    """A datasheet that states the main breaker as both 100 % and 80 % rated: flagged, never resolved."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_textbox(pymupdf.Rect(40, 40, 555, 800),
                        "Manufacturer: DEMO-MFR-X [SYNTHETIC]\nMain breaker: 2000 A, 100 % rated\n"
                        "Main breaker: 2000 A, 80 % rated\nMain bus rating: 2000 A", fontsize=10)
    target = ROOT / "data" / "demo" / "swgr1" / "_tmp_conflict.pdf"
    doc.save(target)
    try:
        cfg, warnings = read_datasheet(str(target.relative_to(ROOT)))
    finally:
        target.unlink()
    assert cfg.main_breaker_100pct_rated is None
    assert any("main_breaker_100pct_rated" in w for w in warnings)


def test_routing_is_strict():
    assert looks_like_switchgear(SPEC)
    assert not looks_like_switchgear("data/demo/spec_alpha.pdf")


@pytest.mark.parametrize("sheet,verdict,status", [(A, "DIRECT_EQUIVALENT", ToolStatus.OK),
                                                  (B, "INCOMPATIBLE", ToolStatus.NEEDS_HUMAN),
                                                  (C, "CONDITIONAL_EQUIVALENT", ToolStatus.NEEDS_HUMAN)])
def test_screen_substitution_accepts_switchgear(sheet, verdict, status):
    r = screening_svc.screen_substitution(SPEC, sheet, project_data_path=PROJECT)
    assert r.result["verdict"] == verdict and r.status == status
    assert r.result["equipment_class"] == "lv_switchgear"
    assert r.requires_human_review and r.model_used is None
    cv = r.calculated_values
    assert cv["available_fault_ka[normal_2n_shared]"] == pytest.approx(53.896, abs=0.002)
    assert cv["available_fault_ka[partner_side_out]"] == pytest.approx(58.136, abs=0.002)
    assert cv["available_fault_ka[closed_transition_retransfer]"] == pytest.approx(63.148, abs=0.002)


def test_b_fails_on_the_real_system_not_the_datasheet():
    r = screening_svc.screen_substitution(SPEC, B, project_data_path=PROJECT, equipment_type="switchboard")
    fails = [c for c in r.result["engineering_result"]["checks"] if c["status"] == "FAIL"]
    assert {c["scenario"] for c in fails} == {"partner_side_out", "closed_transition_retransfer"}
    assert all(c["requirement_key"] == "main_device_continuous_load" for c in fails)
    assert r.calculated_values["main_device_duty_a[partner_side_out]"] == pytest.approx(1.25 * 1750)
    assert "2187.5 A exceeds 2000 A" in r.result["plain_summary"]


def test_c_repair_is_evaluated():
    r = screening_svc.screen_substitution(SPEC, C, project_data_path=PROJECT)
    rep = r.result["repair"]
    assert rep["repair_id"] == "top_entry_pull_section" and rep["verdict"] == "CONDITIONAL_EQUIVALENT"
    assert rep["engineering_result"]["calculated_values"]["floor_load_kpa"] == pytest.approx(
        3380 * 9.80665 / (4.2 * 1.524) / 1000, abs=0.001)


def test_without_project_data_the_real_system_is_unknown():
    r = screening_svc.screen_substitution(SPEC, A)
    assert r.result["verdict"] == "INSUFFICIENT_EVIDENCE"


def test_medium_voltage_is_out_of_scope():
    r = screening_svc.screen_substitution(SPEC, A, project_data_path=PROJECT,
                                          equipment_type="medium voltage switchgear")
    assert r.result["verdict"] == screening_svc.OUT_OF_SCOPE


def test_switchgear_needs_exactly_one_datasheet():
    r = screening_svc.screen_substitution(SPEC, f"{A};{B}", project_data_path=PROJECT)
    assert r.status == ToolStatus.ERROR


def test_bad_project_data_is_reported():
    bad = ROOT / "data" / "demo" / "swgr1" / "_tmp_bad.json"
    bad.write_text('{"sources": [{"name": "TX", "kind": "nuclear"}]}', encoding="utf-8")
    try:
        r = screening_svc.screen_substitution(SPEC, A, project_data_path=str(bad.relative_to(ROOT)))
    finally:
        bad.unlink()
    assert r.status == ToolStatus.ERROR and "project data" in r.errors[0]


def test_verify_switchgear_tool_accepts_dicts_and_refuses_unimplemented_repair():
    system, _ = build_system(SPEC, PROJECT)
    cfg, _ = read_datasheet(C)
    r = engineering_svc.verify_switchgear(cfg.model_dump(mode="json"), system.model_dump(mode="json"))
    assert r.result["classification"].value == "CONDITIONAL_EQUIVALENT"
    r2 = engineering_svc.verify_switchgear(cfg, system, repair_id="hundred_percent_main")
    assert r2.status == ToolStatus.NEEDS_HUMAN and r2.errors


def test_mcp_lists_the_new_tools():
    from equiva.mcp_server import server
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert {"verify_switchgear", "list_equipment_classes", "screen_substitution"} <= names


def test_list_equipment_classes():
    r = engineering_svc.list_equipment_classes()
    ids = {c["id"] for c in r.result}
    assert ids == {"centrifugal_pump", "lv_switchgear"}
    sw = next(c for c in r.result if c["id"] == "lv_switchgear")
    assert any("Arc-flash" in u for u in sw["unknown_list"])
