"""Generate the SYNTHETIC demo documents: project spec PDF, vendor datasheets, GA drawing note, nameplate PNG.

Run:  python scripts/make_demo_docs.py
Everything produced is labelled SYNTHETIC DEMO. Page numbers in these PDFs are what extraction must cite.
"""
from __future__ import annotations

from pathlib import Path

import pymupdf as fitz  # PyMuPDF
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "data" / "demo"
BANNER = "SYNTHETIC DEMO DOCUMENT - not a real project, manufacturer or product (Equiva hackathon fixture)"


def _pdf(path: Path, pages: list[tuple[str, str]]) -> None:
    """pages = [(heading, body_text)]"""
    doc = fitz.open()
    for i, (heading, body) in enumerate(pages, start=1):
        page = doc.new_page(width=595, height=842)  # A4 points
        page.insert_text((40, 30), BANNER, fontsize=7, color=(0.7, 0, 0))
        page.insert_text((40, 60), heading, fontsize=13, fontname="helv")
        page.insert_textbox(fitz.Rect(40, 80, 555, 800), body, fontsize=9.5, fontname="helv")
        page.insert_text((500, 825), f"Page {i} of {len(pages)}", fontsize=7)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)


def spec_alpha() -> None:
    p1 = """Document: DCA-MECH-SPEC-23 21 23  Chilled-Water Pumps        Revision: A
Project: Data Centre Alpha [SYNTHETIC DEMO]          Equipment tag: CHWP-001

1. SCOPE
1.1 This section covers the primary chilled-water circulating pump CHWP-001 serving the closed,
fully-filled chilled-water loop of Data Centre Alpha.

2. DUTY
2.1 Design flow: 100 m3/h (mandatory).
2.2 Design head at design flow: 35 m (mandatory).
2.3 The pump shall deliver a flow within the ranges below in each system operating case (mandatory):
    (a) Low-resistance case (all valves open, clean strainers): 100 to 115 m3/h.
    (b) Nominal case: 99 to 101 m3/h.
    (c) High-resistance case (fouled strainers / coil valves throttled): 91 to 105 m3/h.
2.4 System resistance coefficients (H in m, Q in m3/h): low 0.0025, nominal 0.0035, high 0.0045.
    Closed loop: net static head = 0 m.
2.5 Pumped fluid: water, 7 degC supply temperature (mandatory)."""
    p2 = """3. ELECTRICAL
3.1 Supply: 415 V, 50 Hz, 3 phase (mandatory).
3.2 Motor rating shall not exceed 18.5 kW and shall not be overloaded at any point within the
    operating ranges of clause 2.3 (mandatory).

4. MECHANICAL
4.1 Discharge connection: DN100, flanged to EN 1092-1, PN16 (mandatory).
4.2 Discharge orientation: top-vertical, to suit the existing header arrangement (mandatory).
4.3 Casing: cast iron or better (mandatory).
4.4 Pump and motor on a common baseplate."""
    p3 = """5. SUCTION AND PRESSURE
5.1 System static (pressurisation) pressure at pump suction: 300 kPa(g).
5.2 NPSH available shall exceed NPSH required by at least 1.5 m at every operating point (mandatory).
5.3 Absolute suction pressure at the pump suction flange datum in the high-resistance case: 401.3 kPa(a).

6. INSTALLATION
6.1 Maximum plinth footprint: 1300 x 600 mm (preferred).
6.2 Existing standby pump CHWP-002 is rated 440 GPM at 115 ft (informative)."""
    p4 = """ADDENDUM - Revision B
Document: DCA-MECH-SPEC-23 21 23        Revision: B (supersedes Revision A where stated)

B-1 Clause 5.1 is revised: system static (pressurisation) pressure at pump suction: 350 kPa(g).
B-2 All other clauses unchanged."""
    _pdf(DEMO / "spec_alpha.pdf", [("Section 23 21 23 - Hydronic Pumps", p1), ("Section 23 21 23 (cont.)", p2),
                                   ("Section 23 21 23 (cont.)", p3), ("Addendum B", p4)])


def datasheets() -> None:
    a = """DEMO-MFR-ALPHA [SYNTHETIC]  -  Technical Datasheet
Model: DMA-ES 100-250    Configuration: DMA-ES100-250/IMP248/1450/15kW/415V50Hz/TOP
Impeller diameter: 248 mm     Speed: 1450 rpm
Head curve (water, 20 degC): H = 55 - 0.002 Q^2  (m, Q in m3/h), valid 80-120 m3/h
Efficiency: 74.8% at 80, 78.0% at 100, 74.8% at 120 m3/h
NPSHr (3%): 3.08 m at 80, 3.80 m at 100, 4.68 m at 120 m3/h
Shut-off head: 55 m
Motor: 15 kW, IE3, 415 V, 50 Hz, 3 ph, FLA 27.5 A, efficiency 91%
Suction DN125 / Discharge DN100, flanges EN 1092-1 PN16, discharge orientation: top-vertical
Max casing pressure: 16 bar     Fluid temperature: -10 to 90 degC
Casing: EN-GJL-250 cast iron     Impeller: bronze
Baseplate footprint: 1250 x 520 mm     Weight: 310 kg"""
    b = """DEMO-MFR-BRAVO [SYNTHETIC]  -  Pump Data Sheet
Model: BRV-CW 100    Configuration: BRV-CW100/IMP230/1450/15kW/415V50Hz/TOP
Impeller: 230 mm     Speed: 1450 rpm
Head curve: H = 45 - 0.001 Q^2 (m, Q in m3/h), valid 80-120 m3/h
Rated point: 100 m3/h at 35 m
NPSHr (3%): 3.28 m at 80, 4.00 m at 100, 4.88 m at 120 m3/h
Motor: 15 kW, 415 V, 50 Hz, 3 ph, FLA 28.0 A
Discharge DN100 EN 1092-1 PN16, top-vertical
Casing: cast iron     Footprint: 1200 x 500 mm     Weight: 285 kg"""
    c = """DEMO-MFR-CHARLIE [SYNTHETIC]  -  Datasheet
Model: CHL-HS 100-260    Configuration: CHL-HS100-260/IMP262/1450/15kW/415V50Hz/SIDE
Impeller: 262 mm     Speed: 1450 rpm
Head curve: H = 65 - 0.003 Q^2 (m, Q in m3/h), valid 80-120 m3/h
Efficiency: 78.0% at 100 m3/h
Shut-off head: 65 m
Motor: 15 kW, IE3, 415 V, 50 Hz, 3 ph, FLA 27.2 A
Suction DN125 / Discharge DN100, EN 1092-1 PN16, discharge: side-horizontal
Max casing pressure: 16 bar      Fluid temperature: -10 to 90 degC
Casing: EN-GJL-250      Impeller: bronze
Footprint: 1280 x 540 mm      Weight: 325 kg"""
    c_ga = """DEMO-MFR-CHARLIE [SYNTHETIC]  -  Certified GA drawing note, revision 2
Configuration: CHL-HS100-260/IMP262/1450/15kW/415V50Hz/SIDE
Discharge: DN100 EN 1092-1 PN16, side-horizontal, centreline 410 mm above baseplate underside.
Suction: DN125 EN 1092-1 PN16, end, centreline 300 mm.
NPSHr (3% head drop, water 20 degC): 80 m3/h 3.1 m; 90 m3/h 3.6 m; 100 m3/h 4.0 m; 110 m3/h 4.5 m; 120 m3/h 5.2 m.
Allowable nozzle loads: not stated on this drawing (refer manufacturer)."""
    ds = DEMO / "datasheets"
    _pdf(ds / "DMA-ES100-250.pdf", [("Datasheet", a)])
    _pdf(ds / "BRV-CW100.pdf", [("Datasheet", b)])
    _pdf(ds / "CHL-HS100-260.pdf", [("Datasheet", c)])
    _pdf(ds / "CHL-HS100-260_GA_rev2.pdf", [("GA drawing note", c_ga)])


def nameplate() -> None:
    w, h = 900, 520
    img = Image.new("RGB", (w, h), (176, 180, 186))
    d = ImageDraw.Draw(img)
    d.rectangle([12, 12, w - 12, h - 12], outline=(60, 60, 60), width=6)
    try:
        font = ImageFont.truetype("arial.ttf", 30)
        small = ImageFont.truetype("arial.ttf", 20)
    except OSError:
        font = small = ImageFont.load_default()
    lines = [
        "DEMO-MFR-ALPHA [SYNTHETIC]",
        "TYPE  DMA-ES 100-250      TAG CHWP-002",
        "Q 100 m3/h     H 35 m     n 1450 rpm",
        "MOTOR 15 kW   415 V   50 Hz   3 PH",
        "FLA 27.5 A     IP55     INS CL F",
        "SER No. DEMO-000117      YEAR 2025",
    ]
    for i, line in enumerate(lines):
        d.text((40, 40 + i * 62), line, fill=(25, 25, 25), font=font)
    d.text((40, 450), "SYNTHETIC DEMO NAMEPLATE - not a real product", fill=(150, 0, 0), font=small)
    # Smudge the FLA value so a careful reader should report low confidence on it.
    region = (110, 40 + 4 * 62, 230, 40 + 4 * 62 + 40)
    img.paste(img.crop(region).filter(ImageFilter.GaussianBlur(6)), region)
    img = img.rotate(2.5, expand=False, fillcolor=(90, 90, 90))
    img.save(DEMO / "nameplate_alpha.png")


if __name__ == "__main__":
    spec_alpha()
    datasheets()
    nameplate()
    print("Wrote spec_alpha.pdf, datasheets/*.pdf, nameplate_alpha.png to", DEMO)
