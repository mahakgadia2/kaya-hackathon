"""T2 blind set: run every case once through Equiva and through a one-prompt LLM baseline, and record the answers.

    .venv/Scripts/python scripts/run_blind_t2.py [--only pumps|switchgear] [--no-baseline] [--limit N]
                                                 [--baseline-model NAME]

This script knows nothing about the expected answers: the key is sealed (SHA-256 in docs/BLIND_T2.md) and is
published only after this script's output is committed. It writes docs/BLIND_T2_RESULTS.json, or
docs/BLIND_T2_RESULTS_<kind>.json with --only (each recorded once: it refuses to overwrite them);
scripts/score_blind_t2.py compares them with the key after the reveal.
A case whose language steps hit a failed model call (free-tier quota, network) is recorded as "not_run" with the
error, never as an answer. --baseline-model runs the baseline on another model (e.g. when the first model's daily
free quota is spent); the model used is recorded per answer.

Equiva   = screening_svc.screen_substitution (the MCP tool). Pumps: language steps use the configured Gemini
           model (or recorded outputs); numbers are deterministic. Switchgear: rule-based reader, no model.
Baseline = one prompt per case to the same Gemini model: the documents' text in, one label out. No tools, no
           engineering code. Every call is counted; a call that could not run (quota, network) is "not run".
OWNER: Udityt0989.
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
from typing import Literal

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pydantic import BaseModel  # noqa: E402

from equiva import config, llm  # noqa: E402
from equiva.agents import docs  # noqa: E402
from equiva.services.screening_svc import screen_substitution  # noqa: E402

OUT = ROOT / "docs" / "BLIND_T2_RESULTS.json"
MANIFEST = ROOT / "data" / "blind" / "t2" / "manifest.json"
LABELS = ("DIRECT_EQUIVALENT", "CONDITIONAL_EQUIVALENT", "INSUFFICIENT_EVIDENCE", "INCOMPATIBLE")
CALLS: list[dict] = []
_orig_log = llm._log


def _capture(agent, tool, meta, status, summary, case_id):   # count every model call (live or cached)
    CALLS.append({"agent": agent, "tool": tool, "status": status, **meta.as_dict()})
    return _orig_log(agent, tool, meta, status, summary, case_id)


llm._log = _capture


class BaselineAnswer(BaseModel):
    label: Literal["DIRECT_EQUIVALENT", "CONDITIONAL_EQUIVALENT", "INSUFFICIENT_EVIDENCE", "INCOMPATIBLE"]
    reason: str


BASELINE_PROMPT = """You are a senior engineer screening a proposed substitute for specified equipment.
Read the specification, the supplier's datasheet and the project data below and classify the substitute as exactly
one of:
- DIRECT_EQUIVALENT: works in this system as offered in every operating case
- CONDITIONAL_EQUIVALENT: works only with a modification, option or missing non-critical evidence
- INSUFFICIENT_EVIDENCE: a critical value needed to decide is missing or outside the published data
- INCOMPATIBLE: fails a mandatory requirement in at least one operating case
Answer as JSON {{"label": ..., "reason": ...}} with a one-sentence reason.

=== SPECIFICATION ===
{spec}
=== SUPPLIER DATASHEET ===
{datasheet}
=== PROJECT DATA ===
{project}
{curve}"""


def _text(path: str) -> str:
    return "\n".join(t for _, t in docs.page_texts(path))


def _git() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True).stdout.strip()
    except OSError:
        return "unknown"


def run_equiva(kind: str, c: dict) -> dict:
    n0 = len(CALLS)
    t0 = time.perf_counter()
    if kind == "pumps":
        r = screen_substitution(c["spec"], c["datasheet"], curve_table_path=c["curve_table"],
                                project_data_path=c["project_data"])
    else:
        r = screen_substitution(c["spec"], c["datasheet"], project_data_path=c["project_data"])
    ms = round((time.perf_counter() - t0) * 1000, 1)
    res = r.result or {}
    er = res.get("engineering_result") or {}
    cfg = res.get("configuration") or {}
    fields = ({k: cfg.get(k) for k in ("motor_kw", "voltage_v", "frequency_hz", "phases")} if kind == "pumps" else
              {k: cfg.get(k) for k in ("rated_voltage_v", "frequency_hz", "bus_rating_a", "main_breaker_a",
                                       "main_breaker_100pct_rated", "short_circuit_rating_ka", "main_interrupting_ka",
                                       "feeder_interrupting_ka", "enclosure", "cable_entry", "width_mm", "depth_mm",
                                       "weight_kg", "rear_access_required")})
    evidence = []
    if kind == "switchgear":
        evidence = [{"field": f, **{k: e.get(k) for k in ("file_or_url", "page", "excerpt")}}
                    for f, e in (cfg.get("field_evidence") or {}).items()]
    else:
        sub = res.get("submittal") or {}
        for item in (sub.get("lines") or []):
            item = item if isinstance(item, dict) else item.model_dump(mode="json")
            for e in (item.get("submittal_evidence") or []):
                if isinstance(e, dict) and e.get("excerpt"):
                    evidence.append({"field": item.get("requirement_key"),
                                     **{k: e.get(k) for k in ("file_or_url", "page", "excerpt")}})
    calls = CALLS[n0:]
    failed = [x for x in calls if x["status"] != "OK"]
    return {"not_run": (f"{len(failed)} of {len(calls)} model calls failed ({failed[0]['status']}); "
                        "language steps did not run, so the verdict is not Equiva's answer") if failed else None,
            "verdict": res.get("verdict"), "status": getattr(r.status, "value", r.status), "errors": r.errors,
            "ms": ms, "fields": fields, "evidence": evidence,
            "calculated_values": {k: v for k, v in (r.calculated_values or {}).items()
                                  if isinstance(v, (int, float, str, bool)) or v is None},
            "fails": [f"{x['requirement_key']}@{x.get('scenario')}" for x in er.get("checks", [])
                      if x.get("status") == "FAIL" and x.get("mandatory")],
            "unknowns": [f"{x['requirement_key']}@{x.get('scenario')}" for x in er.get("checks", [])
                         if x.get("status") == "UNKNOWN" and x.get("mandatory") and x.get("category") != "unsupported"],
            "modes": sorted({s.get("mode") for s in res.get("steps", []) if s.get("mode")}),
            "model_calls": {"failed": len(failed), "live": sum(1 for x in calls if not x["cached"] and x["status"] == "OK"),
                            "cached": sum(1 for x in calls if x["cached"]),
                            "latency_ms_live": round(sum(x["latency_ms"] or 0 for x in calls if not x["cached"]), 1)},
            "plain_summary": res.get("plain_summary")}


BASELINE_MODEL = ""


def run_baseline(kind: str, c: dict) -> dict:
    curve = ""
    if kind == "pumps":
        curve = "=== PUMP CURVE TABLE (CSV) ===\n" + (ROOT / c["curve_table"]).read_text(encoding="utf-8")
    prompt = BASELINE_PROMPT.format(spec=_text(c["spec"]), datasheet=_text(c["datasheet"]),
                                    project=(ROOT / c["project_data"]).read_text(encoding="utf-8"), curve=curve)
    t0 = time.perf_counter()
    saved = config.GEMINI_MODEL
    if BASELINE_MODEL:
        config.GEMINI_MODEL = BASELINE_MODEL
    try:
        ans, meta = llm.generate_json(prompt, BaselineAnswer, agent="baseline_one_prompt", tool="blind_t2_baseline",
                                      case_id=c["case"])
    except Exception as e:   # quota, network, no key: not run, never scored as wrong
        return {"label": None, "model": config.GEMINI_MODEL, "not_run": f"{type(e).__name__}: {str(e)[:160]}"}
    finally:
        config.GEMINI_MODEL = saved
    return {"label": ans.label, "reason": ans.reason, "cached": meta.cached, "latency_ms": meta.latency_ms,
            "wall_ms": round((time.perf_counter() - t0) * 1000, 1), "input_tokens": meta.input_tokens,
            "output_tokens": meta.output_tokens, "model": meta.model}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["pumps", "switchgear"])
    ap.add_argument("--no-baseline", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--manifest", default=str(MANIFEST), help="another manifest (smoke tests on demo files)")
    ap.add_argument("--pause", type=float, default=4.0, help="seconds between live baseline calls (free tier)")
    ap.add_argument("--baseline-model", default="", help="model for the baseline only (default: GEMINI_MODEL)")
    a = ap.parse_args()
    global BASELINE_MODEL
    BASELINE_MODEL = a.baseline_model.strip()
    if a.only and a.out == str(OUT):
        a.out = str(OUT.with_name(f"BLIND_T2_RESULTS_{a.only}.json"))
    out = Path(a.out)
    official = {OUT.resolve(), OUT.with_name("BLIND_T2_RESULTS_pumps.json").resolve(),
                OUT.with_name("BLIND_T2_RESULTS_switchgear.json").resolve(),
                OUT.with_name("BLIND_T2_RESULTS_switchgear_baseline.json").resolve()}
    if out.exists() and out.resolve() in official:
        sys.exit(f"{out} exists: the frozen run is recorded once. Use --out for a labelled re-run.")
    manifest = json.loads(Path(a.manifest).read_text(encoding="utf-8"))
    rec = {"commit": _git(), "started": dt.datetime.now().isoformat(timespec="seconds"),
           "model": config.GEMINI_MODEL, "baseline_model": BASELINE_MODEL or config.GEMINI_MODEL,
           "only": a.only, "llm_available": config.llm_available(),
           "machine": f"{platform.system()} {platform.release()}, {platform.processor()}, Python "
                      f"{platform.python_version()}", "pumps": {}, "switchgear": {}}
    for kind in ("pumps", "switchgear"):
        if a.only and kind != a.only:
            continue
        for c in manifest[kind][: a.limit]:
            e = run_equiva(kind, c)
            b = None if a.no_baseline else run_baseline(kind, c)
            rec[kind][c["case"]] = {"inputs": c, "equiva": e, "baseline": b}
            print(f"{c['case']}: equiva {e['verdict']}{' NOT RUN' if e['not_run'] else ''} ({e['ms']:.0f} ms, "
                  f"live calls {e['model_calls']['live']}, failed {e['model_calls']['failed']})"
                  + ("" if b is None else f"; baseline {b.get('label') or 'not run'}"), flush=True)
            if b and not b.get("cached") and b.get("label") and a.pause:
                time.sleep(a.pause)
    rec["finished"] = dt.datetime.now().isoformat(timespec="seconds")
    rec["model_calls_total"] = {"failed": sum(1 for x in CALLS if x["status"] != "OK"),
                                "live": sum(1 for x in CALLS if not x["cached"] and x["status"] == "OK"),
                                "cached": sum(1 for x in CALLS if x["cached"])}
    out.write_text(json.dumps(rec, indent=2, default=str) + "\n", encoding="utf-8")
    print("wrote", out)


if __name__ == "__main__":
    main()
