"""Real public pump data through Equiva's deterministic proof (board L15).

Builds PumpConfigurations for real pumps from data/real_public/ (values transcribed from the manufacturer's own
published datasheet, each with its page) and verifies them against the demo project's system (Data Centre Alpha:
SYNTHETIC spec, scenarios and suction). No language model is used: every number is either printed in the datasheet
or computed by equiva/engineering.

    python scripts/real_datasheet_showcase.py                 # writes docs/REAL_DATASHEET.md (refuses to overwrite)
    python scripts/real_datasheet_showcase.py --out other.md  # a re-run, written elsewhere

docs/REAL_DATASHEET.md is the FIRST run, kept unedited. A re-run must go to another file.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from equiva.engineering import curve_table  # noqa: E402
from equiva.engineering.fixtures import load_system  # noqa: E402
from equiva.schemas import (DataProvenance, EvidenceReference, ExtractionMethod, PumpConfiguration,  # noqa: E402
                            VerificationStatus)
from equiva.services import engineering_svc  # noqa: E402

DATA = ROOT / "data" / "real_public" / "pedrollo_F80-160.json"
RECORD = ROOT / "docs" / "REAL_DATASHEET.md"


def configurations(path: Path = DATA) -> list[PumpConfiguration]:
    d = json.loads(path.read_text(encoding="utf-8"))
    src = d["source"]
    out = []
    for key, m in d["models"].items():
        cid = "real_" + m["model"].replace(" ", "").replace("/", "-")
        ev = [EvidenceReference(source_type="datasheet", document_title=src["title"], file_or_url=src["url"],
                                page=e["page"], excerpt=e["excerpt"], extraction_method=ExtractionMethod.MANUAL,
                                verification_status=VerificationStatus.UNVERIFIED,
                                provenance=DataProvenance.REAL_SOURCE)
              for e in d["evidence"]]
        curves, _ = curve_table.load(m["curve"], cid, provenance=DataProvenance.REAL_SOURCE)
        out.append(PumpConfiguration(id=cid, manufacturer=d["common"]["manufacturer"], model=m["model"],
                                     configuration_code=f"{m['model']} (50 Hz, three-phase)",
                                     **{k: v for k, v in d["common"].items() if k != "manufacturer"},
                                     motor_kw=m["motor_kw"], weight_kg=m["weight_kg"], curves=curves,
                                     provenance=DataProvenance.REAL_SOURCE, evidence=ev))
    return out


def run() -> tuple[list[dict], dict]:
    system = load_system()
    rows = []
    for cfg in configurations():
        r = engineering_svc.verify_candidate(cfg, system)
        er = r.result
        aff = None
        if str(getattr(er["classification"], "value", er["classification"])) == "INCOMPATIBLE":
            a = engineering_svc.screen_speed_or_impeller_change(cfg, system)
            aff = a.findings[0].business_message if a.findings else None
        rows.append({"cfg": cfg, "resp": r, "result": er, "affinity": aff})
    return rows, json.loads(DATA.read_text(encoding="utf-8"))["source"]


def _v(x):
    return getattr(x, "value", x)


def render(rows: list[dict], src: dict) -> str:
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                                text=True).stdout.strip()
    except OSError:
        commit = "?"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    L = ["# Real public pump data through Equiva's proof (first run, unedited)", "",
         f"Run {now} on commit `{commit}` by `scripts/real_datasheet_showcase.py`. No language model was used.", "",
         "**What is real and what is synthetic.** The two pumps are real products. Their head curves, motor power, "
         "supply, connections, limits and weights were transcribed by hand from the manufacturer's own published "
         f"datasheet: [{src['title']}]({src['url']}) ({src['bytes']:,} bytes, sha256 `{src['sha256'][:16]}…`, "
         f"retrieved {src['retrieved']}). Each value cites its page. The **system they are checked against is the "
         "synthetic demo project** (Data Centre Alpha: its spec, three operating scenarios and suction conditions). "
         "So this shows Equiva reading a real manufacturer's data and proving it against a duty, not a claim about "
         "any real building. Values the datasheet prints only as chart curves (efficiency, NPSHr) were not "
         "transcribed, so those checks are UNKNOWN by design.", "",
         "**Dry run disclosed.** Before this recorded run, one dry run of this script on the same transcribed data "
         "(no data changed afterwards) exposed four defects, fixed first: (1) this report showed the solver's status "
         "instead of each scenario's flow check; (2) the business message said a pump delivering *too much* flow would "
         "deliver 'only' that flow; (3) the casing-pressure check ignored a published curve that starts at zero flow, "
         "which states the shutoff head; (4) a 400 V motor on a 415 V supply was a FAIL by exact equality, now "
         "UNKNOWN for an engineer (within ±5 %, IEC 60034-1 zone A). Fixes (2)-(4) left the benchmark accuracy rows "
         "and the blind verdicts unchanged.", "",
         "Screening result requiring responsible engineering review; not an approval for purchase.", ""]
    for x in rows:
        cfg, er, r = x["cfg"], x["result"], x["resp"]
        L += [f"## {cfg.manufacturer} {cfg.model} ({cfg.motor_kw:g} kW, {cfg.speed_rpm:g} rpm)", "",
              f"**Verdict: {_v(er['classification'])}** · confidence (evidence quality) {r.confidence_score:.2f}", ""]
        L += ["| Scenario | Allowed flow | Operating point | Flow check |", "|---|---|---|---|"]
        scen = {s.name: s for s in load_system().scenarios}
        flow = {c["scenario"]: _v(c["status"]) for c in er["checks"] if c["requirement_key"] == "operating_flow"}
        for op in er["operating_points"]:
            s = scen.get(op["scenario"])
            q = "none inside the published curve" if op["q_m3h"] is None else f"{op['q_m3h']:.2f} m³/h at {op['h_m']:.2f} m"
            L.append(f"| {op['scenario']} | {s.q_min:g}–{s.q_max:g} m³/h | {q} | {flow.get(op['scenario'], '—')} |")
        L += ["", "| Check | Status | Required (demo spec) | Real datasheet |", "|---|---|---|---|"]
        for c in er["checks"]:
            if c["category"] == "unsupported":
                continue
            name = c["requirement_key"] + (f" [{c['scenario']}]" if c.get("scenario") else "")
            L.append(f"| {name} | {_v(c['status'])} | {c.get('required') or '—'} | {c.get('observed') or '—'} |")
        L += ["", "Business summary: " + " ".join(f.business_message or f.message for f in r.findings[:3])]
        if x["affinity"]:
            L += ["", "Speed / impeller estimate (not evidence): " + x["affinity"]]
        if r.missing_information:
            L += ["", "Missing to complete the proof: " + "; ".join(dict.fromkeys(r.missing_information))]
        L.append("")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=None, help="write here instead of docs/REAL_DATASHEET.md")
    a = ap.parse_args(argv)
    out = Path(a.out) if a.out else RECORD
    if out.resolve() == RECORD.resolve() and RECORD.exists():
        sys.exit("docs/REAL_DATASHEET.md is the recorded first run and is never overwritten; use --out for a re-run")
    rows, src = run()
    out.write_text(render(rows, src), encoding="utf-8")
    for x in rows:
        print(f"{x['cfg'].model}: {_v(x['result']['classification'])}")
    print(f"written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
