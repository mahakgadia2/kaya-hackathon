"""Run the held-out blind package once through `screen_substitution` and record what Equiva says.

    python scripts/run_blind.py                       # writes docs/BLIND_RESULTS_rerun.md
    python scripts/run_blind.py --out docs/X.md --note "POST-FIX REPLAY ..."

docs/BLIND_RESULTS.md is the frozen, once-only record (commit 8ac7c42). This script refuses to overwrite it.
To replay that run's recorded model outputs exactly, with no key and no API calls: GEMINI_MODEL=gemini-3.8-flash.

This script knows nothing about the expected answers. The answer key is sealed (SHA-256 in docs/BLIND_TEST.md)
and is published only after this run is committed, so the comparison cannot influence the code.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import platform
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from equiva import config  # noqa: E402
from equiva.services.screening_svc import screen_substitution  # noqa: E402


def _git_head() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except OSError:
        return "unknown"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", default="data/blind/beta")
    ap.add_argument("--out", default="docs/BLIND_RESULTS_rerun.md")
    ap.add_argument("--note", default="", help="label printed under the title, e.g. 'POST-FIX REPLAY ...'")
    a = ap.parse_args()
    if (ROOT / a.out).resolve() in {(ROOT / "docs" / f"BLIND_RESULTS{s}").resolve() for s in (".md", ".json")}             and (ROOT / "docs" / "BLIND_RESULTS.md").exists():
        sys.exit("docs/BLIND_RESULTS.md is the frozen once-only blind record and is never overwritten. "
                 "Write re-runs elsewhere, e.g. --out docs/BLIND_RESULTS_rerun.md (the default).")
    pkg = Path(a.package)
    runs = []
    for ds in sorted((ROOT / pkg).glob("P*_datasheet.pdf")):
        name = ds.name.split("_")[0]
        t0 = time.perf_counter()
        r = screen_substitution(f"{pkg}/spec_beta.pdf", datasheet_path=f"{pkg}/{ds.name}",
                                curve_table_path=f"{pkg}/{name}_curve.csv",
                                project_data_path=f"{pkg}/project_data_beta.json")
        runs.append((name, r, round(time.perf_counter() - t0, 2)))
    t0 = time.perf_counter()
    ch = screen_substitution(f"{pkg}/spec_gamma_chiller.pdf")
    runs.append(("chiller (spec_gamma)", ch, round(time.perf_counter() - t0, 2)))

    title = ("# Blind package results (Equiva output, recorded before the answer key was opened)" if not a.note
             else "# Blind package results - " + a.note)
    lines = [title, "",
             f"- Package: `{pkg}` · command: `python scripts/run_blind.py --package {pkg}`",
             f"- Code: commit `{_git_head()}` · run {dt.datetime.now():%Y-%m-%d %H:%M} local · Python "
             f"{platform.python_version()} · LLM: {'LIVE ' + config.GEMINI_MODEL if config.llm_available() else 'no live calls (recorded outputs replayed from .llm_cache for ' + (config.GEMINI_MODEL or '-') + ' where present, otherwise FIXTURE)'}",
             "", "| Case | Verdict | Operating flow by scenario | Fails | Cannot check yet | Extraction mode | Wall time |",
             "|---|---|---|---|---|---|---|"]
    raw = {}
    for name, r, secs in runs:
        res = r.result or {}
        er = res.get("engineering_result") or {}
        ops = "; ".join(f"{o['scenario'].split(' - ')[0]}: {o['q_m3h']:.2f} m³/h" if o.get("q_m3h") is not None
                        else f"{o['scenario'].split(' - ')[0]}: —" for o in er.get("operating_points", []))
        checks = er.get("checks", [])
        fails = "; ".join(sorted({c["requirement_key"] + (f"@{c['scenario'].split(' - ')[0]}" if c.get("scenario") else "")
                                  for c in checks if str(c["status"]).endswith("FAIL") and c.get("mandatory")}))
        unk = "; ".join(sorted({c["requirement_key"] + (f"@{c['scenario'].split(' - ')[0]}" if c.get("scenario") else "")
                                for c in checks if str(c["status"]).endswith("UNKNOWN") and c.get("mandatory")
                                and c.get("category") != "unsupported"}))
        mode = ", ".join(sorted({str(s.get("mode")) for s in res.get("steps", []) if s.get("mode")}))
        lines.append(f"| {name} | **{res.get('verdict')}** | {ops or '—'} | {fails or '—'} | {unk or '—'} | {mode or '—'} | {secs} s |")
        raw[name] = {"status": r.status.value, "verdict": res.get("verdict"), "plain_summary": res.get("plain_summary"),
                     "warnings": res.get("warnings"), "errors": r.errors}
    lines += ["", "## Plain-language summaries", ""]
    for name, d in raw.items():
        lines.append(f"**{name}:** {d['plain_summary']}")
        if d["warnings"]:
            lines.append(f"  - warnings: {'; '.join(d['warnings'])}")
        lines.append("")
    (ROOT / a.out).write_text("\n".join(lines), encoding="utf-8")
    (ROOT / a.out).with_suffix(".json").write_text(json.dumps(raw, indent=2, default=str), encoding="utf-8")
    print("\n".join(lines[:12 + len(runs)]))


if __name__ == "__main__":
    main()
