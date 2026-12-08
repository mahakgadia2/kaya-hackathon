"""Score the frozen T2 run against the revealed key (data/blind/t2/_key/answer_key.json).

    .venv/Scripts/python scripts/score_blind_t2.py [--pumps PATH] [--switchgear PATH] [--out-stem PATH]

Results: docs/BLIND_T2_RESULTS_pumps.json and docs/BLIND_T2_RESULTS_switchgear.json (the run was recorded in two
parts, see docs/BLIND_T2.md), or docs/BLIND_T2_RESULTS.json if one file holds both.
These cases are synthetic and their expected answers come from the generator's closed-form rules, so they are
CONSISTENCY CHECKS (does the code agree with an independent implementation of the same rules on unseen layouts),
not accuracy on real procurement. Real public documents are scored separately (docs/REAL_T2.md).
A case whose Equiva language steps failed (quota) or whose baseline call failed is "not run": listed, not scored.
"Paired" rows compare Equiva and the baseline on the cases where both ran.

Writes docs/BLIND_T2_SCORE.json and docs/BLIND_T2_SCORE.md. Every number in the README about T2 comes from these
files. Proportions carry Wilson 95 % intervals. Every miss is listed. OWNER: Udityt0989.

Definitions
  verdict accuracy   label == expected (DIRECT / CONDITIONAL / INSUFFICIENT_EVIDENCE / INCOMPATIBLE)
  false accept       expected INCOMPATIBLE or INSUFFICIENT_EVIDENCE, answered DIRECT or CONDITIONAL (unsafe)
  false reject       expected DIRECT or CONDITIONAL, answered INCOMPATIBLE (lost a usable substitute)
  abstention         INSUFFICIENT_EVIDENCE when the key says DIRECT/CONDITIONAL/INCOMPATIBLE (safe, not right)
  field accuracy     each datasheet field Equiva extracted vs the generator's value (lengths within 1 mm, weights
                     within 1 kg, other numbers exact); a field left empty counts as not extracted, not as wrong
  citation validity  each quote Equiva attached is found on the cited page of the cited document
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from equiva.agents import docs  # noqa: E402

RESULTS = ROOT / "docs" / "BLIND_T2_RESULTS.json"
KEY = ROOT / "data" / "blind" / "t2" / "_key" / "answer_key.json"
PUBLISHED_SHA = "28a1e2c039f0f329ab246cdc207df3dda9e64ac56766ae206de3dfad1a3f95e2"
ACCEPT = {"DIRECT_EQUIVALENT", "CONDITIONAL_EQUIVALENT"}
UNSAFE_TRUTH = {"INCOMPATIBLE", "INSUFFICIENT_EVIDENCE"}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def prop(k: int, n: int) -> dict:
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "rate": None if n == 0 else round(k / n, 4), "wilson95": [round(lo, 4), round(hi, 4)]}


def fmt(p: dict) -> str:
    if not p["n"]:
        return "n = 0"
    return f"{p['k']}/{p['n']} = {p['rate']:.0%} (95 % CI {p['wilson95'][0]:.0%}-{p['wilson95'][1]:.0%})"


def _field_ok(name: str, got, want) -> bool:
    if isinstance(want, bool) or want is None or isinstance(want, (str, list)):
        if isinstance(want, list):
            return sorted(got or []) == sorted(want)
        if isinstance(want, str):
            return str(got).replace(" ", "").upper() == want.replace(" ", "").upper()
        return got == want
    tol = 1.0 if name.endswith(("_mm", "_kg")) else 0.051 if name in ("motor_kw",) else 1e-6
    return got is not None and abs(float(got) - float(want)) <= tol


def _ran(r: dict, who: str) -> bool:
    if who == "equiva":
        return not r["equiva"].get("not_run")
    return (r.get("baseline") or {}).get("label") is not None


def score_part(part: str, res: dict, key: dict) -> dict:
    out = {"cases": len(key), "equiva": {}, "baseline": {}, "paired": {}, "misses": [], "baseline_misses": [],
           "fields": {}, "citations": {}}
    both_ran = {c for c in key if c in res and _ran(res[c], "equiva") and _ran(res[c], "baseline")}
    for who in ("equiva", "baseline", "paired_equiva", "paired_baseline"):
        src = who.replace("paired_", "")
        rows = []
        for cid, truth in key.items():
            r = res.get(cid)
            if r is None or not _ran(r, src) or (who.startswith("paired") and cid not in both_ran):
                continue                      # not run: reported, not scored
            ans = r["equiva"]["verdict"] if src == "equiva" else r["baseline"]["label"]
            rows.append((cid, truth["expected"], ans))
        n = len(rows)
        right = sum(1 for _, e, a in rows if e == a)
        unsafe_n = [r for r in rows if r[1] in UNSAFE_TRUTH]
        fa = [r for r in unsafe_n if r[2] in ACCEPT]
        usable = [r for r in rows if r[1] in ACCEPT]
        fr = [r for r in usable if r[2] == "INCOMPATIBLE"]
        abst = [r for r in rows if r[2] == "INSUFFICIENT_EVIDENCE" and r[1] != "INSUFFICIENT_EVIDENCE"]
        confident_wrong = [r for r in rows if r[2] != r[1] and r[2] in ("DIRECT_EQUIVALENT", "INCOMPATIBLE")]
        stats = {"scored": n, "accuracy": prop(right, n), "false_accepts": prop(len(fa), len(unsafe_n)),
                 "false_rejects": prop(len(fr), len(usable)), "abstentions": prop(len(abst), n),
                 "confident_wrong": prop(len(confident_wrong), n),
                 "confusion": dict(Counter(f"{e} -> {a}" for _, e, a in rows))}
        if who.startswith("paired"):
            out["paired"][src] = stats
            continue
        out[who] = stats
        miss = [{"case": c, "expected": e, "got": a, **({"trap": key[c].get("trap") or key[c].get("kind")}),
                 **({"style": key[c].get("datasheet_style")} if key[c].get("datasheet_style") else {}),
                 **({"equiva_fails": res[c]["equiva"]["fails"], "equiva_unknowns": res[c]["equiva"]["unknowns"]}
                    if who == "equiva" else {"reason": (res[c].get("baseline") or {}).get("reason")})}
                for c, e, a in rows if e != a]
        out["misses" if who == "equiva" else "baseline_misses"] = miss
    out["baseline"]["not_run"] = [c for c in key if c in res and not _ran(res[c], "baseline")]
    out["equiva"]["not_run"] = [c for c in key if c in res and not _ran(res[c], "equiva")]
    out["absent_from_results"] = [c for c in key if c not in res]
    # field accuracy (datasheet values Equiva extracted)
    tot = right = empty = 0
    per: dict[str, list[int]] = {}
    for cid, truth in key.items():
        if cid not in res or not _ran(res[cid], "equiva"):
            continue
        got = res[cid]["equiva"]["fields"]
        for f, want in truth.get("fields", {}).items():
            gf = {"voltage": "voltage_v", "frequency": "frequency_hz"}.get(f, f)
            if want is None:
                continue
            g = got.get(gf)
            per.setdefault(f, [0, 0, 0])
            per[f][1] += 1
            tot += 1
            if g is None or g == []:
                empty += 1
                per[f][2] += 1
            elif _field_ok(f, g, want):
                right += 1
                per[f][0] += 1
    out["fields"] = {"correct": prop(right, tot), "not_extracted": prop(empty, tot),
                     "wrong": prop(tot - right - empty, tot),
                     "per_field": {f: {"correct": a, "of": b, "empty": c} for f, (a, b, c) in sorted(per.items())}}
    # citation validity, re-checked here independently of the run
    ok = n = 0
    bad = []
    cache: dict[str, list] = {}
    for cid in key:
        for ev in (res.get(cid, {}).get("equiva", {}).get("evidence") or []):
            path = ev.get("file_or_url")
            if not path or not ev.get("excerpt"):
                continue
            n += 1
            try:
                pages = cache.setdefault(path, docs.page_texts(path))
                found, pno = docs.excerpt_on_page(ev["excerpt"], pages, ev.get("page"))
            except Exception:
                found, pno = False, None
            if found and (ev.get("page") is None or pno == ev.get("page")):
                ok += 1
            else:
                bad.append({"case": cid, "field": ev.get("field"), "excerpt": ev["excerpt"][:120]})
    out["citations"] = {"valid": prop(ok, n), "invalid_examples": bad[:10]}
    return out


def main() -> None:
    blob = KEY.read_bytes()
    sha = hashlib.sha256(blob).hexdigest()
    if sha != PUBLISHED_SHA:
        sys.exit(f"key hash {sha} does not match the published {PUBLISHED_SHA}")
    key = json.loads(blob)
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--pumps", default=str(RESULTS.with_name("BLIND_T2_RESULTS_pumps.json")))
    ap.add_argument("--switchgear", default=str(RESULTS.with_name("BLIND_T2_RESULTS_switchgear.json")))
    ap.add_argument("--switchgear-baseline", default=str(RESULTS.with_name("BLIND_T2_RESULTS_switchgear_baseline.json")),
                    help="supplementary run whose baseline answers replace the switchgear part's (if present)")
    ap.add_argument("--out-stem", default=str(ROOT / "docs" / "BLIND_T2_SCORE"))
    ap.add_argument("--label", default="", help="a warning printed at the top, e.g. for a re-run that is not the "
                                                  "frozen run")
    a = ap.parse_args()
    parts, runs = {}, {}
    for part in ("pumps", "switchgear"):
        f = Path(getattr(a, part))
        f = f if f.exists() else RESULTS
        if not f.exists():
            parts[part], runs[part] = {}, {"file": None}
            continue
        r = json.loads(f.read_text(encoding="utf-8"))
        parts[part] = r.get(part, {})
        runs[part] = {"file": str(f.relative_to(ROOT)) if f.is_relative_to(ROOT) else str(f), "commit": r.get("commit"),
                      "model": r.get("model"), "baseline_model": r.get("baseline_model") or r.get("model"),
                      "started": r.get("started"), "finished": r.get("finished"),
                      "model_calls_total": r.get("model_calls_total")}
    sb = Path(a.switchgear_baseline)
    if sb.exists() and parts.get("switchgear"):
        r = json.loads(sb.read_text(encoding="utf-8"))
        for cid, row in r.get("switchgear", {}).items():
            if cid in parts["switchgear"]:
                parts["switchgear"][cid] = {**parts["switchgear"][cid], "baseline": row.get("baseline")}
        runs["switchgear"]["baseline_model"] = r.get("baseline_model")
        runs["switchgear"]["baseline_file"] = str(sb.relative_to(ROOT)) if sb.is_relative_to(ROOT) else str(sb)
        runs["switchgear"]["baseline_model_calls_total"] = r.get("model_calls_total")
    res = parts
    score = {"key_sha256": sha, "runs": runs, "label": a.label or None,
             "pumps": score_part("pumps", res.get("pumps", {}), key["pumps"]),
             "switchgear": score_part("switchgear", res.get("switchgear", {}), key["switchgear"])}
    both = {}
    for who in ("equiva", "baseline"):
        k = sum(score[p][who]["accuracy"]["k"] for p in ("pumps", "switchgear"))
        n = sum(score[p][who]["accuracy"]["n"] for p in ("pumps", "switchgear"))
        fa_k = sum(score[p][who]["false_accepts"]["k"] for p in ("pumps", "switchgear"))
        fa_n = sum(score[p][who]["false_accepts"]["n"] for p in ("pumps", "switchgear"))
        both[who] = {"accuracy": prop(k, n), "false_accepts": prop(fa_k, fa_n)}
    score["all"] = both
    score["equiva_latency_ms"] = {p: sorted(v["equiva"]["ms"] for v in res.get(p, {}).values()
                                         if not v["equiva"].get("not_run")) for p in ("pumps", "switchgear")}
    stem = Path(a.out_stem)
    stem.with_suffix(".json").write_text(json.dumps(score, indent=2) + "\n", encoding="utf-8")

    def med(xs):
        xs = sorted(xs)
        return xs[len(xs) // 2] if xs else float("nan")

    md = ["# T2 blind set, consistency checks: score (generated by scripts/score_blind_t2.py - do not edit by hand)", "",
          "**Consistency checks, not real-world accuracy.** The 60 cases are synthetic and their expected answers "
          "come from the generator's closed-form rules (NumPy/SciPy, no Equiva code). A high score means Equiva "
          "agrees with an independent implementation of the same engineering rules on documents written after the "
          "code was frozen. The same agent wrote both. Real public documents: docs/REAL_T2.md.", "",
          f"Key sha256 `{sha}` (matches the hash published in docs/BLIND_T2.md before the run)."]
    if a.label:
        md[1:1] = ["", f"**{a.label}**"]
    for p in ("pumps", "switchgear"):
        r = runs[p]
        eq_model = ("none (rule-based reader)" if p == "switchgear" else f"`{r.get('model')}`")
        calls = (f"model calls recorded in that file {r.get('model_calls_total')}"
                 + ("; baseline answers in that file, if any, are not scored: the scored baseline comes from the"
                    " supplementary file" if r.get('baseline_file') else ""))
        md.append(f"- {p} run: `{r.get('file')}`, commit `{r.get('commit')}`, Equiva model {eq_model}, "
                  f"baseline model `{r.get('baseline_model')}`"
                  f"{' (from `' + r['baseline_file'] + '`)' if r.get('baseline_file') else ''}, started {r.get('started')}; "
                  f"{calls}.")
    md += ["", "| | Equiva | One-prompt LLM baseline |", "|---|---|---|"]
    for p in ("pumps", "switchgear"):
        s = score[p]
        md.append(f"| **{p}: verdict accuracy** | {fmt(s['equiva']['accuracy'])} | {fmt(s['baseline']['accuracy'])} |")
        md.append(f"| {p}: false accepts (unsafe) | {fmt(s['equiva']['false_accepts'])} | "
                  f"{fmt(s['baseline']['false_accepts'])} |")
        md.append(f"| {p}: false rejects | {fmt(s['equiva']['false_rejects'])} | {fmt(s['baseline']['false_rejects'])} |")
        md.append(f"| {p}: abstentions (INSUFFICIENT when the key decides) | {fmt(s['equiva']['abstentions'])} | "
                  f"{fmt(s['baseline']['abstentions'])} |")
        md.append(f"| {p}: confident wrong answers | {fmt(s['equiva']['confident_wrong'])} | "
                  f"{fmt(s['baseline']['confident_wrong'])} |")
        md.append(f"| {p}: not run (failed model calls) | {len(s['equiva']['not_run'])} | "
                  f"{len(s['baseline']['not_run'])} |")
        md.append(f"| {p}, paired (cases where both ran): accuracy | {fmt(s['paired']['equiva']['accuracy'])} | "
                  f"{fmt(s['paired']['baseline']['accuracy'])} |")
        md.append(f"| {p}, paired: false accepts | {fmt(s['paired']['equiva']['false_accepts'])} | "
                  f"{fmt(s['paired']['baseline']['false_accepts'])} |")
    md.append(f"| **all scored: verdict accuracy** | {fmt(both['equiva']['accuracy'])} | {fmt(both['baseline']['accuracy'])} |")
    md.append(f"| **all scored: false accepts** | {fmt(both['equiva']['false_accepts'])} | "
              f"{fmt(both['baseline']['false_accepts'])} |")
    md += ["", "## Extraction and citations (Equiva)", "",
           "| | Pumps | Switchgear |", "|---|---|---|",
           f"| datasheet fields correct | {fmt(score['pumps']['fields']['correct'])} | "
           f"{fmt(score['switchgear']['fields']['correct'])} |",
           f"| fields not extracted (left UNKNOWN) | {fmt(score['pumps']['fields']['not_extracted'])} | "
           f"{fmt(score['switchgear']['fields']['not_extracted'])} |",
           f"| fields extracted wrong | {fmt(score['pumps']['fields']['wrong'])} | "
           f"{fmt(score['switchgear']['fields']['wrong'])} |",
           f"| quotes found on the cited page | {fmt(score['pumps']['citations']['valid'])} | "
           f"{fmt(score['switchgear']['citations']['valid'])} |",
           f"| median Equiva time per case | {med(score['equiva_latency_ms']['pumps']):.0f} ms | "
           f"{med(score['equiva_latency_ms']['switchgear']):.0f} ms |", ""]
    for p in ("pumps", "switchgear"):
        md += [f"## Every Equiva miss: {p}", ""]
        if not score[p]["misses"]:
            md.append("None.")
        for m in score[p]["misses"]:
            md.append(f"- **{m['case']}** ({m.get('trap')}{', ' + m['style'] + ' datasheet' if m.get('style') else ''}):"
                      f" expected {m['expected']}, got {m['got']}. Fails: {', '.join(m['equiva_fails']) or 'none'}. "
                      f"Unknown: {', '.join(m['equiva_unknowns']) or 'none'}.")
        if score[p]["equiva"]["not_run"]:
            md.append(f"- Not run (model calls failed, not scored): {', '.join(score[p]['equiva']['not_run'])}.")
        md += ["", f"## Baseline misses: {p}", ""]
        for m in score[p]["baseline_misses"]:
            md.append(f"- {m['case']} ({m.get('trap')}): expected {m['expected']}, got {m['got']}.")
        if not score[p]["baseline_misses"]:
            md.append("None.")
        md.append("")
    md += ["## Field accuracy by field", ""]
    for p in ("pumps", "switchgear"):
        md.append(f"**{p}:** " + "; ".join(f"{f} {v['correct']}/{v['of']} (empty {v['empty']})"
                                           for f, v in score[p]["fields"]["per_field"].items()))
        md.append("")
    stem.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[:30]))


if __name__ == "__main__":
    main()
