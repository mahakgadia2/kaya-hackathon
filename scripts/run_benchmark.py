"""Benchmark Equiva against simpler screening methods on unseen generated cases (spec §20, TASKS E8).

Methods
  equiva    engineering_svc.verify_candidate (the MCP tool): every scenario, NPSH, motor envelope, interfaces.
  baseline2 deterministic nominal-duty datasheet matching: at the duty flow only, pump head within +/-5 % of the
            duty head, NPSHa - NPSHr >= margin (skipped when the datasheet has no NPSHr), motor kW >= shaft
            power, voltage / frequency / phases equal. Accepts (DIRECT) or rejects (INCOMPATIBLE); never abstains.
  baseline1 LLM-only spec comparison via equiva.llm (Gemini). Without a key, the recorded answers in
            .llm_cache/ are replayed (with their measured latency from docs/benchmark_llm_calls.json), so the
            published numbers reproduce offline. Cases never recorded are reported as "not run", never scored.

Ground truth comes from scripts/gen_cases.py (closed form, independent of equiva.engineering).
Writes measured numbers only. Usage:
  python scripts/run_benchmark.py --n 280 --seed 2026 --out docs/RESULTS.md [--llm-cases 30]
"""
from __future__ import annotations

import argparse
import json
import datetime as dt
import math
import platform
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Literal, Optional

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from pydantic import BaseModel  # noqa: E402

from gen_cases import KINDS, Case, generate  # noqa: E402
from equiva.engineering.curves import get_curve  # noqa: E402
from equiva.services import engineering_svc  # noqa: E402

LABELS = ["DIRECT_EQUIVALENT", "CONDITIONAL_EQUIVALENT", "INSUFFICIENT_EVIDENCE", "INCOMPATIBLE"]
ACCEPT = {"DIRECT_EQUIVALENT", "CONDITIONAL_EQUIVALENT"}
# Measured latency/tokens of every live baseline-1 call, keyed by case id, so that later runs which replay the
# recorded model output from .llm_cache/ still report the latency that was actually measured (never 0 ms).
LLM_CALLS = ROOT / "docs" / "benchmark_llm_calls.json"


def _load_calls() -> dict:
    return json.loads(LLM_CALLS.read_text(encoding="utf-8")) if LLM_CALLS.exists() else {}


def not_run_reason(err: Exception) -> Optional[str]:
    """Failures that say nothing about the model's answer are excluded and reported, not scored as wrong."""
    m = str(err)
    if "429" in m or "RESOURCE_EXHAUSTED" in m:
        return "free-tier quota exhausted (HTTP 429)"
    if any(t in m for t in ("ConnectError", "getaddrinfo", "WinError 10065", "Name or service not known")):
        return "network error (no connection)"
    if "not configured" in m:
        return "no key here and no recorded answer"
    return None
G = 9.80665


# ------------------------------------------------------------------ methods

def run_equiva(c: Case) -> dict:
    t0 = time.perf_counter()
    r = engineering_svc.verify_candidate(c.config, c.system)
    ms = (time.perf_counter() - t0) * 1000
    res = r.result if isinstance(r.result, dict) else r.result.model_dump(mode="json")
    mand = [ch for ch in res["checks"] if ch["mandatory"] and ch["category"] != "unsupported"]
    with_ev = [ch for ch in mand if ch.get("spec_evidence") or ch.get("submittal_evidence") or ch.get("calc_evidence")]
    return {"label": res["classification"], "ms": ms, "model_calls": 0 if r.model_used is None else 1,
            "q": {op["scenario"]: op["q_m3h"] for op in res["operating_points"]},
            "evidence": (len(with_ev), len(mand))}


def _req(c: Case, key: str):
    return next((r.value for r in c.system.requirements if r.key == key), None)


def run_baseline2(c: Case) -> dict:
    t0 = time.perf_counter()
    cfg, s = c.config, c.system.suction
    qd, hd = float(_req(c, "duty_flow")), float(_req(c, "duty_head"))
    reasons = []
    head, _ = get_curve(cfg, "head")
    eff, _ = get_curve(cfg, "efficiency")
    npshr, _ = get_curve(cfg, "npshr")
    h = head.try_evaluate(qd) if head else None
    if h is None or abs(h - hd) > 0.05 * hd:
        reasons.append("duty head")
    e = eff.try_evaluate(qd) if eff else None
    if h is not None and e:
        shaft = s.density_kg_m3 * G * (qd / 3600) * h / e / 1000
        if cfg.motor_kw is None or shaft > cfg.motor_kw:
            reasons.append("motor")
    if npshr is not None and npshr.try_evaluate(qd) is not None:
        v = (qd / 3600) / (math.pi * (s.suction_pipe_id_mm / 1000) ** 2 / 4)
        npsha = (s.p_suction_abs_kpa - s.p_vapor_kpa) * 1000 / (s.density_kg_m3 * G) + v * v / (2 * G)
        if npsha - npshr.evaluate(qd) < s.required_npsh_margin_m:
            reasons.append("npsh")
    for key, val in (("voltage", cfg.voltage_v), ("frequency", cfg.frequency_hz), ("phases", cfg.phases)):
        want = _req(c, key)
        if want is not None and val is not None and float(want) != float(val):
            reasons.append(key)
    label = "INCOMPATIBLE" if reasons else "DIRECT_EQUIVALENT"
    return {"label": label, "ms": (time.perf_counter() - t0) * 1000, "model_calls": 0, "q": {}, "why": reasons}


class _LLMVerdict(BaseModel):
    classification: Literal["DIRECT_EQUIVALENT", "CONDITIONAL_EQUIVALENT", "INSUFFICIENT_EVIDENCE", "INCOMPATIBLE"]
    reason: str


def run_baseline1(c: Case) -> dict:
    from equiva import llm
    spec = {r.key: f"{r.value} {r.unit or ''}".strip() for r in c.system.requirements}
    scen = [f"{s.name}: H = {s.h_static_m:g} + {s.k_system:g}*Q^2 (Q in m3/h), allowed flow {s.q_min:g}-{s.q_max:g}"
            for s in c.system.scenarios]
    curves = [f"{cv.kind}: " + (f"poly coeffs {cv.poly_coeffs}" if cv.poly_coeffs else
                                f"points Q={cv.q_points} y={[round(y, 3) for y in cv.y_points]}")
              + f" valid {cv.q_min_valid:g}-{cv.q_max_valid:g} m3/h" for cv in c.config.curves]
    s = c.system.suction
    prompt = ("Compare this pump datasheet with the project specification and classify the pump as one of "
              "DIRECT_EQUIVALENT, CONDITIONAL_EQUIVALENT, INSUFFICIENT_EVIDENCE, INCOMPATIBLE.\n"
              f"Specification: {spec}\nSystem scenarios: {scen}\n"
              f"Suction: absolute pressure {s.p_suction_abs_kpa:.1f} kPa, vapour pressure {s.p_vapor_kpa} kPa, "
              f"density {s.density_kg_m3}, suction pipe ID {s.suction_pipe_id_mm} mm, required NPSH margin "
              f"{s.required_npsh_margin_m} m\n"
              f"Datasheet: motor {c.config.motor_kw} kW SF {c.config.motor_service_factor}, "
              f"{c.config.voltage_v} V {c.config.frequency_hz} Hz {c.config.phases} ph; curves: {curves}")
    obj, meta = llm.generate_json(prompt, _LLMVerdict, agent="benchmark", tool="baseline1_llm_only",
                                  use_cache=True)
    calls = _load_calls()
    if not meta.cached:   # a live call: keep its measured latency and tokens
        calls[c.id] = {"model": meta.model, "latency_ms": meta.latency_ms, "input_tokens": meta.input_tokens,
                       "output_tokens": meta.output_tokens, "recorded": dt.datetime.now().isoformat(timespec="seconds"),
                       "source": "equiva.llm meta of the live call"}
        LLM_CALLS.write_text(json.dumps(calls, indent=1, sort_keys=True), encoding="utf-8")
    rec = calls.get(c.id, {})
    return {"label": obj.classification, "ms": rec.get("latency_ms"), "model_calls": 1, "q": {},
            "tokens": (rec.get("input_tokens") or meta.input_tokens or 0, rec.get("output_tokens") or meta.output_tokens or 0),
            "cached": meta.cached, "model": meta.model or rec.get("model")}


# ------------------------------------------------------------------ metrics

def metrics(cases: list[Case], out: list[dict]) -> dict:
    truth = [c.truth.classification for c in cases]
    pred = [o["label"] for o in out]
    n = len(cases)
    inc = [p for t, p in zip(truth, pred) if t == "INCOMPATIBLE"]
    ins = [p for t, p in zip(truth, pred) if t == "INSUFFICIENT_EVIDENCE"]
    dirs = [p for t, p in zip(truth, pred) if t == "DIRECT_EQUIVALENT"]
    ms = sorted(o["ms"] for o in out if o.get("ms") is not None)
    return {
        "n": n,
        "accuracy": sum(t == p for t, p in zip(truth, pred)) / n,
        "unsafe_acceptance": (sum(p in ACCEPT for p in inc) / len(inc)) if inc else None,
        "unverified_acceptance": (sum(p in ACCEPT for p in ins) / len(ins)) if ins else None,
        "false_rejection": (sum(p == "INCOMPATIBLE" for p in dirs) / len(dirs)) if dirs else None,
        "abstention": sum(p == "INSUFFICIENT_EVIDENCE" for p in pred) / n,
        "latency_mean_ms": statistics.fmean(ms) if ms else None,
        "latency_p95_ms": ms[min(len(ms) - 1, int(0.95 * len(ms)))] if ms else None,
        "latency_n": len(ms),
        "model_calls": sum(o["model_calls"] for o in out),
        "confusion": Counter(zip(truth, pred)),
        "by_kind": {k: (sum(1 for c, o in zip(cases, out) if c.kind == k and o["label"] == c.truth.classification),
                        sum(1 for c in cases if c.kind == k)) for k in KINDS},
    }


def numerical_error(cases: list[Case], out: list[dict]) -> dict:
    err = defaultdict(list)
    presence_mismatch = 0
    for c, o in zip(cases, out):
        for sc, t in c.truth.q_m3h.items():
            q = o["q"].get(sc)
            if t is None or q is None:
                presence_mismatch += (t is None) != (q is None)
                continue
            err[c.head_form].append(abs(q - t))
    return {"by_form": {f: (max(v), statistics.fmean(v), len(v)) for f, v in err.items()},
            "presence_mismatch": presence_mismatch}


# ------------------------------------------------------------------ report

def _pct(x: Optional[float]) -> str:
    return "n/a" if x is None else f"{100 * x:.1f} %"


def _ms(x: Optional[float]) -> str:
    return "n/a" if x is None else (f"{x / 1000:.1f} s" if x >= 1000 else f"{x:.2f} ms")


def report(args, cases, results: dict, num: dict, evidence: tuple, llm_note: str, wall_s: float) -> str:
    L = []
    w = L.append
    w("# Equiva — measured benchmark results\n")
    w("> Generated by `scripts/run_benchmark.py`. Every number below was measured by that script on the date shown;"
      " nothing was typed by hand. All cases are SYNTHETIC (generated), not real pumps.\n")
    w(f"- Command: `python scripts/run_benchmark.py --n {args.n} --seed {args.seed} --llm-cases {args.llm_cases}"
      f" --out {args.out}`")
    w(f"- Run: {dt.datetime.now().strftime('%Y-%m-%d %H:%M')} local, Python {platform.python_version()}, "
      f"{platform.system()} {platform.release()}; total wall time {wall_s:.1f} s")
    w(f"- Cases: {len(cases)} unseen cases from `scripts/gen_cases.py` (seed {args.seed}); "
      f"by kind {dict(Counter(c.kind for c in cases))}")
    w(f"- Ground truth labels: {dict(Counter(c.truth.classification for c in cases))} — computed in closed form "
      "(Q = sqrt((H0-hs)/(a+K)), NPSHa from absolute suction pressure, shaft power rho·g·Q·H/eta), "
      "independently of `equiva.engineering`.")
    w(f"- Head curves: {dict(Counter(c.head_form for c in cases))} (tabulated = 9 points, interpolated by PCHIP).\n")

    w("## Classification\n")
    w("| Method | Cases | Accuracy | Unsafe acceptance | Unverified acceptance | False rejection | Abstention |"
      " Mean latency | p95 latency | Model calls |")
    w("|---|---|---|---|---|---|---|---|---|---|")
    names = {"equiva": "Equiva (`verify_candidate`)", "baseline2": "Baseline 2 — nominal-duty matching",
             "baseline1": "Baseline 1 — LLM-only spec comparison"}
    for k in ("equiva", "baseline2", "baseline1"):
        m = results.get(k)
        if m is None:
            w(f"| {names[k]} | — | not run | | | | | | | |")
            continue
        w(f"| {names[k]} | {m['n']} | {_pct(m['accuracy'])} | {_pct(m['unsafe_acceptance'])} | "
          f"{_pct(m['unverified_acceptance'])} | {_pct(m['false_rejection'])} | {_pct(m['abstention'])} | "
          f"{_ms(m['latency_mean_ms'])} | {_ms(m['latency_p95_ms'])} | {m['model_calls']} |")
    w("")
    w("- *Unsafe acceptance* = truly INCOMPATIBLE cases classified DIRECT or CONDITIONAL ÷ truly INCOMPATIBLE.")
    w("- *Unverified acceptance* = truly INSUFFICIENT_EVIDENCE cases (e.g. no NPSHr curve, operating point beyond "
      "the verified curve) accepted as DIRECT or CONDITIONAL ÷ truly INSUFFICIENT_EVIDENCE.")
    w("- *False rejection* = truly DIRECT cases classified INCOMPATIBLE ÷ truly DIRECT.")
    w("- *Abstention* = cases classified INSUFFICIENT_EVIDENCE ÷ all cases.")
    w("- Latency for Equiva and baseline 2 is in-process wall time per case on this machine (no network); their "
      "model cost is zero because they make no model calls (counted, not estimated). Baseline-1 latency is the "
      "measured duration of each live model request (`docs/benchmark_llm_calls.json`), including network.")
    w(f"- Baseline 1: {llm_note}\n")

    w("## Accuracy by trap kind (correct / cases)\n")
    present = [k for k in ("equiva", "baseline2", "baseline1") if results.get(k)]
    w("| Kind | " + " | ".join(names[k].split(" (")[0].split(" —")[0] for k in present) + " |")
    w("|---|" + "---|" * len(present))
    for kind in KINDS:
        cells = []
        for k in present:
            c_, t_ = results[k]["by_kind"][kind]
            cells.append(f"{c_}/{t_}" if t_ else "—")
        w(f"| {kind} | " + " | ".join(cells) + " |")
    w("")

    w("## Confusion matrices (rows = truth, columns = prediction)\n")
    for k in present:
        m = results[k]
        w(f"**{names[k]}**\n")
        w("| truth \\ predicted | " + " | ".join(LABELS) + " |")
        w("|---|" + "---|" * len(LABELS))
        for t in LABELS:
            if any(tt == t for tt, _ in m["confusion"]):
                w(f"| {t} | " + " | ".join(str(m["confusion"].get((t, p), 0)) for p in LABELS) + " |")
        w("")

    w("## Numerical error of Equiva's operating points vs closed form\n")
    w("| Head curve form | Points compared | Max abs error (m³/h) | Mean abs error (m³/h) |")
    w("|---|---|---|---|")
    for f, (mx, mean, cnt) in sorted(num["by_form"].items()):
        w(f"| {f} | {cnt} | {mx:.2e} | {mean:.2e} |")
    w(f"\nScenarios where Equiva and the truth disagree on whether an operating point exists inside the verified "
      f"curve: {num['presence_mismatch']}.\n")
    w(f"Evidence completeness (Equiva): {evidence[0]} of {evidence[1]} mandatory non-unsupported checks "
      f"({_pct(evidence[0] / evidence[1] if evidence[1] else None)}) carry at least one evidence reference.\n")

    w("## What this does and does not show\n")
    w("- The cases are generated, so they test the maths and screening rules on unseen numbers. They do not test "
      "document extraction, real catalogues or real supplier data.")
    w("- Interface data (flanges, orientation, materials) is copied from the demo pump, so only the generated "
      "hydraulic, suction, motor and electrical quantities decide the label. No case is CONDITIONAL by construction.")
    w("- Cases whose true value lies within 1.5 % of a threshold (0.15 m for NPSH margin) are regenerated, so labels "
      "do not hinge on rounding or interpolation error. Borderline handling is covered by unit tests, not here.")
    w("- Baseline 2 is our own reasonable implementation of datasheet matching at the duty point, not a "
      "third-party tool.")
    w("- Unsupported analyses (nozzle loads, pipe stress, foundations, transients, protection) are always UNKNOWN in "
      "Equiva and need an engineer; they do not affect these labels.")
    return "\n".join(L) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description="Benchmark Equiva vs baselines on unseen generated cases")
    ap.add_argument("--n", type=int, default=280)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--llm-cases", type=int, default=30, help="cases for the LLM baseline (cost control)")
    ap.add_argument("--out", default="docs/RESULTS.md")
    args = ap.parse_args()
    t_all = time.perf_counter()
    cases = generate(args.n, args.seed)
    eq = [run_equiva(c) for c in cases]
    b2 = [run_baseline2(c) for c in cases]
    results = {"equiva": metrics(cases, eq), "baseline2": metrics(cases, b2)}

    llm_note = "not run."
    try:
        from equiva import llm  # noqa: F401
        usable = True           # live with a key; otherwise recorded answers replay and the rest are "not run"
    except Exception as e:   # noqa: BLE001
        usable, llm_note = False, f"not run (LLM wrapper unavailable: {e})."
    if usable:
        sub = cases[:args.llm_cases]
        ran, b1, skipped = [], [], Counter()
        for c in sub:
            try:
                b1.append(run_baseline1(c))
            except Exception as e:   # noqa: BLE001
                why = not_run_reason(e)
                if why:
                    skipped[why] += 1
                    continue
                b1.append({"label": "ERROR", "ms": None, "model_calls": 1, "q": {}, "error": str(e)})
            ran.append(c)
        if ran:
            results["baseline1"] = metrics(ran, b1)
        toks = [o.get("tokens", (0, 0)) for o in b1]
        errs = sum(o["label"] == "ERROR" for o in b1)
        models = sorted({o.get("model") for o in b1 if o.get("model")})
        cached = sum(bool(o.get("cached")) for o in b1)
        lat_n = results["baseline1"]["latency_n"] if ran else 0
        llm_note = (f"{len(ran)} of the first {len(sub)} cases scored, with {models}; "
                    + (f"{sum(skipped.values())} not run and excluded ({', '.join(f'{n}: {w}' for w, n in skipped.items())}); "
                       if skipped else "")
                    + f"{errs} invalid model outputs counted as wrong; {cached} answers replayed from the recorded "
                    f"live response in `.llm_cache/`; latency from {lat_n} measured live calls; input/output tokens "
                    f"{sum(t[0] for t in toks)}/{sum(t[1] for t in toks)} as reported by the API (output includes "
                    f"the model's thinking tokens).")

    num = numerical_error(cases, eq)
    ev = tuple(map(sum, zip(*(o["evidence"] for o in eq))))
    text = report(args, cases, results, num, ev, llm_note, time.perf_counter() - t_all)
    Path(args.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
