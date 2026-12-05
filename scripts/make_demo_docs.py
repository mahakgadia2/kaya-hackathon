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


def curve_chart() -> None:
    """Synthetic manufacturer-style performance chart for pump C (image only, no numbers in text), used to test
    curve digitisation. Curves: H = 65 - 0.003 Q^2 (m); efficiency from catalogue cfg_C; NPSHr from GA rev 2."""
    W, H = 1100, 760
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    try:
        f, fs, fb = ImageFont.truetype("arial.ttf", 18), ImageFont.truetype("arial.ttf", 15), ImageFont.truetype("arialbd.ttf", 22)
    except OSError:
        f = fs = fb = ImageFont.load_default()
    x0, x1, y0, y1 = 110, 960, 90, 560            # plot box (pixels)
    q0, q1, h0, h1 = 80, 120, 0, 50               # axis ranges: flow m3/h, head m
    e0, e1 = 0, 100                               # right axis: efficiency %
    X = lambda q: x0 + (q - q0) / (q1 - q0) * (x1 - x0)
    Yh = lambda h: y1 - (h - h0) / (h1 - h0) * (y1 - y0)
    Ye = lambda e: y1 - (e - e0) / (e1 - e0) * (y1 - y0)
    d.text((110, 25), "DEMO-MFR-CHARLIE [SYNTHETIC]  CHL-HS 100-260   1450 rpm   impeller 262 mm", fill="black", font=fb)
    for q in range(80, 121, 5):
        d.line([(X(q), y0), (X(q), y1)], fill=(215, 215, 215))
        d.text((X(q) - 12, y1 + 8), str(q), fill="black", font=fs)
    for h in range(0, 51, 5):
        d.line([(x0, Yh(h)), (x1, Yh(h))], fill=(215, 215, 215))
        d.text((x0 - 34, Yh(h) - 8), str(h), fill="black", font=fs)
    for e in range(0, 101, 10):
        d.text((x1 + 10, Ye(e) - 8), str(e), fill=(30, 110, 60), font=fs)
    d.rectangle([x0, y0, x1, y1], outline="black", width=2)
    d.text(((x0 + x1) / 2 - 70, y1 + 34), "Flow Q (m3/h)", fill="black", font=f)
    d.text((10, y0 - 34), "Head H (m)", fill="black", font=f)
    d.text((x1 - 10, y0 - 34), "Efficiency (%)", fill=(30, 110, 60), font=f)
    pts = lambda fn, Yf: [(X(q / 10), Yf(fn(q / 10))) for q in range(800, 1201, 5)]
    d.line(pts(lambda q: 65 - 0.003 * q * q, Yh), fill=(20, 60, 160), width=4)
    d.line(pts(lambda q: (-0.01 + 0.0158 * q - 0.000079 * q * q) * 100, Ye), fill=(30, 110, 60), width=3)
    d.text((X(84), Yh(46.5)), "H", fill=(20, 60, 160), font=fb)
    d.text((X(84), Ye(73)), "eta", fill=(30, 110, 60), font=fb)
    # NPSHr panel
    n0, n1, ny0, ny1 = 0, 6, 610, 730
    Yn = lambda n: ny1 - (n - n0) / (n1 - n0) * (ny1 - ny0)
    for q in range(80, 121, 5):
        d.line([(X(q), ny0), (X(q), ny1)], fill=(215, 215, 215))
    for n in range(0, 7, 2):
        d.line([(x0, Yn(n)), (x1, Yn(n))], fill=(215, 215, 215))
        d.text((x0 - 24, Yn(n) - 8), str(n), fill="black", font=fs)
    d.rectangle([x0, ny0, x1, ny1], outline="black", width=2)
    d.text((10, ny0 - 26), "NPSHr (m)", fill="black", font=f)
    npq, npv = [80, 90, 100, 110, 120], [3.1, 3.6, 4.0, 4.5, 5.2]
    d.line([(X(q), Yn(v)) for q, v in zip(npq, npv)], fill=(170, 40, 40), width=3)
    d.text((W - 360, H - 22), "SYNTHETIC DEMO CHART - not a real product", fill=(150, 0, 0), font=fs)
    img.save(DEMO / "datasheets" / "CHL-HS100-260_curves.png")


def nameplate_delivered() -> None:
    """SYNTHETIC nameplate of a delivered pump C carrying an UNAPPROVED 18.5 kW motor (goods-receipt demo)."""
    w, h = 900, 520
    img = Image.new("RGB", (w, h), (182, 186, 190))
    d = ImageDraw.Draw(img)
    d.rectangle([12, 12, w - 12, h - 12], outline=(60, 60, 60), width=6)
    try:
        font, small = ImageFont.truetype("arial.ttf", 30), ImageFont.truetype("arial.ttf", 20)
    except OSError:
        font = small = ImageFont.load_default()
    lines = ["DEMO-MFR-CHARLIE [SYNTHETIC]", "TYPE  CHL-HS 100-260      IMP 262 mm", "Q 100 m3/h     H 35 m     n 1450 rpm",
             "MOTOR 18.5 kW   415 V   50 Hz   3 PH", "FLA 33.5 A     IP55     INS CL F", "SER No. DEMO-C-00042      YEAR 2026"]
    for i, line in enumerate(lines):
        d.text((40, 40 + i * 62), line, fill=(25, 25, 25), font=font)
    d.text((40, 450), "SYNTHETIC DEMO NAMEPLATE - delivered unit (goods-receipt demo)", fill=(150, 0, 0), font=small)
    img.save(DEMO / "nameplate_delivered_C.png")


if __name__ == "__main__":
    spec_alpha()
    datasheets()
    nameplate()
    curve_chart()
    nameplate_delivered()
    print("Wrote spec_alpha.pdf, datasheets/*.pdf, nameplate_alpha.png to", DEMO)
