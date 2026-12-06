"""A number extracted from a quote must appear in that quote (as written or as the same quantity in another unit).
Matches what Track 03 entries ProcuraCast ("every number is re-read from its quote") and TDSI showed."""
from equiva import config
from equiva.agents import docs, submittal_review
from equiva.schemas import Requirement
from equiva.services import product_svc


def test_number_as_written_is_found():
    assert docs.value_in_quote(-10, "degC", "Fluid temperature: -10 to 90 degC")
    assert docs.value_in_quote(90, "degC", "Fluid temperature: -10 to 90 degC")
    assert docs.value_in_quote(100, "DN", "Suction DN125 / Discharge DN100")
    assert docs.value_in_quote(50, "Hz", "Configuration: BRV-CW100/IMP230/1450/15kW/415V50Hz/TOP")
    assert docs.value_in_quote(1450, "rpm", "Speed: 1,450 rpm")
    assert docs.value_in_quote(None, None, "anything")                  # nothing extracted, nothing to check


def test_same_quantity_in_another_unit_is_found():
    assert docs.value_in_quote(1600, "kPa", "Max casing pressure: 16 bar")             # 16 x 100
    assert docs.value_in_quote(14.9, "kW", "Motor: 20 hp, TEFC, 460 V, 60 Hz, 3 ph")  # 20 x 0.7457 = 14.91, < 0.5 %
    assert docs.value_in_quote(32.2, "degC", "Max fluid temperature: 90 degF")         # (90 - 32) x 5/9


def test_a_number_the_quote_does_not_contain_is_refused():
    assert not docs.value_in_quote(1600, "bar", "Max casing pressure: 16 bar")    # recorded model output, 6 Dec
    assert not docs.value_in_quote(2500, "kPa", "Max casing pressure: 16 bar")
    assert not docs.value_in_quote(-90, "degC", "Fluid temperature: 10-90 degC")  # a range dash is not a sign
    assert not docs.value_in_quote(15, "kW", "Motor: 20 hp")                      # 14.91 kW, 0.6 % off
    assert not docs.value_in_quote(60, "Hz", "Configuration: 415V50Hz")
    assert not docs.value_in_quote(100, "m3/h", "")


def test_recorded_wrong_casing_pressure_is_not_pushed_into_the_configuration(monkeypatch):
    # The gemini-2.5-flash recording of pump A's datasheet reads "Max casing pressure: 16 bar" as 1600 bar, which
    # used to enter the configuration as 160,000 kPa. Replayed from .llm_cache/ (no key, no live call).
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "GEMINI_MODEL", "gemini-2.5-flash")
    r = product_svc.extract_requirements("data/demo/spec_alpha.pdf")
    reqs = [Requirement.model_validate(x) for x in r.result["requirements"]]
    out = submittal_review.review(reqs, ["data/demo/datasheets/DMA-ES100-250.pdf"])
    assert out["mode"] == "CACHED"
    assert "max_casing_pressure_kpa" not in out["config_updates"]
    assert any("max_casing_pressure_kpa" in w and "not in its own quote" in w for w in out["warnings"])
    fixture = submittal_review.review(reqs, ["data/demo/datasheets/DMA-ES100-250.pdf"], force_fixture=True)
    assert fixture["config_updates"]["max_casing_pressure_kpa"] == 1600       # rule-based reader: 16 bar x 100
