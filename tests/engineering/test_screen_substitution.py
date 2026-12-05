"""U2 — one-call screening (documents -> verdict) and the curve-table reader. Offline: no key, empty LLM cache,
so document steps run in labelled FIXTURE mode. Expected flows are closed form: Q = sqrt(H0 / (a + K))."""
import math

import pymupdf
import pytest

from equiva import llm
from equiva.agents.docs import DocumentAccessDenied
from equiva.engineering import curve_table
from equiva.engineering.curve_table import CurveTableError
from equiva.services.screening_svc import screen_substitution

SPEC = "data/demo/spec_alpha.pdf"
PROJECT = "data/screen_your_own/project_data.example.json"
TABLE = "data/screen_your_own/curve_table.example.csv"
DS = "data/demo/datasheets/"
K = {"Low resistance": 0.0025, "Nominal": 0.0035, "High resistance": 0.0045}


def q(h0, a, k):
    return math.sqrt(h0 / (a + k))


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path / "llm_cache")


def flows(r):
    return {op["scenario"]: op["q_m3h"] for op in r.result["engineering_result"]["operating_points"]}


def test_catalogue_B_with_datasheet_is_incompatible_with_a_question_for_the_manufacturer():
    r = screen_substitution(SPEC, datasheet_path=DS + "BRV-CW100.pdf", configuration_id="cfg_B",
                            project_data_path=PROJECT)
    assert r.result["verdict"] == "INCOMPATIBLE" and r.requires_human_review
    for name, k in K.items():
        assert flows(r)[name] == pytest.approx(q(45, 0.001, k), abs=0.01)
    assert "operating_flow [High resistance]" in r.result["plain_summary"]
    assert "rpm" in r.result["plain_summary"] and "not evidence" in r.result["plain_summary"]
    assert [s["tool"] for s in r.result["steps"]] == ["extract_requirements", "review_submittal", "verify_candidate",
                                                      "screen_speed_or_impeller_change"]
    assert {s["mode"] for s in r.result["steps"][:2]} == {"FIXTURE"} and r.model_used is None


def test_documents_and_curve_table_alone_reproduce_the_catalogue_result():
    """No catalogue: the pump is built from its datasheet + the 9-point table (PCHIP)."""
    r = screen_substitution(SPEC, datasheet_path=DS + "BRV-CW100.pdf", curve_table_path=TABLE,
                            project_data_path=PROJECT)
    assert r.result["verdict"] == "INCOMPATIBLE"
    for name, k in K.items():
        assert flows(r)[name] == pytest.approx(q(45, 0.001, k), abs=0.05)
    cfg = r.result["configuration"]
    assert cfg["motor_kw"] == 15 and cfg["speed_rpm"] == 1450                   # from the datasheet
    assert {c["kind"] for c in cfg["curves"]} == {"head", "efficiency", "npshr"}  # table + datasheet NPSHr
    # the datasheet states no casing pressure rating, so no speed/impeller estimate can be made — and it says so
    assert "static_pressure" in r.result["plain_summary"]


def test_C_is_insufficient_and_the_undeclared_deviation_is_reported():
    r = screen_substitution(SPEC, datasheet_path=DS + "CHL-HS100-260.pdf", configuration_id="cfg_C",
                            project_data_path=PROJECT)
    assert r.result["verdict"] == "INSUFFICIENT_EVIDENCE"
    assert "npsh_margin" in r.result["plain_summary"] and "not declared" in r.result["plain_summary"]
    assert r.result["speed_or_impeller"] is None          # only run for INCOMPATIBLE


def test_A_is_direct():
    r = screen_substitution(SPEC, datasheet_path=DS + "DMA-ES100-250.pdf", configuration_id="cfg_A",
                            project_data_path=PROJECT)
    assert r.result["verdict"] == "DIRECT_EQUIVALENT" and r.status.value == "OK"
    assert flows(r)["High resistance"] == pytest.approx(q(55, 0.002, 0.0045), abs=0.01)


def test_non_pump_spec_is_handed_to_a_human(tmp_path, monkeypatch):
    pdf = tmp_path / "transformer_spec.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Specification: 2500 kVA cast-resin transformer, 11/0.433 kV, Dyn11, "
                                         "impedance 6 %. Switchgear interface per section 4.")
    doc.save(pdf)
    monkeypatch.setenv("EQUIVA_DOC_ROOTS", str(tmp_path))
    r = screen_substitution(str(pdf))
    assert r.result["verdict"] == "OUT_OF_SCOPE" and r.result["steps"] == []     # nothing was screened
    assert "transformer" in r.result["plain_summary"] and r.status.value == "NEEDS_HUMAN"
    r2 = screen_substitution(SPEC, equipment_type="screw pump")
    assert r2.result["verdict"] == "OUT_OF_SCOPE"


def test_bad_table_is_an_error_not_a_verdict(tmp_path, monkeypatch):
    bad = tmp_path / "t.csv"
    bad.write_text("q_gpm,head_m\n100,30\n200,28\n300,25\n", encoding="utf-8")
    monkeypatch.setenv("EQUIVA_DOC_ROOTS", str(tmp_path))
    r = screen_substitution(SPEC, curve_table_path=str(bad), configuration_id="cfg_B")
    assert r.status.value == "ERROR" and r.result["verdict"] is None
    assert "US or Imperial" in r.result["plain_summary"]


# ---- curve table reader -------------------------------------------------------------------------------------

def test_units_convert_and_each_curve_keeps_its_own_domain():
    curves, warnings = curve_table.parse(
        "q_gpm_us,head_ft,efficiency_pct,npshr_ft\n"
        "300,120,60,\n400,115,70,10\n500,108,74,12\n600,99,73,15\n", "cfg_x")
    by = {c.kind: c for c in curves}
    assert by["head"].q_points[0] == pytest.approx(300 * 0.227124707)          # US gpm -> m3/h
    assert by["head"].y_points[0] == pytest.approx(120 * 0.3048)
    assert by["efficiency"].y_points[1] == pytest.approx(0.70)
    assert by["npshr"].q_min_valid == pytest.approx(400 * 0.227124707)          # blank first cell: domain starts later
    assert by["head"].q_min_valid == pytest.approx(300 * 0.227124707) and not warnings


@pytest.mark.parametrize("text, msg", [
    ("q_gpm,head_m\n1,3\n2,2\n3,1\n", "US or Imperial"),
    ("q_m3h,head\n1,3\n2,2\n3,1\n", "unit missing"),
    ("q_m3h,head_m\n1,3\n1,2\n3,1\n", "strictly increase"),
    ("q_m3h,head_m\n1,3\n2,2\n", "at least 3"),
    ("q_m3h,head_m,efficiency\n1,3,80\n2,2,82\n3,1,81\n", "fraction"),
    ("q_m3h,efficiency\n1,0.5\n2,0.6\n3,0.6\n", "head column is required"),
    ("q_m3h,head_m,head_ft\n1,3,9\n2,2,6\n3,1,3\n", "two columns"),
    ("q_m3h,head_m\n1,3\n2,abc\n3,1\n", "not a number"),
])
def test_implausible_tables_are_refused(text, msg):
    with pytest.raises(CurveTableError, match=msg):
        curve_table.parse(text, "cfg_x")


def test_rising_head_is_a_warning_not_silently_accepted():
    _, warnings = curve_table.parse("q_m3h,head_m\n1,30\n2,31\n3,29\n", "cfg_x")
    assert any("rises" in w for w in warnings)


def test_table_outside_allowed_folders_is_refused(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("q_m3h,head_m\n1,3\n2,2\n3,1\n", encoding="utf-8")
    with pytest.raises(DocumentAccessDenied):
        curve_table.load(str(p), "cfg_x")
