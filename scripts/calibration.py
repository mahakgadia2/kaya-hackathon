"""Does Equiva's confidence score mark the verdicts that are fragile? Measured, not assumed.

The score is evidence quality (docs/EVIDENCE_RUBRIC.md), not a probability. What it should predict: how easily the
verdict would change if the real pump or system differs a little from the documents. This script measures that.

Cases: SYNTHETIC, from scripts/gen_cases.py, with the benchmark's borderline filter switched OFF (guard = 0), so
cases right at a threshold are included — those are the ones a confidence score exists for.

Perturbation (seeded Monte Carlo, ENGINEERING_ASSUMPTION — a plausible spread between documents and reality, not
a standard): every draw scales, independently,
    head curve × U(0.95, 1.05)    efficiency × U(0.95, 1.02)    NPSHr × U(0.90, 1.20)    system K × U(0.95, 1.05)
A verdict "flips" in a draw when the classification differs from the unperturbed one.

    python scripts/calibration.py [--n 200] [--draws 12] [--seed 3030] [--out docs/CALIBRATION.md] [--label after]
"""
from __future__ import annotations

import argparse
import datetime as dt
import platform
import random
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from gen_cases import generate  # noqa: E402
from equiva.services import engineering_svc  # noqa: E402

RANGES = {"head": (0.95, 1.05), "efficiency": (0.95, 1.02), "npshr": (0.90, 1.20), "k": (0.95, 1.05)}
ACCEPT = {"DIRECT_EQUIVALENT", "CONDITIONAL_EQUIVALENT"}


def perturb(config, system, f: dict):
    curves = []
    for cv in config.curves:
        m = f.get(cv.kind)
        if m is not None:
            cv = cv.model_copy(update={"poly_coeffs": [c * m for c in cv.poly_coeffs] if cv.poly_coeffs else None,
                                       "y_points": [y * m for y in cv.y_points]})
        curves.append(cv)
    scen = [s.model_copy(update={"k_system": s.k_system * f["k"]}) for s in system.scenarios]
    return config.model_copy(update={"curves": curves}), system.model_copy(update={"scenarios": scen})


def label(r) -> str:
    v = r.result["classification"]
    return getattr(v, "value", v)


def study(n: int, draws: int, seed: int) -> dict:
    cases = generate(n, seed=seed, guard=0.0, npsh_guard=0.0)
    rows = []
    for c in cases:
        r = engineering_svc.verify_candidate(c.config, c.system)
        base = label(r)
        rng = random.Random(f"{seed}:{c.id}")
        flips = accept_flips = 0
        for _ in range(draws):
            f = {k: rng.uniform(*v) for k, v in RANGES.items()}
            cfg, sysm = perturb(c.config, c.system, f)
            lab = label(engineering_svc.verify_candidate(cfg, sysm))
            flips += lab != base
            accept_flips += (lab in ACCEPT) != (base in ACCEPT)
        rows.append({"id": c.id, "score": r.confidence_score, "label": base, "truth": c.truth.classification,
                     "flip_rate": flips / draws, "accept_flip_rate": accept_flips / draws,
                     "review_reasons": [a for a in r.assumptions if "threshold" in a or "uncertainty" in a]})
    return {"rows": rows, "n": n, "draws": draws, "seed": seed}


def _band(s: float) -> str:
    return "low (< 0.45)" if s < 0.45 else ("medium (0.45 – 0.69)" if s < 0.70 else "high (≥ 0.70)")


def table(rows: list[dict], key) -> list[str]:
    groups = defaultdict(list)
    for r in rows:
        groups[key(r)].append(r)
    out = ["| Group | Cases | Correct vs closed form | Abstained (INSUFFICIENT) | Mean flip rate | Cases that ever flip "
           "| Accept ↔ reject flips |", "|---|---|---|---|---|---|---|"]
    for g in sorted(groups, key=str):
        rs = groups[g]
        out.append(f"| {g} | {len(rs)} | {sum(r['label'] == r['truth'] for r in rs)}/{len(rs)} | "
                   f"{sum(r['label'] == 'INSUFFICIENT_EVIDENCE' for r in rs)} | "
                   f"{100 * statistics.fmean(r['flip_rate'] for r in rs):.1f} % | "
                   f"{sum(r['flip_rate'] > 0 for r in rs)} | {100 * statistics.fmean(r['accept_flip_rate'] for r in rs):.1f} % |")
    return out


def report(res: dict, label_: str, wall: float) -> str:
    rows = res["rows"]
    L = [f"## Calibration — {label_}\n",
         f"- Command: `python scripts/calibration.py --n {res['n']} --draws {res['draws']} --seed {res['seed']}`",
         f"- Run: {dt.datetime.now().strftime('%Y-%m-%d %H:%M')} local, Python {platform.python_version()}; "
         f"wall time {wall:.0f} s; {res['n']} SYNTHETIC cases (borderline cases kept), {res['draws']} perturbation "
         f"draws each\n",
         "**By confidence band**\n", *table(rows, lambda r: _band(r["score"])), "",
         "**By exact score**\n", *table(rows, lambda r: f"{r['score']:.3f}"), ""]
    decided = [r for r in rows if r["label"] != "INSUFFICIENT_EVIDENCE"]
    if decided:
        hi = [r for r in decided if r["score"] >= 0.70]
        lo = [r for r in decided if r["score"] < 0.70]
        f = lambda rs: f"{100 * statistics.fmean(r['flip_rate'] for r in rs):.1f} % over {len(rs)} cases" if rs else "n/a"  # noqa: E731
        L.append(f"Decided verdicts only (not abstentions): mean flip rate {f(hi)} at score ≥ 0.70 vs {f(lo)} "
                 "below.\n")
    return "\n".join(L) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--draws", type=int, default=12)
    ap.add_argument("--seed", type=int, default=3030)
    ap.add_argument("--out", default=None, help="append the section to this markdown file")
    ap.add_argument("--label", default="current scoring")
    a = ap.parse_args()
    t = time.perf_counter()
    res = study(a.n, a.draws, a.seed)
    text = report(res, a.label, time.perf_counter() - t)
    print(text)
    if a.out:
        p = Path(a.out)
        p.write_text((p.read_text(encoding="utf-8") if p.exists() else "") + text, encoding="utf-8")


if __name__ == "__main__":
    main()
