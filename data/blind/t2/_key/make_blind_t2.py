"""HOLD-OUT generator for the Equiva T2 blind set (SYNTHETIC): 30 pump cases + 30 low-voltage switchgear cases.
Kept OUTSIDE the repo until the frozen run is committed, so the code cannot be tuned to it.

Writes:   <repo>/data/blind/t2/{pumps,switchgear}/...   (specs, datasheets, curve tables, project data)
          ./answer_key.json  (closed-form truth computed here with math/NumPy/SciPy only - no equiva code)
Run:      <repo>/.venv/Scripts/python -I make_blind_t2.py <repo>

Styles differ from every document the code was developed on: SI/US/L/s units, table cells split from their values,
prose, pipe-delimited sheets, IEC-style wording. Everything is labelled SYNTHETIC; manufacturers are BLIND-MFR-*.
Truth = the classification a careful engineer reaches from these documents with Equiva's published rules
(docs/MASTER_SPEC.md): a mandatory FAIL no implemented repair fixes -> INCOMPATIBLE; a critical value missing or an
operating point off the published curve -> INSUFFICIENT_EVIDENCE; a non-critical gap, or a working repair ->
CONDITIONAL_EQUIVALENT; else DIRECT_EQUIVALENT. Every decisive margin is kept >= 2 % from its threshold.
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
OUT = REPO / "data" / "blind" / "t2"
HERE = Path(__file__).resolve().parent
BANNER = "SYNTHETIC BLIND-TEST DOCUMENT - not a real project, manufacturer or product (Equiva T2 hold-out)"
GUARD = 0.02
G, RHO = 9.81, 999.7
GPM, FT, PSI, HP, LPS = 3.785411784e-3 / 60, 0.3048, 6.894757293168, 0.745699872, 1e-3   # SI per unit

borderline: list[str] = []


def guard(name: str, value: float, threshold: float) -> None:
    if threshold and abs(value - threshold) / abs(threshold) < GUARD:
        borderline.append(f"{name}: {value:.4g} vs {threshold:.4g}")


def pdf(path: Path, pages: list[tuple[str, str]], letter: bool = False) -> None:
    doc = fitz.open()
    w, h = (612, 792) if letter else (595, 842)
    for i, (head, body) in enumerate(pages, 1):
        pg = doc.new_page(width=w, height=h)
        pg.insert_text((40, 30), BANNER, fontsize=7, color=(0.7, 0, 0))
        pg.insert_text((40, 60), head, fontsize=12)
        rc = pg.insert_textbox(fitz.Rect(40, 78, w - 40, h - 40), body, fontsize=9)
        assert rc >= 0, f"text overflow in {path.name}"
        pg.insert_text((w - 90, h - 15), f"{i}/{len(pages)}", fontsize=7)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.set_metadata({"title": path.stem, "producer": "Equiva T2 hold-out (synthetic)"})
    doc.save(path)


# ====================================================================================== PUMPS
# Each project: units, supply, duty, K scale, ranges. Pumps: H = H0 - a Q^2 in the project's own flow/head units.
PUMP_PROJECTS = {
    "Q1": dict(units="si_m3h", title="Office Tower Q1 secondary CHW pump", supply=(400, 50, 3), duty=(120.0, 28.0),
               p_abs_kpa=180.0, margin_m=1.5, motor_max=22.0, flange=("EN 1092-1", "PN16"), temp="7 degC",
               style="numbered"),
    "Q2": dict(units="us", title="Campus Q2 condenser-side booster", supply=(460, 60, 3), duty=(500.0, 80.0),
               p_abs_kpa=24.0 * PSI, margin_m=5.0 * FT, motor_max=25.0 * HP, flange=("ASME B16.1", "Class 125"),
               temp="44 degF", style="csi"),
    "Q3": dict(units="si_lps", title="Plant Q3 process cooling pump", supply=(415, 50, 3), duty=(30.0, 32.0),
               p_abs_kpa=150.0, margin_m=1.0, motor_max=18.5, flange=("EN 1092-1", "PN16"), temp="12 degC",
               style="prose"),
    "Q4": dict(units="us", title="Hospital Q4 primary CHW pump", supply=(480, 60, 3), duty=(300.0, 70.0),
               p_abs_kpa=20.0 * PSI, margin_m=4.0 * FT, motor_max=15.0 * HP, flange=("ASME B16.1", "Class 125"),
               temp="42 degF", style="table"),
    "Q5": dict(units="si_m3h", title="Data Centre Q5 CHW loop pump", supply=(380, 50, 3), duty=(200.0, 35.0),
               p_abs_kpa=210.0, margin_m=2.0, motor_max=37.0, flange=("EN 1092-1", "PN16"), temp="10 degC",
               style="prose"),
    "Q6": dict(units="us", title="Retail Q6 small CHW pump", supply=(208, 60, 3), duty=(120.0, 45.0),
               p_abs_kpa=19.0 * PSI, margin_m=3.0 * FT, motor_max=5.0 * HP, flange=("ASME B16.5", "Class 150"),
               temp="45 degF", style="csi"),
}
P_VAPOR_KPA, SUCTION_ID_MM = 1.2, 154.1
KIND = ["direct", "motor_overload", "npsh_fail", "off_curve", "fifth"]
FIFTH = {"Q1": "flow_fail", "Q2": "wrong_frequency", "Q3": "direct", "Q4": "flow_fail", "Q5": "wrong_voltage",
         "Q6": "direct"}


def q_si(q: float, units: str) -> float:   # project flow unit -> m3/s
    return q * {"si_m3h": 1 / 3600, "si_lps": LPS, "us": GPM}[units]


def h_si(h: float, units: str) -> float:   # project head unit -> m
    return h * (FT if units == "us" else 1.0)


def pchip(d: dict) -> PchipInterpolator:
    xs = sorted(d)
    return PchipInterpolator(xs, [d[x] for x in xs], extrapolate=False)


def pump_params(pid: str, kind: str) -> dict:
    P = PUMP_PROJECTS[pid]
    Qd, Hd = P["duty"]
    K = Hd / Qd ** 2
    a = 0.5 * K
    H0 = 1.5 * Hd
    qlo, qhi = 0.45 * Qd, 1.30 * Qd
    if kind == "flow_fail":
        H0 = 1.25 * Hd                              # undersized: nominal flow 0.913 Qd < 0.95 Qd
    if kind == "off_curve":
        qhi = 1.05 * Qd                             # Case 1 point at 1.095 Qd is beyond the published curve
    pts = np.linspace(qlo, qhi, 7)
    # efficiency peaks near duty; NPSHr rises with flow
    eff = {round(float(q), 2): round(0.80 - 0.9 * ((q / Qd) - 1.0) ** 2, 4) for q in pts}
    def base(q):
        return 2.0 + 3.0 * (q / Qd) ** 2
    n_fac = 1.0
    if kind == "npsh_fail":   # NPSHr at the Case 1 point = NPSHa there minus half the required margin
        q1 = math.sqrt(H0 / (a + 0.75 * K))
        v = q_si(q1, P["units"]) / (math.pi / 4 * (SUCTION_ID_MM / 1000) ** 2)
        npsha1 = (P["p_abs_kpa"] - P_VAPOR_KPA) * 1000 / (RHO * G) + v * v / (2 * G)
        n_fac = (npsha1 - 0.5 * P["margin_m"]) / base(q1)
    npshr_m = {round(float(q), 2): round(n_fac * base(q), 3) for q in pts}
    return dict(H0=H0, a=a, qlo=qlo, qhi=qhi, pts=[round(float(q), 2) for q in pts], eff=eff, npshr_m=npshr_m)


def scenarios(pid: str) -> list[tuple[str, float, float, float]]:
    Qd, Hd = PUMP_PROJECTS[pid]["duty"]
    K = Hd / Qd ** 2
    return [("Case 1 - low system resistance (all valves open, clean strainers)", 0.75 * K, 0.98 * Qd, 1.20 * Qd),
            ("Case 2 - design condition", K, 0.95 * Qd, 1.05 * Qd),
            ("Case 3 - high system resistance (strainers fouled, valves throttled)", 1.30 * K, 0.80 * Qd, 1.02 * Qd)]


def pump_truth(pid: str, kind: str, p: dict, motor_kw: float, supply: tuple) -> dict:
    P = PUMP_PROJECTS[pid]
    u = P["units"]
    eff, npr = pchip(p["eff"]), pchip(p["npshr_m"])
    fails, unknowns, rows = [], [], []
    qs_ok = []
    for sname, K, qmin, qmax in scenarios(pid):
        q = math.sqrt(p["H0"] / (p["a"] + K))
        row = {"scenario": sname, "q": round(q, 3), "q_m3h": round(q_si(q, u) * 3600, 3)}
        if not (p["qlo"] <= q <= p["qhi"]):
            guard(f"{pid}-{kind} {sname} curve edge", q, p["qhi"] if q > p["qhi"] else p["qlo"])
            unknowns.append(f"{sname}: operating point {q:.2f} outside published curve {p['qlo']:.2f}-{p['qhi']:.2f}")
            rows.append(row)
            continue
        qs_ok.append(q)
        guard(f"{pid}-{kind} {sname} qmin", q, qmin)
        guard(f"{pid}-{kind} {sname} qmax", q, qmax)
        if not (qmin <= q <= qmax):
            fails.append(f"{sname}: flow {q:.2f} outside {qmin:.2f}-{qmax:.2f}")
        v = q_si(q, u) / (math.pi / 4 * (SUCTION_ID_MM / 1000) ** 2)
        npsha = (P["p_abs_kpa"] - P_VAPOR_KPA) * 1000 / (RHO * G) + v * v / (2 * G)
        margin = npsha - float(npr(q))
        guard(f"{pid}-{kind} {sname} npsh", margin, P["margin_m"])
        row.update(npsha_m=round(npsha, 3), npshr_m=round(float(npr(q)), 3), margin_m=round(margin, 3))
        if margin < P["margin_m"]:
            fails.append(f"{sname}: NPSH margin {margin:.2f} m < {P['margin_m']:.2f} m")
        rows.append(row)
    if qs_ok:   # non-overloading over the operating envelope (spec wording)
        grid = np.linspace(min(qs_ok), max(qs_ok), 200)
        shaft = [RHO * G * q_si(q, u) * h_si(p["H0"] - p["a"] * q * q, u) / float(eff(q)) / 1000 for q in grid]
        smax = max(shaft)
        guard(f"{pid}-{kind} motor", smax, motor_kw)
        if smax > motor_kw:
            fails.append(f"shaft power {smax:.2f} kW > motor {motor_kw:.2f} kW over the operating envelope")
        rows.append({"max_shaft_kw": round(smax, 3), "motor_kw": round(motor_kw, 3)})
    if supply != P["supply"]:
        fails.append(f"supply {supply} differs from the specified {P['supply']}")
    label = "INCOMPATIBLE" if fails else "INSUFFICIENT_EVIDENCE" if unknowns else "DIRECT_EQUIVALENT"
    return {"expected": label, "kind": kind, "fails": fails, "unknowns": unknowns, "operating_points": rows}


def motor_for(pid: str, p: dict, kind: str) -> float:
    """kW: next standard size above 1.15 x max shaft power (or below it for the overload trap)."""
    P = PUMP_PROJECTS[pid]
    u = P["units"]
    eff = pchip(p["eff"])
    qs = [math.sqrt(p["H0"] / (p["a"] + K)) for _, K, _, _ in scenarios(pid)]
    qs = [q for q in qs if p["qlo"] <= q <= p["qhi"]]
    grid = np.linspace(min(qs), max(qs), 200)
    smax = max(RHO * G * q_si(q, u) * h_si(p["H0"] - p["a"] * q * q, u) / float(eff(q)) / 1000 for q in grid)
    sizes = ([0.75, 1.1, 1.5, 2.2, 3, 4, 5.5, 7.5, 11, 15, 18.5, 22, 30, 37, 45, 55] if u != "us" else
             [h * HP for h in (1, 1.5, 2, 3, 5, 7.5, 10, 15, 20, 25, 30, 40, 50, 60, 75)])
    if kind == "motor_overload":
        return max(s for s in sizes if s < smax / 1.05)
    return min(s for s in sizes if s >= smax * 1.15)


def _fmt_q(q: float, u: str) -> str:
    return {"si_m3h": f"{q:g} m3/h", "si_lps": f"{q:g} L/s", "us": f"{q:g} US gpm"}[u]


def _fmt_h(h: float, u: str) -> str:
    return f"{h:g} ft" if u == "us" else f"{h:g} m"


def pump_spec(pid: str) -> str:
    P = PUMP_PROJECTS[pid]
    u = P["units"]
    Qd, Hd = P["duty"]
    V, F, ph = P["supply"]
    kunit = {"si_m3h": "m/(m3/h)^2", "si_lps": "m/(L/s)^2", "us": "ft/(US gpm)^2"}[u]
    sc = scenarios(pid)
    pabs = (f"{P['p_abs_kpa'] / PSI:.1f} psia" if u == "us" else
            f"{P['p_abs_kpa'] / 100:.2f} bar(a)" if u == "si_lps" else f"{P['p_abs_kpa']:g} kPa(a)")
    margin = f"{P['margin_m'] / FT:g} ft" if u == "us" else f"{P['margin_m']:g} m"
    motor = f"{P['motor_max'] / HP:g} hp" if u == "us" else f"{P['motor_max']:g} kW"
    rows = [(n, f"{K:.6g}", _fmt_q(round(lo, 1), u), _fmt_q(round(hi, 1), u)) for n, K, lo, hi in sc]
    path = OUT / "pumps" / f"{pid}_spec.pdf"
    if P["style"] == "table":
        body1 = (f"PROJECT: {P['title']} [SYNTHETIC BLIND TEST]\nPUMP SCHEDULE\nTag\nP-{pid}-1\nService\n"
                 f"Chilled water, closed loop, net static head 0\nDesign flow\n{_fmt_q(Qd, u)}\nDesign head\n"
                 f"{_fmt_h(Hd, u)}\nFluid temperature\n{P['temp']}\nPower supply\n{V} V / {ph} ph / {F} Hz\n"
                 f"Maximum motor rating\n{motor}\nConnections\n{P['flange'][0]} {P['flange'][1]}\n"
                 f"Discharge orientation\nTop (vertical up)\n\nOPERATING CASES (system curve H = K x Q^2, "
                 f"K in {kunit}; the pump shall operate within each range)\n"
                 + "\n".join(f"{n}\nK = {K}\nFlow range {lo} to {hi}" for n, K, lo, hi in rows)
                 + f"\n\nSUCTION\nAbsolute pressure at pump suction flange\n{pabs}\nRequired NPSH margin "
                   f"(NPSHa - NPSHr), every operating point\n{margin}\n"
                   "The motor shall be non-overloading over the whole operating range of the cases above.")
        pdf(path, [("Mechanical schedule M-601 - Pumps", body1)], letter=True)
    elif P["style"] == "prose":
        body1 = (f"{P['title']} [SYNTHETIC BLIND TEST].\n"
                 f"The contractor shall supply one end-suction centrifugal pump for {P['temp']} chilled water in a\n"
                 f"closed loop (no net static head), selected for {_fmt_q(Qd, u)} against {_fmt_h(Hd, u)}.\n"
                 f"The system curve is H = K x Q^2 with K in {kunit}. In each case below the pump shall run\n"
                 "inside the stated flow range:\n"
                 + "\n".join(f"- {n}: K = {K}; flow {lo} to {hi}." for n, K, lo, hi in rows)
                 + f"\nThe absolute pressure at the suction flange is {pabs}. NPSH available shall exceed NPSH\n"
                   f"required by at least {margin} at every operating point.\n"
                   f"Electrical supply is {V} V, {ph}-phase, {F} Hz. The motor shall not exceed {motor} and shall\n"
                   "be non-overloading across the operating range of all cases.\n"
                   f"Flanges to {P['flange'][0]} {P['flange'][1]}; discharge top (vertical up).")
        pdf(path, [("Pump specification", body1)])
    else:   # numbered / csi
        hdr = "SECTION 23 21 23 - HYDRONIC PUMPS" if P["style"] == "csi" else "Technical specification TS-07: pumps"
        body1 = (f"{hdr}\nPROJECT: {P['title']} [SYNTHETIC BLIND TEST]\n"
                 f"1. Duty: {_fmt_q(Qd, u)} at {_fmt_h(Hd, u)} total head, closed loop, net static head 0.\n"
                 f"2. Fluid: water at {P['temp']}.\n"
                 f"3. System curve H = K x Q^2, K in {kunit}. Operating cases (mandatory flow ranges):\n"
                 + "\n".join(f"   {n}: K = {K}; {lo} to {hi}." for n, K, lo, hi in rows)
                 + f"\n4. Motor non-overloading across all cases; maximum motor rating {motor}.\n"
                   f"5. Supply {V} V, {ph} phase, {F} Hz.\n"
                   f"6. Suction absolute pressure at the flange: {pabs}. NPSHa - NPSHr >= {margin} at every point.\n"
                   f"7. Flanges {P['flange'][0]} {P['flange'][1]}. Discharge orientation: top (vertical up).")
        pdf(path, [(hdr.title(), body1)], letter=(u == "us"))
    return str(path.relative_to(REPO)).replace("\\", "/")


def pump_docs(pid: str, n: int, kind: str, p: dict, motor_kw: float, supply: tuple) -> dict:
    P = PUMP_PROJECTS[pid]
    u = P["units"]
    name = f"{pid}-{n}"
    V, F, ph = supply
    motor = f"{motor_kw / HP:g} hp" if u == "us" else f"{motor_kw:g} kW"
    Qd = P["duty"][0]
    body = (f"BLIND-MFR-{pid} [SYNTHETIC] - pump datasheet\nModel: BLD-{name}\n"
            f"Rated point: {_fmt_q(Qd, u)} at {_fmt_h(round(p['H0'] - p['a'] * Qd * Qd, 2), u)}\n"
            f"Published performance range: {_fmt_q(round(p['qlo'], 2), u)} to {_fmt_q(round(p['qhi'], 2), u)}"
            f" (curve table {name}_curve.csv)\n"
            f"Motor: {motor}, {V} V, {F} Hz, {ph} phase, TEFC\n"
            f"Flanges: {P['flange'][0]} {P['flange'][1]}\nDischarge orientation: top (vertical up)\n"
            f"Fluid temperature range: 0 to 90 degC\nCasing: cast iron; impeller: bronze\n"
            "Deviations from specification: none declared.")
    pdf(OUT / "pumps" / f"{name}_datasheet.pdf", [("Pump datasheet", body)], letter=(u == "us"))
    if u == "us":
        hdr = "q_gpm_us,head_ft,efficiency_pct,npshr_ft"
        rows = [f"{q:g},{p['H0'] - p['a'] * q * q:.3f},{p['eff'][q] * 100:.1f},{p['npshr_m'][q] / FT:.3f}"
                for q in p["pts"]]
    elif u == "si_lps":
        hdr = "q_l_s,head_m,efficiency_pct,npshr_m"
        rows = [f"{q:g},{p['H0'] - p['a'] * q * q:.3f},{p['eff'][q] * 100:.1f},{p['npshr_m'][q]:.3f}" for q in p["pts"]]
    else:
        hdr = "q_m3h,head_m,efficiency,npshr_m"
        rows = [f"{q:g},{p['H0'] - p['a'] * q * q:.3f},{p['eff'][q]:.4f},{p['npshr_m'][q]:.3f}" for q in p["pts"]]
    (OUT / "pumps" / f"{name}_curve.csv").write_text(
        f"# SYNTHETIC BLIND-TEST pump BLD-{name} - not a real product.\n{hdr}\n" + "\n".join(rows) + "\n",
        encoding="utf-8")
    return {"datasheet": f"data/blind/t2/pumps/{name}_datasheet.pdf",
            "curve_table": f"data/blind/t2/pumps/{name}_curve.csv",
            "fields": {"motor_kw": round(motor_kw, 3), "voltage": V, "frequency": F, "phases": ph}}


def pumps(key: dict, manifest: dict) -> None:
    for pid, P in PUMP_PROJECTS.items():
        spec = pump_spec(pid)
        proj = f"data/blind/t2/pumps/{pid}_project_data.json"
        (REPO / proj).write_text(json.dumps({
            "_note": "SYNTHETIC BLIND TEST project data (what specs rarely state).",
            "suction": {"suction_pipe_id_mm": SUCTION_ID_MM, "density_kg_m3": RHO, "p_vapor_kpa": P_VAPOR_KPA}},
            indent=2) + "\n", encoding="utf-8")
        for n, kind in enumerate(KIND, 1):
            kind = FIFTH[pid] if kind == "fifth" else kind
            p = pump_params(pid, kind)
            motor_kw = motor_for(pid, p, kind)
            supply = P["supply"]
            if kind == "wrong_frequency":
                supply = (supply[0], 50 if supply[1] == 60 else 60, supply[2])
            if kind == "wrong_voltage":
                supply = (460 if supply[0] != 460 else 400, supply[1], supply[2])
            d = pump_docs(pid, n, kind, p, motor_kw, supply)
            cid = f"{pid}-{n}"
            manifest["pumps"].append({"case": cid, "spec": spec, "datasheet": d["datasheet"],
                                      "curve_table": d["curve_table"], "project_data": proj})
            key["pumps"][cid] = {**pump_truth(pid, kind, p, motor_kw, supply), "fields": d["fields"]}


# ====================================================================================== SWITCHGEAR
SQ3 = math.sqrt(3)


def tx(kva, v, z, tol=7.5, min_z=False):
    return kva * 1000 / (SQ3 * v) / (z / 100 * ((1 - tol / 100) if min_z else 1)) / 1000


def gen(kva, v, xd):
    return kva * 1000 / (SQ3 * v) / xd / 1000


SW_PROJECTS = {
    "S1": dict(v=(480, 277), bus=3000, sccr=65, enc="NEMA 1", entry="top", style="csi",
               sources=[dict(name="TX-1", kind="transformer", kva=2500, voltage_v=480, impedance_pct=5.75),
                        dict(name="MOT-1", kind="motors", motor_fla_a=300, contribution_multiplier=4)],
               scen=[("normal", 1100, ["TX-1", "MOT-1"], False), ("tie_closed_partner_out", 2300, ["TX-1", "MOT-1"], True)],
               room=dict(length_mm=7000, depth_mm=3400, floor_rating_kpa=14, entrances=2, working_space_condition=2)),
    "S2": dict(v=(208, 120), bus=1200, sccr=42, enc="NEMA 1", entry="bottom", style="table",
               sources=[dict(name="TX-2", kind="transformer", kva=500, voltage_v=208, impedance_pct=4.5),
                        dict(name="MOT-2", kind="motors", motor_fla_a=150, contribution_multiplier=4)],
               scen=[("normal", 700, ["TX-2", "MOT-2"], False), ("full_load", 930, ["TX-2", "MOT-2"], True)],
               room=dict(length_mm=4000, depth_mm=2600, floor_rating_kpa=10, entrances=1, working_space_condition=1)),
    "S3": dict(v=(600, 347), bus=2000, sccr=50, enc="NEMA 12", entry="either", style="dash",
               sources=[dict(name="TX-3", kind="transformer", kva=2000, voltage_v=600, impedance_pct=5.75),
                        dict(name="GEN-3", kind="generator", kva=1000, voltage_v=600, subtransient_reactance_pu=0.15),
                        dict(name="MOT-3", kind="motors", motor_fla_a=250, contribution_multiplier=4)],
               scen=[("normal", 1300, ["TX-3", "MOT-3"], False),
                     ("closed_transition_retransfer", 1300, ["TX-3", "GEN-3", "MOT-3"], True)],
               room=dict(length_mm=6000, depth_mm=3000, floor_rating_kpa=15, entrances=2, working_space_condition=2)),
    "S4": dict(v=(480, 277), bus=4000, sccr=100, enc="NEMA 1", entry="top", style="numbered",
               sources=[dict(name="TX-4", kind="transformer", kva=3000, voltage_v=480, impedance_pct=5.75),
                        dict(name="GEN-4", kind="generator", kva=2000, voltage_v=480, subtransient_reactance_pu=0.16),
                        dict(name="MOT-4", kind="motors", motor_fla_a=600, contribution_multiplier=4)],
               scen=[("normal_2n", 1650, ["TX-4", "MOT-4"], False), ("partner_side_out", 3300, ["TX-4", "MOT-4"], True),
                     ("retransfer", 3300, ["TX-4", "GEN-4", "MOT-4"], True)],
               room=dict(length_mm=8000, depth_mm=3300, floor_rating_kpa=12, entrances=2, working_space_condition=3)),
    "S5": dict(v=(480, 277), bus=1600, sccr=50, enc="IP31", entry="bottom", style="iec",
               sources=[dict(name="TX-5", kind="transformer", kva=1500, voltage_v=480, impedance_pct=5.75),
                        dict(name="MOT-5", kind="motors", motor_fla_a=200, contribution_multiplier=4)],
               scen=[("normal", 1100, ["TX-5", "MOT-5"], False), ("maximum_demand", 1250, ["TX-5", "MOT-5"], True)],
               room=dict(length_mm=5000, depth_mm=2800, floor_rating_kpa=12, entrances=2, working_space_condition=1)),
    "S6": dict(v=(480, 277), bus=2500, sccr=65, enc="NEMA 1", entry="top", style="prose",
               sources=[dict(name="TX-6", kind="transformer", kva=2500, voltage_v=480, impedance_pct=5.75),
                        dict(name="MOT-6", kind="motors", motor_fla_a=350, contribution_multiplier=4)],
               scen=[("normal", 1500, ["TX-6", "MOT-6"], False), ("peak", 2000, ["TX-6", "MOT-6"], True)],
               room=dict(length_mm=6500, depth_mm=3200, floor_rating_kpa=13, entrances=2, working_space_condition=2)),
}


def base_cand(pid: str) -> dict:
    P = SW_PROJECTS[pid]
    return dict(rated_v=600, phases=3, wires=4, hz=60, bus=P["bus"], main=P["bus"], main100=True, sccr=P["sccr"],
                main_int=P["sccr"], feeder_int=P["sccr"], enc=P["enc"],
                entry=["top", "bottom"] if P["entry"] == "either" else [P["entry"]],
                width=None, depth=1524, weight=None, rear=False, pull=None)


SW_CANDS = {   # pid -> list of (trap, overrides)
    "S1": [("direct", dict(width=4000, weight=4200)),
           ("80pct_ok", dict(width=4000, weight=4200, main100=False)),          # 1.25 x 2300 = 2875 <= 3000
           ("feeder_int_low", dict(width=4000, weight=4200, feeder_int=50)),
           ("rear_access_room_too_shallow", dict(width=3800, weight=4000, rear=True)),
           ("bottom_only_pull_section", dict(width=4000, weight=4200, entry=["bottom"], pull=(800, 350)))],
    "S2": [("direct", dict(width=1600, depth=900, weight=900, rated_v=240)),
           ("80pct_ok_near", dict(width=1600, depth=900, weight=900, main100=False, rated_v=600)),  # 1187.5 <= 1200
           ("sccr_below_spec", dict(width=1600, depth=900, weight=900, sccr=35, main_int=35, feeder_int=35)),
           ("egress_one_door", dict(width=2100, depth=900, weight=1100)),
           ("missing_interrupting", dict(width=1600, depth=900, weight=900, main_int=None, feeder_int=None))],
    "S3": [("direct", dict(width=3600, weight=3000)),
           ("enclosure_nema1", dict(width=3600, weight=3000, enc="NEMA 1")),
           ("rated_480v", dict(width=3600, weight=3000, rated_v=480)),
           ("feeder_int_below_retransfer", dict(width=3600, weight=3000, feeder_int=42)),
           ("50hz", dict(width=3600, weight=3000, hz=50))],
    "S4": [("direct", dict(width=4800, weight=6500, sccr=100)),
           ("80pct_overloaded", dict(width=4800, weight=6500, main100=False)),   # 1.25 x 3300 = 4125 > 4000
           ("floor_overload", dict(width=4800, weight=11000)),
           ("too_long", dict(width=8400, weight=9000)),
           ("100pct_not_stated", dict(width=4800, weight=6500, main100=None))],
    "S5": [("direct", dict(width=2400, depth=1200, weight=2100)),
           ("ip54_ok", dict(width=2400, depth=1200, weight=2100, enc="IP54")),
           ("ip20", dict(width=2400, depth=1200, weight=2100, enc="IP20")),
           ("top_only", dict(width=2400, depth=1200, weight=2100, entry=["top"])),
           ("80pct_ok", dict(width=2400, depth=1200, weight=2100, main100=False))],   # 1.25 x 1250 = 1562.5 <= 1600
    "S6": [("direct", dict(width=3600, weight=3400)),
           ("bottom_only_pull_section", dict(width=3600, weight=3400, entry=["bottom"], pull=(900, 500))),
           ("pull_section_too_long", dict(width=5800, weight=5000, entry=["bottom"], pull=(900, 500))),
           ("main_int_low", dict(width=3600, weight=3400, main_int=50)),
           ("weight_not_stated", dict(width=3600, weight=None))],
}
DS_STYLES = ["colon", "table", "prose", "us", "pipe"]
WS = {"0-150": (914, 914, 914), "151-600": (914, 1067, 1219)}


def sw_truth(pid: str, c: dict) -> dict:
    """Closed-form classification, written independently of equiva (published rules only)."""
    P = SW_PROJECTS[pid]
    V, Vg = P["v"]
    src = {s["name"]: s for s in P["sources"]}
    fails, unknowns_crit, unknowns_other, notes = [], [], [], []
    repair_used = None

    def ka(name, min_z):
        s = src[name]
        if s["kind"] == "transformer":
            return tx(s["kva"], s["voltage_v"], s["impedance_pct"], min_z=min_z)
        if s["kind"] == "generator":
            return gen(s["kva"], s["voltage_v"], s["subtransient_reactance_pu"])
        return s["motor_fla_a"] * s["contribution_multiplier"] / 1000

    if c["rated_v"] < V:
        fails.append(f"rated voltage {c['rated_v']} < {V}")
    if c["hz"] != 60:
        fails.append(f"frequency {c['hz']} Hz")
    if c["bus"] < P["bus"]:
        fails.append("bus rating")
    guard(f"{pid} sccr spec", c["sccr"], P["sccr"]) if c["sccr"] != P["sccr"] else None
    if c["sccr"] < P["sccr"]:
        fails.append(f"SCCR {c['sccr']} kA < spec {P['sccr']} kA")
    faults = {}
    for name, load, srcs, min_z in P["scen"]:
        f = sum(ka(s, min_z) for s in srcs)
        faults[name] = round(f, 3)
        guard(f"{pid} {name} sccr", c["sccr"], f)
        if c["sccr"] < f:
            fails.append(f"{name}: SCCR {c['sccr']} < {f:.2f} kA")
        if c["main_int"] is None or c["feeder_int"] is None:
            unknowns_crit.append(f"{name}: interrupting rating not stated")
        else:
            lo = min(c["main_int"], c["feeder_int"])
            guard(f"{pid} {name} int", lo, f)
            if lo < f:
                fails.append(f"{name}: interrupting {lo} < {f:.2f} kA")
        if c["main100"] is None:
            unknowns_crit.append(f"{name}: 100 % rating not stated")
        else:
            duty = load if c["main100"] else 1.25 * load
            guard(f"{pid} {name} duty", duty, c["main"])
            if duty > c["main"]:
                fails.append(f"{name}: main duty {duty} A > {c['main']} A")
    # enclosure
    enc_ok = enclosure_ok(c["enc"], P["enc"])
    if enc_ok is False:
        fails.append(f"enclosure {c['enc']} does not meet {P['enc']}")
    elif enc_ok is None:
        unknowns_other.append("enclosure equivalence")
    width, weight, entry = c["width"], c["weight"], c["entry"]
    need = P["entry"]
    entry_ok = need == "either" or need in entry
    if not entry_ok:
        if need == "top" and c["pull"]:
            repair_used = "top_entry_pull_section"
            width, weight = width + c["pull"][0], (None if weight is None else weight + c["pull"][1])
        else:
            fails.append(f"cable entry {entry} vs required {need}")
    room = P["room"]
    ws = WS["0-150" if Vg <= 150 else "151-600"][room["working_space_condition"] - 1]
    need_depth = c["depth"] + ws * (2 if c["rear"] else 1)
    guard(f"{pid} ws", need_depth, room["depth_mm"])
    if need_depth > room["depth_mm"]:
        fails.append(f"working space {need_depth} mm > room depth {room['depth_mm']}")
    guard(f"{pid} length", width, room["length_mm"])
    if width > room["length_mm"]:
        fails.append(f"line-up {width} mm > wall {room['length_mm']}")
    if P["bus"] >= 1200 and width > 1800 and room["entrances"] < 2:
        fails.append("NEC 110.26(C)(2): needs two entrances")
    if weight is None:
        unknowns_other.append("weight not stated: floor loading")
    else:
        kpa = weight * 9.80665 / (width / 1000 * c["depth"] / 1000) / 1000
        guard(f"{pid} floor", kpa, room["floor_rating_kpa"])
        if kpa > room["floor_rating_kpa"]:
            fails.append(f"floor {kpa:.2f} kPa > {room['floor_rating_kpa']}")
    if fails:
        label = "INCOMPATIBLE"
    elif unknowns_crit:
        label = "INSUFFICIENT_EVIDENCE"
    elif repair_used or unknowns_other:
        label = "CONDITIONAL_EQUIVALENT"
    else:
        label = "DIRECT_EQUIVALENT"
    return {"expected": label, "fails": fails, "unknowns": unknowns_crit + unknowns_other,
            "repair": repair_used, "available_fault_ka": faults}


NEMA_IP = {"1": "IP10", "2": "IP11", "12": "IP52"}


def enclosure_ok(have: str, need: str):
    if have == need:
        return True
    hk, nk = have.split()[0] if have.startswith("NEMA") else "IP", need.split()[0] if need.startswith("NEMA") else "IP"
    if hk == "NEMA" and nk == "NEMA":
        ladder = ["1", "2", "12"]
        return ladder.index(have.split()[1]) >= ladder.index(need.split()[1])
    if hk == "IP" and nk == "IP":
        return int(have[2]) >= int(need[2]) and int(have[3]) >= int(need[3])
    return None


def sw_spec(pid: str) -> str:
    P = SW_PROJECTS[pid]
    V, Vg = P["v"]
    entry = {"top": "from above (top entry)", "bottom": "from below (bottom entry)",
             "either": "top or bottom entry acceptable"}[P["entry"]]
    style = P["style"]
    t = f"Main switchboard MSB-{pid} [SYNTHETIC BLIND TEST]"
    if style == "csi":
        body = (f"SECTION 26 24 13 - SWITCHBOARDS\n{t}\n2.1 RATINGS\nA. Service: {V}Y/{Vg} V, three-phase, four-wire,"
                f" 60 Hz.\nB. Main bus shall be rated {P['bus']} A, copper.\nC. Short-circuit current rating shall be"
                f" not less than {P['sccr']} kA symmetrical.\n2.2 ENCLOSURE\nA. {P['enc']}, indoor.\nB. Cables shall"
                f" enter {entry}.\n")
    elif style == "table":
        body = (f"{t}\nSWITCHBOARD SCHEDULE\nService voltage\n{V}Y/{Vg} V\nPhases / wires\n3-phase, 4-wire\n"
                f"Frequency\n60 Hz\nMain bus\n{P['bus']} A\nShort-circuit rating\n{P['sccr']} kA\nEnclosure\n"
                f"{P['enc']}\nCable entry\n{P['entry'].capitalize()}\n")
    elif style == "dash":
        body = (f"Electrical equipment specification E-12 - switchboards\n{t}\n- Distribution: {V}Y/{Vg} V, 3 phase, "
                f"4 wire, 60 Hz\n- Main bus: {P['bus']} A\n- SCCR: {P['sccr']} kA\n- Enclosure: {P['enc']} (dusty "
                f"process area)\n- Cable entry: {'top or bottom' if P['entry'] == 'either' else P['entry']}\n")
    elif style == "numbered":
        body = (f"{t}\n2.1.1 System: {V}Y/{Vg} V, 3-phase, 4-wire, 60 Hz\n2.1.2 Main bus ampacity: {P['bus']} A\n"
                f"2.1.3 Short-circuit current rating: {P['sccr']} kA symmetrical\n2.1.4 Enclosure: {P['enc']}\n"
                f"2.1.5 Cable entry: {P['entry']}\n")
    elif style == "iec":
        body = (f"{t}\nLow-voltage switchgear assembly - technical requirements\nRated operational voltage: {V}Y/{Vg} V,"
                f" 3-phase 4-wire, 60 Hz\nRated current of the main busbar: {P['bus']} A\nRated short-circuit current"
                f" rating: {P['sccr']} kA\nDegree of protection: {P['enc']}\nCable entry: {P['entry']}\n")
    else:   # prose
        body = (f"{t}\nThe switchboard serves a {V}Y/{Vg} V, three-phase, four-wire, 60 Hz system.\nIts main bus is "
                f"rated {P['bus']} A and its short-circuit current rating is {P['sccr']} kA.\nThe enclosure is "
                f"{P['enc']}. Cables arrive from above, so top entry is required.\n")
    path = OUT / "switchgear" / f"{pid}_spec.pdf"
    pdf(path, [("Switchboard specification", body)], letter=True)
    return str(path.relative_to(REPO)).replace("\\", "/")


def sw_datasheet(pid: str, n: int, c: dict, style: str) -> str:
    name = f"{pid}-{n}"
    mfr = f"BLIND-MFR-{name} [SYNTHETIC]"
    inch = style == "us"
    L = (lambda mm: f"{mm / 25.4:.1f} in") if inch else (lambda mm: f"{mm:g} mm")
    W = (lambda kg: f"{kg / 0.45359237:,.0f} lb") if inch else (lambda kg: f"{kg:,.0f} kg")
    m100 = {True: "100% rated", False: "80% rated (standard)", None: ""}[c["main100"]]
    entry = " and ".join(c["entry"])
    lines = {
        "make": mfr, "model": f"BLD-SWBD-{name}",
        "volt": f"{c['rated_v']} V maximum", "sys": f"3-phase, 4-wire, {c['hz']} Hz",
        "bus": f"{c['bus']} A", "main": f"{c['main']} A" + (f", {m100}" if m100 else ""),
        "sccr": f"{c['sccr']} kA", "mint": None if c["main_int"] is None else f"{c['main_int']} kA",
        "fint": None if c["feeder_int"] is None else f"{c['feeder_int']} kA", "enc": c["enc"],
        "entry": entry, "w": L(c["width"]), "d": L(c["depth"]),
        "wt": None if c["weight"] is None else W(c["weight"]),
        "rear": "front and rear accessible" if c["rear"] else "front accessible, no rear access required",
        "pull": None if not c["pull"] else f"{L(c['pull'][0])} wide, {W(c['pull'][1])}",
    }
    if style == "colon":
        out = [f"Manufacturer: {lines['make']}", f"Model: {lines['model']}", f"Rated voltage: {lines['volt']}",
               f"System: {lines['sys']}", f"Main bus rating: {lines['bus']}", f"Main breaker: {lines['main']}",
               f"Short-circuit current rating: {lines['sccr']}"]
        out += [f"Main breaker interrupting rating: {lines['mint']}"] if lines["mint"] else []
        out += [f"Feeder breaker interrupting rating: {lines['fint']}"] if lines["fint"] else []
        out += [f"Enclosure: {lines['enc']}", f"Cable entry: {lines['entry']}" + (" only" if len(c["entry"]) == 1 else ""),
                f"Dimensions: {lines['w']} wide x {lines['d']} deep x 2286 mm high"]
        out += [f"Shipping weight: {lines['wt']}"] if lines["wt"] else []
        out += [f"Access: {lines['rear']}"]
        out += [f"Top-entry pull section (option): {lines['pull']}"] if lines["pull"] else []
    elif style == "table":
        cells = [("Manufacturer", lines["make"]), ("Model", lines["model"]), ("Rated voltage", lines["volt"]),
                 ("System", lines["sys"]), ("Main bus", lines["bus"]), ("Main breaker", lines["main"]),
                 ("SCCR", lines["sccr"])]
        cells += [("Main breaker interrupting rating", lines["mint"])] if lines["mint"] else []
        cells += [("Feeder breaker interrupting rating", lines["fint"])] if lines["fint"] else []
        cells += [("Enclosure", lines["enc"]), ("Cable entry", lines["entry"]), ("Width", lines["w"]),
                  ("Depth", lines["d"])]
        cells += [("Weight", lines["wt"])] if lines["wt"] else []
        cells += [("Access", lines["rear"])]
        cells += [("Top-entry pull section (option)", lines["pull"])] if lines["pull"] else []
        out = [x for cell in cells for x in cell]
    elif style == "prose":
        out = [f"{lines['make']} offers the {lines['model']} switchboard.",
               f"It is rated {lines['volt']} for {lines['sys']} systems.",
               f"The main bus is rated {lines['bus']} and the main breaker is {lines['main']}.",
               f"The short-circuit current rating is {lines['sccr']}."]
        if lines["mint"]:
            out.append(f"The main breaker interrupting rating is {lines['mint']} and the feeder breaker "
                       f"interrupting rating is {lines['fint']}.")
        out += [f"The enclosure is {lines['enc']}.", f"Cable entry is {lines['entry']}" +
                (" only." if len(c["entry"]) == 1 else "."),
                f"The line-up is {lines['w']} wide x {lines['d']} deep."]
        out += [f"Shipping weight is {lines['wt']}."] if lines["wt"] else []
        out += [f"Access: {lines['rear']}."]
        out += [f"A top-entry pull section is available as an option: {lines['pull']}."] if lines["pull"] else []
    elif style == "us":
        out = [f"Mfr: {lines['make']}", f"Catalog number: {lines['model']}", f"Voltage rating: {c['rated_v']} Vac max",
               f"{lines['sys']}", f"{c['bus']} A copper main bus", f"Main circuit breaker: {lines['main']}",
               f"Bus bracing: {c['sccr'] * 1000:,} A RMS sym"]
        out += [f"Main breaker {c['main']} A, {c['main_int']} kAIC"] if lines["mint"] else []
        out += [f"Feeder breakers: {c['feeder_int']} kAIC"] if lines["fint"] else []
        out += [f"Enclosure: {lines['enc'].replace('NEMA ', 'NEMA Type ')}",
                f"Cable entry: {lines['entry']}" + (" only" if len(c["entry"]) == 1 else ""),
                f"Dimensions: {lines['w']} wide x {lines['d']} deep x 90.0 in high"]
        out += [f"Shipping weight: {lines['wt']}"] if lines["wt"] else []
        out += [lines["rear"].capitalize()]
        out += [f"Top-entry pull section (option): {lines['pull']}"] if lines["pull"] else []
    else:   # pipe
        rows = [("Manufacturer", lines["make"]), ("Model", lines["model"]), ("Rated voltage", lines["volt"]),
                ("System", lines["sys"]), ("Main bus rating", lines["bus"]), ("Main breaker", lines["main"]),
                ("Short-circuit current rating", lines["sccr"])]
        rows += [("Main breaker interrupting rating", lines["mint"])] if lines["mint"] else []
        rows += [("Feeder breaker interrupting rating", lines["fint"])] if lines["fint"] else []
        rows += [("Enclosure", lines["enc"]), ("Cable entry", lines["entry"]), ("Width", lines["w"]),
                 ("Depth", lines["d"])]
        rows += [("Weight", lines["wt"])] if lines["wt"] else []
        rows += [("Access", lines["rear"])]
        rows += [("Top-entry pull section (option)", lines["pull"])] if lines["pull"] else []
        out = [f"{a} | {b}" for a, b in rows]
    path = OUT / "switchgear" / f"{name}_datasheet.pdf"
    pdf(path, [(f"{mfr} - datasheet", "\n".join(out))], letter=inch)
    return str(path.relative_to(REPO)).replace("\\", "/")


def switchgear(key: dict, manifest: dict) -> None:
    for pid, P in SW_PROJECTS.items():
        spec = sw_spec(pid)
        proj = f"data/blind/t2/switchgear/{pid}_project_data.json"
        (REPO / proj).write_text(json.dumps({
            "_note": "SYNTHETIC BLIND TEST project data: single-line sources, operating states, room.",
            "_provenance": "SYNTHETIC_DEMO",
            "sources": P["sources"],
            "scenarios": [{"name": n, "continuous_load_a": load, "sources": s, "transformer_at_min_impedance": mz}
                          for n, load, s, mz in P["scen"]],
            "room": {"name": f"Electrical room {pid}", **P["room"]}}, indent=2) + "\n", encoding="utf-8")
        for n, (trap, ov) in enumerate(SW_CANDS[pid], 1):
            c = {**base_cand(pid), **ov}
            style = DS_STYLES[(n - 1 + list(SW_PROJECTS).index(pid)) % len(DS_STYLES)]
            ds = sw_datasheet(pid, n, c, style)
            cid = f"{pid}-{n}"
            manifest["switchgear"].append({"case": cid, "spec": spec, "datasheet": ds, "project_data": proj})
            t = sw_truth(pid, c)
            fields = {"rated_voltage_v": c["rated_v"], "frequency_hz": c["hz"], "bus_rating_a": c["bus"],
                      "main_breaker_a": c["main"], "main_breaker_100pct_rated": c["main100"],
                      "short_circuit_rating_ka": c["sccr"], "main_interrupting_ka": c["main_int"],
                      "feeder_interrupting_ka": c["feeder_int"], "enclosure": c["enc"],
                      "cable_entry": sorted(c["entry"]), "width_mm": c["width"], "depth_mm": c["depth"],
                      "weight_kg": c["weight"], "rear_access_required": c["rear"]}
            key["switchgear"][cid] = {**t, "trap": trap, "datasheet_style": style, "fields": fields}


if __name__ == "__main__":
    (OUT / "pumps").mkdir(parents=True, exist_ok=True)
    (OUT / "switchgear").mkdir(parents=True, exist_ok=True)
    key = {"package": "data/blind/t2", "pumps": {}, "switchgear": {}}
    manifest = {"_note": "SYNTHETIC T2 blind set: inputs only (no answers).", "pumps": [], "switchgear": []}
    pumps(key, manifest)
    switchgear(key, manifest)
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    if borderline:
        print("BORDERLINE (fix before sealing):", *borderline, sep="\n  ")
    blob = json.dumps(key, indent=2, sort_keys=True).encode("utf-8")
    (HERE / "answer_key.json").write_bytes(blob)
    print("answer_key sha256:", hashlib.sha256(blob).hexdigest())
    from collections import Counter
    for part in ("pumps", "switchgear"):
        print(part, Counter(v["expected"] for v in key[part].values()))
