"""Each interface check cites only the submittal lines that support it, without duplicates; EN material grades."""
from equiva.engineering.interfaces import check_interfaces, field_evidence
from equiva.schemas import CheckStatus, EvidenceReference

DS = "data/demo/datasheets/CHL-HS100-260.pdf"


def _ds(text):
    return EvidenceReference(source_type="datasheet", file_or_url=DS, page=1, excerpt=text)


def _with_datasheet_lines(cfg):
    lines = ["Impeller: 262 mm     Speed: 1450 rpm", "Impeller: 262 mm     Speed: 1450 rpm",
             "Motor: 15 kW, IE3, 415 V, 50 Hz, 3 ph, FLA 27.2 A", "Discharge: DN100, side-horizontal",
             "Flanges: EN 1092-1 PN16", "Casing: EN-GJL-250"]
    return cfg.model_copy(update={"evidence": cfg.evidence + [_ds(t) for t in lines]})


def test_voltage_cites_motor_line_not_impeller(cat):
    cfg = _with_datasheet_lines(cat["cfg_C"])
    ev = field_evidence(cfg, "voltage")
    texts = [e.excerpt for e in ev if e.source_type == "datasheet"]
    assert texts == ["Motor: 15 kW, IE3, 415 V, 50 Hz, 3 ph, FLA 27.2 A"]
    assert any(e.source_type == "catalogue" for e in ev) or len(ev) == 1


def test_duplicates_removed_and_fallback_keeps_sources(cat):
    cfg = _with_datasheet_lines(cat["cfg_C"])
    allev = field_evidence(cfg, "no_such_key")
    keys = [(e.file_or_url, e.page, e.excerpt) for e in allev]
    assert len(keys) == len(set(keys)) == len(cfg.evidence) - 1


def test_interface_checks_use_selected_evidence(cat, system):
    cfg = _with_datasheet_lines(cat["cfg_C"])
    checks, _ = check_interfaces(cfg, system)
    o = next(c for c in checks if c.requirement_key == "discharge_orientation")
    assert [e.excerpt for e in o.submittal_evidence if e.source_type == "datasheet"] == \
        ["Discharge: DN100, side-horizontal"]


def test_en_gjl_grey_cast_iron_meets_cast_iron_or_better(cat, system):
    cfg = cat["cfg_C"].model_copy(update={"casing_material": "EN-GJL-250"})
    checks, _ = check_interfaces(cfg, system)
    m = next(c for c in checks if c.requirement_key == "casing_material")
    assert m.status == CheckStatus.PASS
