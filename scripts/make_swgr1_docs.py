"""Generate the SYNTHETIC SWGR-1 switchgear case: spec section, three supplier datasheets, project data JSON.

Run:  .venv/Scripts/python scripts/make_swgr1_docs.py
Everything produced is labelled SYNTHETIC. The manufacturers are invented (DEMO-MFR-... [SYNTHETIC]); no real
company, product, rating or lead time is described. OWNER: Udityt0989.

The story: a 2N data-hall switchboard. Candidate B ships in 6 weeks and matches every line of the spec, but its
2000 A main breaker is 80 %-rated. With the partner side out the board carries 1750 A continuous, and
1.25 x 1750 = 2187.5 A exceeds 2000 A (NEC 215.3 / 230.42(A)). Candidate C is bottom-entry only; its top-entry pull
section makes it work. Candidate A works as offered but takes 30 weeks.
"""
from __future__ import annotations

import json
from pathlib import Path

import pymupdf as fitz

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "demo" / "swgr1"
BANNER = "SYNTHETIC DEMO DOCUMENT - not a real project, manufacturer or product (Equiva hackathon fixture)"


def _pdf(path: Path, pages: list[tuple[str, str]]) -> None:
    doc = fitz.open()
    for i, (heading, body) in enumerate(pages, start=1):
        page = doc.new_page(width=595, height=842)
        page.insert_text((40, 30), BANNER, fontsize=7, color=(0.7, 0, 0))
        page.insert_text((40, 60), heading, fontsize=13, fontname="helv")
        page.insert_textbox(fitz.Rect(40, 80, 555, 800), body, fontsize=9.5, fontname="helv")
        page.insert_text((500, 825), f"Page {i} of {len(pages)}", fontsize=7)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.set_metadata({"title": path.stem, "producer": "Equiva synthetic fixture", "creationDate": "", "modDate": ""})
    doc.save(path, garbage=3, deflate=True, no_new_id=True)


SPEC = [("Section 26 24 13 - Switchboards (SWGR-1) [SYNTHETIC]", """\
Project: DEMO DATA HALL 2 [SYNTHETIC]. Equipment tag: SWGR-1 (2N side A main switchboard).

1.1 SUMMARY
A. Furnish and install one low-voltage main switchboard, SWGR-1, as shown on the single-line diagram.

2.1 RATINGS
A. System voltage: 480Y/277 V, 3-phase, 4-wire, 60 Hz.
B. Main bus rating: 2000 A, copper.
C. Short-circuit current rating: 65 kA symmetrical at 480 V.
D. Main device: draw-out power circuit breaker, electronically operated, 2000 A frame.

2.2 ENCLOSURE AND INSTALLATION
A. Enclosure: NEMA 1, indoor, general purpose.
B. Cable entry: top (incoming and outgoing cables arrive from the cable tray above).
C. The switchboard is installed in Electrical Room E-2 (see project data for room dimensions).

2.3 SUBMITTALS
A. Submit datasheets stating ratings, breaker interrupting ratings, dimensions, weight and access requirements.
"""), ("Section 26 24 13 (cont.)", """\
3.1 STUDIES (by the Engineer of Record, not by the supplier)
A. Short-circuit, protective device coordination and arc-flash studies per the project electrical design basis.
B. The supplier shall provide device data needed for those studies.
""")]


def _datasheet(name: str, model: str, lines: list[str]) -> list[tuple[str, str]]:
    body = "\n".join([f"Manufacturer: {name}", f"Model: {model}", "Product: Low-voltage switchboard", ""] + lines)
    return [(f"{name} - {model} Datasheet", body)]


DATASHEETS = {
    "SWGR1_A_DEMO-MFR-ALPHA.pdf": _datasheet("DEMO-MFR-ALPHA [SYNTHETIC]", "ALPHA-LVS-2000", [
        "Rated voltage: 600 V maximum",
        "System: 3-phase, 4-wire, 60 Hz",
        "Main bus rating: 2000 A, copper",
        "Main breaker: 2000 A, 100 % rated (listed for continuous operation at full rating)",
        "Short-circuit current rating: 65 kA at 480 V",
        "Main breaker interrupting rating: 65 kA at 480 V",
        "Feeder breaker interrupting rating: 65 kA at 480 V",
        "Enclosure: NEMA 1",
        "Cable entry: top or bottom",
        "Dimensions: 3200 mm wide x 1524 mm deep x 2286 mm high",
        "Shipping weight: 2950 kg",
        "Access: front accessible, no rear access required",
        "Quoted lead time: 30 weeks [SYNTHETIC]"]),
    "SWGR1_B_DEMO-MFR-BRAVO.pdf": _datasheet("DEMO-MFR-BRAVO [SYNTHETIC]", "BRAVO-QS-2000", [
        "Rated voltage: 600 V maximum",
        "System: 3-phase, 4-wire, 60 Hz",
        "Main bus rating: 2000 A",
        "Main breaker: 2000 A, 80 % rated (standard)",
        "Short-circuit current rating: 65 kA at 480 V",
        "Main breaker interrupting rating: 65 kA at 480 V",
        "Feeder breaker interrupting rating: 65 kA at 480 V",
        "Enclosure: NEMA 1",
        "Cable entry: top",
        "Dimensions: 2800 mm wide x 1400 mm deep x 2286 mm high",
        "Shipping weight: 2400 kg",
        "Access: front accessible, no rear access required",
        "Quoted lead time: 6 weeks from stock [SYNTHETIC]"]),
    "SWGR1_C_DEMO-MFR-CHARLIE.pdf": _datasheet("DEMO-MFR-CHARLIE [SYNTHETIC]", "CHARLIE-MX-2000", [
        "Rated voltage: 600 V maximum",
        "System: 3-phase, 4-wire, 60 Hz",
        "Main bus rating: 2000 A",
        "Main breaker: 2000 A, 100 % rated",
        "Short-circuit current rating: 65 kA at 480 V",
        "Main breaker interrupting rating: 65 kA at 480 V",
        "Feeder breaker interrupting rating: 65 kA at 480 V",
        "Enclosure: NEMA 1",
        "Cable entry: bottom only",
        "Top-entry pull section (option): 600 mm wide, 280 kg",
        "Dimensions: 3600 mm wide x 1524 mm deep x 2286 mm high",
        "Shipping weight: 3100 kg",
        "Access: front accessible, no rear access required",
        "Quoted lead time: 10 weeks [SYNTHETIC]"]),
}

PROJECT = {
    "_note": "SYNTHETIC project data for SWGR-1: single-line sources, operating states and room E-2. Not a real "
             "project. Values a switchboard spec rarely states; each is cited to this file.",
    "_provenance": "SYNTHETIC_DEMO",
    "equipment_class": "lv_switchgear",
    "sources": [
        {"name": "TX-A", "kind": "transformer", "kva": 2500, "voltage_v": 480, "impedance_pct": 5.75,
         "impedance_neg_tolerance_pct": 7.5,
         "_source": "single-line diagram E-001 [SYNTHETIC]: 2500 kVA, 13.8 kV - 480Y/277 V, Z = 5.75 %"},
        {"name": "GEN-A", "kind": "generator", "kva": 750, "voltage_v": 480, "subtransient_reactance_pu": 0.18,
         "_source": "single-line diagram E-001 [SYNTHETIC]: standby generator 750 kVA, X\"d = 0.18 pu, "
                    "closed-transition retransfer"},
        {"name": "MOTORS-A", "kind": "motors", "motor_fla_a": 400, "contribution_multiplier": 4,
         "_source": "load schedule E-601 [SYNTHETIC]: 400 A running motor load (CRAH fans, pumps); 4 x FLA "
                    "contribution is an engineering assumption"}],
    "scenarios": [
        {"name": "normal_2n_shared", "continuous_load_a": 875, "sources": ["TX-A", "MOTORS-A"],
         "_source": "load schedule E-601 [SYNTHETIC]: 1750 A IT + mechanical load shared by sides A and B"},
        {"name": "partner_side_out", "continuous_load_a": 1750, "sources": ["TX-A", "MOTORS-A"],
         "transformer_at_min_impedance": True,
         "_source": "2N design basis [SYNTHETIC]: side A carries the whole 1750 A load when side B is out"},
        {"name": "closed_transition_retransfer", "continuous_load_a": 1750,
         "sources": ["TX-A", "GEN-A", "MOTORS-A"], "transformer_at_min_impedance": True,
         "_source": "sequence of operation E-701 [SYNTHETIC]: generator paralleled with utility for < 100 ms "
                    "during retransfer"}],
    "room": {"name": "Electrical Room E-2", "length_mm": 6000, "depth_mm": 3600, "floor_rating_kpa": 12,
             "entrances": 2, "working_space_condition": 2,
             "_source": "architectural plan A-201 and structural note S-001 [SYNTHETIC]"},
}


def main() -> None:
    _pdf(OUT / "SWGR1_spec_section_26_24_13.pdf", SPEC)
    for fname, pages in DATASHEETS.items():
        _pdf(OUT / fname, pages)
    (OUT / "swgr1_project_data.json").write_text(json.dumps(PROJECT, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {2 + len(DATASHEETS)} files to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
