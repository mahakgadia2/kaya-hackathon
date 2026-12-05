"""HOLD-OUT generator for the Equiva blind package "Hospital Beta" (SYNTHETIC). Kept OUTSIDE the repo until the
frozen-code run is done, so neither Claude session can tune code to it.

Writes:   <repo>/data/blind/beta/*   (spec PDF, 4 datasheet PDFs, 4 curve tables, project data, chiller spec)
          ./answer_key.json          (closed-form truth, computed here with NumPy/SciPy only - no equiva code)
Run with the repo venv:  <repo>/.venv/Scripts/python make_blind_beta.py <repo>
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np
import pymupdf as fitz
from scipy.interpolate import PchipInterpolator

REPO = Path(sys.argv[1]).resolve()
OUT = REPO / "data" / "blind" / "beta"
HERE = Path(__file__).resolve().parent
BANNER = "SYNTHETIC BLIND-TEST DOCUMENT - not a real project, manufacturer or product (Equiva hackathon hold-out)"

GPM = 3.785411784e-3 / 60          # m3/s per US gpm
FT = 0.3048
PSI = 6.894757293168               # kPa
HP = 0.745699872                   # kW
G, RHO = 9.81, 999.9

# ------------------------------------------------------------------ project (US units, as the spec states them)
SCEN = [  # name, K [ft/gpm^2], allowed US gpm
    ("Case 1 - minimum system resistance (all balancing valves open)", 0.00045, 420, 480),
    ("Case 2 - design condition", 0.000594, 396, 404),
    ("Case 3 - maximum system resistance (strainers at change-out pressure drop)", 0.00075, 360, 420),
]
P_ABS_PSIA, FILL_PSIG, TEMP_F, NPSH_MARGIN_FT, MOTOR_MAX_HP = 22.0, 30.0, 44.0, 5.0, 20.0
SUCTION_ID_MM, DISCHARGE_ID_MM, P_VAPOR_KPA = 154.1, 128.2, 0.99

# ------------------------------------------------------------------ candidates (H = H0 - a Q^2, Q in US gpm, H in ft)
PUMPS = {
    "P1": dict(model="BLD-A 5x6-11", H0=130.0, a=0.00021875, motor_hp=20, q=(200, 500),
               eff={200: 55, 300: 72, 400: 80, 450: 79, 500: 74},
               npshr={200: 9, 300: 11, 400: 14, 450: 17, 500: 21}),
    "P2": dict(model="BLD-B 5x6-10", H0=115.0, a=0.000125, motor_hp=15, q=(200, 500),
               eff={200: 50, 300: 68, 400: 74, 450: 62, 500: 52},
               npshr={200: 8, 300: 10, 400: 13, 450: 16, 500: 20}),
    "P3": dict(model="BLD-C 4x6-12", H0=150.0, a=0.00034375, motor_hp=20, q=(250, 480),
               eff={250: 62, 300: 70, 350: 76, 400: 79, 450: 77, 480: 74},
               npshr={250: 15, 300: 18, 350: 24, 400: 32, 450: 55, 480: 66}),
    "P4": dict(model="BLD-D 5x6-11L", H0=125.0, a=0.0001875, motor_hp=20, q=(200, 420),
               eff={200: 58, 300: 74, 400: 79, 420: 78},
               npshr={200: 9, 300: 12, 400: 16, 420: 18}),
}


def head_ft(p, q):
    return p["H0"] - p["a"] * q * q


def op(p, K):
    return math.sqrt(p["H0"] / (p["a"] + K))


def pchip(d):
    xs = sorted(d)
    return PchipInterpolator(xs, [d[x] for x in xs], extrapolate=False)


def truth(name, p):
    eff, npr = pchip(p["eff"]), pchip(p["npshr"])
    qlo, qhi = p["q"]
    rows, fails, unknowns = [], [], []
    for sname, K, qmin, qmax in SCEN:
        q = op(p, K)
        inside = qlo <= q <= qhi
        r = {"scenario": sname, "q_gpm": round(q, 3), "q_m3h": round(q * GPM * 3600, 3),
             "h_ft": round(head_ft(p, q), 3), "inside_published_curve": inside,
             "flow_ok": qmin <= q <= qmax}
        if not inside:
            unknowns.append(f"{sname}: operating point {q:.1f} gpm outside published curve {qlo}-{qhi} gpm")
            rows.append(r)
            continue
        if not r["flow_ok"]:
            fails.append(f"{sname}: flow {q:.1f} gpm outside {qmin}-{qmax}")
        # NPSH
        v = (q * GPM) / (math.pi / 4 * (SUCTION_ID_MM / 1000) ** 2)
        npsha_m = (P_ABS_PSIA * PSI - P_VAPOR_KPA) * 1000 / (RHO * G) + v * v / (2 * G)
        margin_ft = npsha_m / FT - float(npr(q))
        r.update(npsha_ft=round(npsha_m / FT, 3), npshr_ft=round(float(npr(q)), 3), npsh_margin_ft=round(margin_ft, 3))
        if margin_ft < NPSH_MARGIN_FT:
            fails.append(f"{sname}: NPSH margin {margin_ft:.2f} ft < {NPSH_MARGIN_FT} ft")
        # motor (shaft power)
        shaft_kw = RHO * G * (q * GPM) * (head_ft(p, q) * FT) / (float(eff(q)) / 100) / 1000
        r.update(shaft_kw=round(shaft_kw, 3), motor_kw=round(p["motor_hp"] * HP, 3))
        if shaft_kw > p["motor_hp"] * HP:
            fails.append(f"{sname}: shaft power {shaft_kw:.2f} kW > motor {p['motor_hp'] * HP:.2f} kW")
        rows.append(r)
    # also: maximum shaft power over the whole operating envelope between the case operating points
    label = "INCOMPATIBLE" if fails else ("INSUFFICIENT_EVIDENCE" if unknowns else "DIRECT_EQUIVALENT")
    return {"model": p["model"], "expected": label, "fails": fails, "unknowns": unknowns, "operating_points": rows}


# ------------------------------------------------------------------ documents
def pdf(path: Path, pages: list[tuple[str, str]]):
    doc = fitz.open()
    for i, (head, body) in enumerate(pages, 1):
        pg = doc.new_page(width=612, height=792)   # US Letter
        pg.insert_text((40, 30), BANNER, fontsize=7, color=(0.7, 0, 0))
        pg.insert_text((40, 60), head, fontsize=12)
        pg.insert_textbox(fitz.Rect(40, 78, 572, 760), body, fontsize=9.5)
        pg.insert_text((520, 780), f"{i}/{len(pages)}", fontsize=7)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)


def spec():
    p1 = f"""SECTION 23 21 23 - HYDRONIC PUMPS                         Issue for Construction, Rev 0
PROJECT: Hospital Beta Central Plant Expansion [SYNTHETIC BLIND TEST]
EQUIPMENT: Secondary chilled-water pump P-CHW-2B (one of two, one standby)

PART 2 - PRODUCTS
2.01 TYPE
  A. Base-mounted, end-suction, single-stage centrifugal pump, close-coupled or frame-mounted.
2.02 PERFORMANCE (all requirements mandatory unless marked preferred)
  A. Rated capacity: 400 US gpm at 95 ft total dynamic head.
  B. Pumped fluid: water, supply temperature 44 deg F.
  C. The circuit is a closed, filled loop (net static head 0 ft). System curve: H = K x Q^2, where H is in ft
     and Q is in US gpm. The selected pump shall operate within the flow range stated for each case:
       Case 1 - minimum system resistance (all balancing valves open): K = {SCEN[0][1]}; {SCEN[0][2]} to {SCEN[0][3]} US gpm.
       Case 2 - design condition: K = {SCEN[1][1]}; {SCEN[1][2]} to {SCEN[1][3]} US gpm.
       Case 3 - maximum system resistance (strainers at change-out pressure drop): K = {SCEN[2][1]}; {SCEN[2][2]} to {SCEN[2][3]} US gpm.
  D. Motor shall be non-overloading at every point of the operating range in Cases 1 to 3."""
    p2 = f"""2.03 ELECTRICAL
  A. Power supply: 460 V, 3 phase, 60 Hz.
  B. Motor: TEFC, premium efficiency, {MOTOR_MAX_HP:g} hp maximum nameplate rating, 1750 rpm nominal.
2.04 CONSTRUCTION
  A. Casing: cast iron, minimum working pressure rating 175 psig.
  B. Connections: suction 6 in, discharge 5 in, flanged to ASME B16.1 Class 125.
  C. Discharge orientation: top (vertical up).
  D. Overall base footprint: 60 x 30 in maximum (preferred).
2.05 SUCTION CONDITIONS
  A. Absolute pressure at the pump suction flange at design flow: {P_ABS_PSIA:g} psia.
  B. System fill pressure: {FILL_PSIG:g} psig.
  C. NPSH available shall exceed NPSH required by not less than {NPSH_MARGIN_FT:g} ft at every operating point."""
    pdf(OUT / "spec_beta.pdf", [("Section 23 21 23 - Hydronic Pumps", p1), ("Section 23 21 23 (continued)", p2)])
    chiller = """SECTION 23 64 26 - AIR-COOLED SCROLL CHILLERS
PROJECT: Hospital Beta Central Plant Expansion [SYNTHETIC BLIND TEST]
EQUIPMENT: Air-cooled chiller CH-3 (replacement for late unit)
2.01 PERFORMANCE
  A. Net cooling capacity: 250 tons at 95 deg F ambient, leaving chilled water 44 deg F.
  B. Full-load efficiency: 10.2 EER minimum; IPLV 14.5 minimum.
2.02 ELECTRICAL
  A. 460 V, 3 phase, 60 Hz, single-point power connection."""
    pdf(OUT / "spec_gamma_chiller.pdf", [("Section 23 64 26 - Air-Cooled Chillers", chiller)])


def datasheet(name, p):
    hp, rated_q = p["motor_hp"], 400
    fla = round(hp * HP * 1000 / (math.sqrt(3) * 460 * 0.88 * 0.93), 1)
    body = f"""BLIND-MFR-{name} [SYNTHETIC]  -  Submittal Data Sheet
Model: {p['model']}      Configuration: {p['model'].replace(' ', '')}/{hp}HP/460V60Hz/TOP
Rated point: {rated_q} US gpm at {head_ft(p, rated_q):.1f} ft
Speed: 1750 rpm
Shut-off head: {p['H0']:.0f} ft
Published performance range: {p['q'][0]} to {p['q'][1]} US gpm (see curve table {name}_curve.csv)
Motor: {hp} hp, TEFC, 460 V, 60 Hz, 3 ph, FLA {fla} A
Suction 6 in / Discharge 5 in, flanges ASME B16.1 Class 125
Discharge orientation: top (vertical up)
Max working pressure: 175 psi
Fluid temperature: 32 to 225 deg F
Casing: cast iron ASTM A48 Class 30      Impeller: bronze
Footprint: 52 x 24 in      Weight: 640 lb
Deviations from specification: none."""
    pdf(OUT / f"{name}_datasheet.pdf", [("Submittal data sheet", body)])
    qs = sorted(set(list(p["eff"]) + list(p["npshr"])))
    eff, npr = p["eff"], p["npshr"]
    lines = [f"# SYNTHETIC BLIND-TEST pump BLIND-MFR-{name} {p['model']} - not a real product.",
             "q_gpm_us,head_ft,efficiency_pct,npshr_ft"]
    for q in qs:
        lines.append(f"{q},{head_ft(p, q):.3f},{eff.get(q, '')},{npr.get(q, '')}")
    (OUT / f"{name}_curve.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")


def project_data():
    (OUT / "project_data_beta.json").write_text(json.dumps({
        "_note": "SYNTHETIC BLIND TEST project data (what specs rarely state).",
        "suction": {"suction_pipe_id_mm": SUCTION_ID_MM, "density_kg_m3": RHO, "p_vapor_kpa": P_VAPOR_KPA},
        "discharge_pipe_id_mm": DISCHARGE_ID_MM}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    spec()
    project_data()
    key = {"package": "data/blind/beta", "pumps": {}, "chiller": {"spec": "spec_gamma_chiller.pdf",
                                                                   "expected": "OUT_OF_SCOPE"}}
    for n, p in PUMPS.items():
        datasheet(n, p)
        key["pumps"][n] = truth(n, p)
    blob = json.dumps(key, indent=2, sort_keys=True).encode("utf-8")
    (HERE / "answer_key.json").write_bytes(blob)
    print("answer_key sha256:", hashlib.sha256(blob).hexdigest())
    for n, t in key["pumps"].items():
        print(n, t["expected"], t["fails"] or t["unknowns"])
