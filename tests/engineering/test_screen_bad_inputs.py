"""L14 — a judge's unseen or broken input to screen_substitution gets a plain ERROR saying what to fix, never an
exception and never a verdict. Offline: no key, empty LLM cache."""
import pytest

from equiva import llm
from equiva.services.screening_svc import screen_substitution

SPEC = "data/demo/spec_alpha.pdf"
TABLE = "data/screen_your_own/curve_table.example.csv"
PROJECT = "data/screen_your_own/project_data.example.json"


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path / "llm_cache")
    monkeypatch.setenv("EQUIVA_DOC_ROOTS", str(tmp_path))


def _file(tmp_path, name, data):
    p = tmp_path / name
    (p.write_bytes if isinstance(data, bytes) else p.write_text)(data)
    return str(p)


def refused(r, *words):
    assert r.status.value == "ERROR" and r.result["verdict"] is None and r.requires_human_review
    text = r.result["plain_summary"]
    assert all(w in text for w in words), text
    assert r.errors == [text] and r.missing_information


def test_missing_spec(tmp_path):
    refused(screen_substitution(str(tmp_path / "nope.pdf")), "spec_path", "file not found")


def test_spec_that_is_not_a_pdf(tmp_path):
    refused(screen_substitution(_file(tmp_path, "fake.pdf", "not a pdf")), "spec_path", "not a readable PDF")


def test_spec_of_a_disallowed_type(tmp_path):
    refused(screen_substitution(_file(tmp_path, "spec.txt", "pump")), "spec_path", "unsupported document type")


def test_datasheet_that_is_not_a_pdf(tmp_path):
    refused(screen_substitution(SPEC, datasheet_path=_file(tmp_path, "ds.pdf", b"\x00junk"), configuration_id="cfg_B"),
            "datasheet_path", "not a readable PDF")


def test_unknown_catalogue_id():
    refused(screen_substitution(SPEC, configuration_id="cfg_ZZZ"), "cfg_ZZZ", "not in the catalogue", "cfg_A")


def test_binary_curve_table(tmp_path):
    refused(screen_substitution(SPEC, curve_table_path=_file(tmp_path, "t.csv", b"\xff\xfe\x00junk"),
                                configuration_id="cfg_B"), "not a UTF-8 text CSV")


@pytest.mark.parametrize("body, words", [
    ("{not json", ("not valid JSON",)),
    ("[1, 2]", ("must be a JSON object",)),
    ('{"suction_pipe_id_mm": 125}', ("unknown key(s) suction_pipe_id_mm", 'go under "suction"')),
    ('{"suction": {"suction_pipe_mm": 125}}', ("unknown suction key(s) suction_pipe_mm",)),
    ('{"suction": {"suction_pipe_id_mm": "abc"}}', ("suction.suction_pipe_id_mm must be a number",)),
    ('{"discharge_pipe_id_mm": true}', ("discharge_pipe_id_mm must be a number",)),
    ('{"scenarios": "Nominal"}', ("'scenarios' must be a list of objects",)),
])
def test_malformed_project_data(tmp_path, body, words):
    refused(screen_substitution(SPEC, configuration_id="cfg_B", project_data_path=_file(tmp_path, "p.json", body)),
            *words)


def test_shipped_project_files_are_still_accepted():
    for path in ("data/demo/project_alpha.json", PROJECT, "data/blind/beta/project_data_beta.json"):
        from equiva.services.screening_svc import _project_data
        assert isinstance(_project_data(path), dict)


def test_valid_inputs_still_reach_a_verdict():
    r = screen_substitution(SPEC, curve_table_path=TABLE, configuration_id="cfg_B", project_data_path=PROJECT)
    assert r.result["verdict"] == "INCOMPATIBLE"
