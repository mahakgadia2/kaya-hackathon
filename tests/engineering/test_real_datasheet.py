"""L15 — real public pump data: every transcribed value cites a page of the manufacturer's PDF, the recorded first
run (docs/REAL_DATASHEET.md) reproduces, and the record is never overwritten."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import real_datasheet_showcase as show  # noqa: E402
from equiva.schemas import DataProvenance  # noqa: E402


def test_configurations_are_real_source_with_page_citations():
    cfgs = show.configurations()
    assert {c.model for c in cfgs} == {"F 80/160A", "F 80/160B"}
    for c in cfgs:
        assert c.provenance == DataProvenance.REAL_SOURCE
        assert all(e.page and e.file_or_url.startswith("https://www.pedrollo.com/") for e in c.evidence)
        head = next(cv for cv in c.curves if cv.kind == "head")
        assert head.q_min_valid == 0 and head.q_max_valid == 240 and len(head.q_points) == 9
        assert not any(cv.kind in ("efficiency", "npshr") for cv in c.curves)   # chart-only data never guessed


def test_recorded_first_run_reproduces():
    text = show.RECORD.read_text(encoding="utf-8")
    rows, _ = show.run()
    for x in rows:
        block = text.split(f"## Pedrollo {x['cfg'].model} ")[1].split("\n## ")[0]
        assert f"**Verdict: {x['result']['classification'].value if hasattr(x['result']['classification'], 'value') else x['result']['classification']}**" in block
        for op in x["result"]["operating_points"]:
            assert f"| {op['scenario']} |" in block and f"{op['q_m3h']:.2f} m³/h" in block


def test_record_is_write_once():
    with pytest.raises(SystemExit, match="never overwritten"):
        show.main([])
