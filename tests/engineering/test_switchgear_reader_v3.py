"""Reader v3 (after the T2 blind-set reveal, docs/BLIND_T2.md): datasheet values are also read from 'label | value'
rows, from a table label whose value is on the next line, and from sentences such as 'the rating is 42 kA'.
Synthetic text written for these tests; labels, values and layout differ from the blind set."""
from __future__ import annotations

from pathlib import Path

import pymupdf

from equiva.engineering.equipment.switchgear_reader import read_datasheet

ROOT = Path(__file__).resolve().parents[2]


def _ds(body: str, name: str):
    doc = pymupdf.open()
    doc.new_page().insert_textbox(pymupdf.Rect(40, 40, 555, 800), body, fontsize=10)
    target = ROOT / "data" / "demo" / "swgr1" / f"_tmp_v3_{name}.pdf"
    doc.save(target)
    rel = str(target.relative_to(ROOT))
    try:
        return read_datasheet(rel)
    finally:
        target.unlink()


def test_pipe_delimited_rows_are_read_with_their_quotes():
    cfg, w = _ds("TEST-GEAR [SYNTHETIC]\nBus rating | 1600 A\nShort-circuit current rating | 42 kA\n"
                 "Main breaker | 1600 A, 100% rated\nMain breaker interrupting rating | 42 kA\n"
                 "Feeder breaker interrupting rating | 35 kA\nWidth | 2400 mm\nDepth | 900 mm\nWeight | 1,850 kg\n",
                 "pipe")
    assert (cfg.bus_rating_a, cfg.short_circuit_rating_ka, cfg.main_breaker_a) == (1600, 42, 1600)
    assert (cfg.main_interrupting_ka, cfg.feeder_interrupting_ka) == (42, 35)
    assert (cfg.width_mm, cfg.depth_mm, cfg.weight_kg) == (2400, 900, 1850)
    assert cfg.field_evidence["feeder_interrupting_ka"].excerpt == "Feeder breaker interrupting rating | 35 kA"
    assert cfg.field_evidence["weight_kg"].excerpt == "Weight | 1,850 kg"


def test_table_label_with_value_on_next_line():
    cfg, _ = _ds("TEST-GEAR [SYNTHETIC]\nMain breaker\n1200 A, standard rated\nWeight\n2,640 lb\n", "cells")
    assert cfg.main_breaker_a == 1200
    assert cfg.main_breaker_100pct_rated is False
    assert cfg.weight_kg == round(2640 * 0.45359237, 1)              # unit converted, never guessed
    assert cfg.field_evidence["main_breaker_a"].excerpt == "Main breaker 1200 A, standard rated"


def test_values_stated_in_sentences():
    cfg, _ = _ds("TEST-GEAR [SYNTHETIC] is a low-voltage switchboard.\n"
                 "Its main breaker is rated 2000 A.\nThe SCCR is 50 kA.\n"
                 "The feeder breaker interrupting rating is 25 kA.\nApproximate weight is 980 kg.\n", "prose")
    assert (cfg.main_breaker_a, cfg.short_circuit_rating_ka) == (2000, 50)
    assert cfg.feeder_interrupting_ka == 25 and cfg.weight_kg == 980


def test_interrupting_rating_is_not_read_as_breaker_amps_and_unitless_values_stay_unknown():
    cfg, _ = _ds("TEST-GEAR [SYNTHETIC]\nMain breaker interrupting rating | 65 kA\nWeight | 1200\nWidth | 3000\n", "neg")
    assert cfg.main_breaker_a is None                                  # 65 kA is a fault rating, not a frame
    assert cfg.main_interrupting_ka == 65
    assert cfg.weight_kg is None and cfg.width_mm is None              # no unit: never guessed
